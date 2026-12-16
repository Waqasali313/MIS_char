import csv
import datetime as dt
import io
import json
import os
import sys
import tempfile
import time

from django.core.management import call_command
from django.test import Client, TestCase
from openpyxl import load_workbook
from pypdf import PdfReader

from core.models import AppUser, AuditEntry, BackupRecord, Staff, Unit
from core.services import areas, db_service, reports, sanction_io, sat_tiles, urdu
from core.services.constants import MAX_FAILED
from core.services.db_service import StaffService
from core.services.routing import DEFAULT_KMH, RoadNetwork, fmt_minutes, km, path_km

# Speed up PBKDF2 only during automated test execution
db_service.PBKDF2_ITERATIONS = 2000


def _pdf_text(pdf_bytes):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return '\n'.join(page.extract_text() or '' for page in reader.pages)


class ServiceParityTests(TestCase):
    def setUp(self):
        StaffService.ensure_seeded()
        self.svc = StaffService(None)
        self.u = {u['name']: u['id'] for u in self.svc.units()}
        self.des = {d['short']: d['id'] for d in self.svc.designations()}
        self.tangi = self.u['PS Tangi']

    def add_staff(self, name, short='FC', unit='PS Tangi', **kw):
        return self.svc.save_staff(
            None, name=name, designation_id=self.des[short], unit_id=self.u[unit],
            status=kw.pop('status', 'On duty'), **kw,
        )

    def login_as(self, role):
        if not self.svc.user_count(active_only=False):
            self.svc.create_user('admin', 'Admin', 'admin', 'Admin1234')
        if role == 'admin':
            self.svc.authenticate('admin', 'Admin1234')
            return
        self.svc.authenticate('admin', 'Admin1234')
        uname = f'{role}1'
        if not AppUser.objects.filter(username=uname).exists():
            self.svc.create_user(uname, role, role, 'Passw0rd99')
        self.svc.logout()
        self.svc.authenticate(uname, 'Passw0rd99')

    def test_seed_and_headquarters(self):
        us = self.svc.units()
        self.assertEqual(sum(u['kind'] == 'Police station' for u in us), 13)
        self.assertEqual(sum(u['kind'] in ('Police post', 'Check post') for u in us), 29)
        self.assertEqual(len(self.svc.children(self.u['PS Mandani'])), 4)
        self.assertEqual(len(self.svc.designations()), 11)
        self.assertEqual(len(us), 43)
        hq = [u for u in us if u['kind'] == 'Headquarters']
        self.assertEqual(len(hq), 1)
        self.assertEqual(hq[0]['name'], 'DPO Office Charsadda')
        self.assertAlmostEqual(hq[0]['lat'], 34.16129879447559, places=10)
        StaffService.ensure_seeded()
        self.assertEqual(len(self.svc.units()), 43)

    def test_strength_vacancy_and_excess(self):
        ps = self.tangi
        self.svc.set_sanctioned(ps, self.des['SHO'], 1)
        self.svc.set_sanctioned(ps, self.des['ASI'], 4)
        self.svc.set_sanctioned(self.u['PP Jendi'], self.des['ASI'], 1)
        self.add_staff('A', 'SHO', 'PS Tangi')
        self.add_staff('B', 'ASI', 'PS Tangi')
        self.add_staff('C', 'ASI', 'PP Jendi', status='On leave')
        self.add_staff('D', 'ASI', 'PS Tangi', status='Transferred out')

        st = {r['short']: r for r in self.svc.strength([ps])}
        self.assertEqual((st['SHO']['sanctioned'], st['SHO']['posted'], st['SHO']['vacant']), (1, 1, 0))
        self.assertEqual((st['ASI']['sanctioned'], st['ASI']['posted'], st['ASI']['vacant']), (4, 1, 3))

        both = {r['short']: r for r in self.svc.strength([ps] + self.svc.children(ps))}
        self.assertEqual((both['ASI']['sanctioned'], both['ASI']['posted'], both['ASI']['on_duty']), (5, 2, 1))

        m = {r['unit']: r for r in self.svc.vacancy_matrix()}
        self.assertEqual((m['PS Tangi']['sanctioned'], m['PS Tangi']['posted'], m['PS Tangi']['vacant']), (6, 3, 3))

        with self.assertRaises(ValueError):
            self.svc.set_sanctioned(ps, self.des['HC'], -1)

        self.svc.set_sanctioned(self.u['PS Prang'], self.des['FC'], 1)
        self.add_staff('X', 'FC', 'PS Prang')
        self.add_staff('Y', 'FC', 'PS Prang')
        pr = {r['short']: r for r in self.svc.strength([self.u['PS Prang']])}['FC']
        self.assertEqual((pr['vacant'], pr['excess']), (0, 1))

    def test_validation_find_and_transfer(self):
        with self.assertRaises(ValueError):
            self.add_staff('', 'HC', 'PS Tangi')
        with self.assertRaises(ValueError):
            self.add_staff('Bad', 'HC', 'PS Tangi', cnic='123')
        with self.assertRaises(ValueError):
            self.add_staff('Bad', 'HC', 'PS Tangi', posting_date='15/01/2026')
        self.add_staff('Muhammad Ali Khan', 'SI', 'PS Sardheri', cnic='17301-1111111-1', phone='03001112233', belt_no='771')
        with self.assertRaises(ValueError):
            self.add_staff('Dup', 'HC', 'PS Tangi', cnic='17301-1111111-1')
        errs, warns = self.svc.validate_staff(None, dict(name='Z', designation_id=self.des['HC'], belt_no='771'))
        self.assertEqual(errs, [])
        self.assertTrue(warns)

        self.add_staff('Ali Raza', 'HC', 'PP Turlandi', duty='Moharrir')
        s_id = self.add_staff('Sajid Khan', 'FC', 'PS Tangi', status='Suspended')
        self.assertEqual(len(self.svc.find('ali')), 2)
        self.assertEqual(len(self.svc.find('ali khan')), 1)
        self.assertEqual(len(self.svc.find('1730111111111')), 1)
        self.assertEqual(len(self.svc.find('moharrir')), 1)
        self.assertEqual(len(self.svc.find('turlandi')), 1)
        self.assertEqual(len(self.svc.find('', designation_id=self.des['FC'])), 1)
        self.assertEqual(len(self.svc.find('', status='Suspended')), 1)
        self.assertEqual(len(self.svc.find("'; drop table staff; --")), 0)

        self.svc.transfer(s_id, self.u['PS Mandani'], '2026-12-01')
        rec = self.svc.staff_one(s_id)
        self.assertEqual((rec['unit_id'], rec['posting_date'], rec['status']), (self.u['PS Mandani'], '2026-12-01', 'Suspended'))
        ev = [h['event'] for h in self.svc.history(s_id)]
        self.assertTrue(any('PS Tangi to PS Mandani' in e for e in ev))

    def test_units_crud_and_bounds(self):
        oid = self.svc.save_unit(None, name='Police Lines Charsadda', kind='Office', subdivision='', lat='', lon='')
        with self.assertRaises(ValueError):
            self.svc.save_unit(None, name='dpo office charsadda', kind='Office', lat='', lon='')
        with self.assertRaises(ValueError):
            self.svc.save_unit(None, name='Far', kind='Office', lat='31.5', lon='74.3')
        self.add_staff('P', 'HC', 'PS Tarnab')
        with self.assertRaises(ValueError):
            self.svc.delete_unit(self.u['PS Tarnab'])
        self.svc.delete_unit(oid)

    def test_csv_and_excel_roundtrip(self):
        self.add_staff('R1', 'SI', 'PS Tangi', cnic='17301-2222222-2')
        self.add_staff('R2', 'LC', 'PP Bazar')
        csv_bytes = self.svc.export_staff_csv_bytes()
        Staff.objects.all().delete()
        added, errs = self.svc.import_staff_csv_bytes(csv_bytes)
        self.assertEqual((added, errs), (2, []))

        bad_csv = csv_bytes + b'Bad,,General,,,,,,On duty,,\n'
        added2, errs2 = self.svc.import_staff_csv_bytes(bad_csv)
        self.assertEqual(added2, 0)
        self.assertEqual(len(errs2), 3)

        xlsx = self.svc.export_excel_bytes()
        wb = load_workbook(io.BytesIO(xlsx))
        self.assertEqual(wb.sheetnames, ['District summary', 'Vacancy by PS', 'Staff', 'Units'])
        self.assertEqual(wb['Units'].max_row, 44)

    def test_auth_roles_lockout_and_recovery_key(self):
        with self.assertRaises(ValueError):
            self.svc.create_user('clerk', '', 'viewer', 'Abcdefg1')
        uid = self.svc.create_user('admin', 'DPO Admin', 'admin', 'Admin1234')
        key = self.svc._set_recovery_key(uid, 'test')
        self.assertRegex(key, r'^[A-Z2-9]{5}(-[A-Z2-9]{5}){3}$')

        # Lockout after 5 failed attempts
        for _ in range(MAX_FAILED - 1):
            with self.assertRaises(ValueError):
                self.svc.authenticate('admin', 'wrong')
        with self.assertRaises(ValueError) as cm:
            self.svc.authenticate('admin', 'wrong')
        self.assertIn('locked', str(cm.exception))
        with self.assertRaises(ValueError):
            self.svc.authenticate('admin', 'Admin1234')

        # Clear lock and test recovery key one-time use
        AppUser.objects.filter(id=uid).update(locked_until='', failed=0)
        new_key = self.svc.recover_password('ADMIN', key.lower().replace('-', ' '), 'NewPass123')
        self.assertNotEqual(new_key, key)
        with self.assertRaises(ValueError):
            self.svc.recover_password('admin', key, 'Another123')
        self.svc.authenticate('admin', 'NewPass123')
        self.assertTrue(self.svc.verify_audit()[0])

        # Roles enforcement
        self.svc.create_user('viewer1', 'Viewer', 'viewer', 'Passw0rd99')
        self.svc.create_user('entry1', 'Entry', 'data_entry', 'Passw0rd99')
        self.svc.logout()
        self.svc.authenticate('viewer1', 'Passw0rd99')
        with self.assertRaises(PermissionError):
            self.svc.save_staff(None, name='X', designation_id=self.des['HC'], unit_id=self.tangi, status='On duty')
        with self.assertRaises(PermissionError):
            self.svc.export_staff_csv_bytes()
        self.svc.logout()
        self.svc.authenticate('entry1', 'Passw0rd99')
        sid = self.svc.save_staff(None, name='Y', designation_id=self.des['HC'], unit_id=self.tangi, status='On duty')
        with self.assertRaises(PermissionError):
            self.svc.delete_staff(sid)
        with self.assertRaises(PermissionError):
            self.svc.set_sanctioned(self.tangi, self.des['HC'], 3)

    def test_audit_tamper_detection(self):
        self.login_as('admin')
        sid = self.add_staff('Ali', 'ASI', 'PS Tangi')
        self.svc.transfer(sid, self.u['PS Mandani'], '2026-12-01')
        ok, n, bad = self.svc.verify_audit()
        self.assertTrue(ok)
        self.assertGreater(n, 2)
        tr = AuditEntry.objects.filter(action='transfer').first()
        AuditEntry.objects.filter(id=tr.id).update(details='tampered')
        ok2, _, bad2 = self.svc.verify_audit()
        self.assertFalse(ok2)
        self.assertEqual(bad2, tr.id)

    def test_backups_and_restore(self):
        self.login_as('admin')
        n1, _ = self.svc.auto_backup('daily')
        n2, _ = self.svc.auto_backup('daily')
        self.assertIsNotNone(n1)
        self.assertIsNone(n2)
        fname, raw = self.svc.manual_backup_bytes()
        self.add_staff('After Backup', 'HC', 'PS Tangi')
        self.assertEqual(len(self.svc.find('After Backup')), 1)
        safety = self.svc.restore_from_bytes(raw, source_name=fname)
        self.assertIsNotNone(safety)
        self.assertEqual(len(self.svc.find('After Backup')), 0)
        self.assertTrue(self.svc.verify_audit()[0])

    def test_sanction_excel_import(self):
        self.login_as('admin')
        self.svc.set_sanctioned(self.tangi, self.des['SHO'], 1)
        tmpl_bytes, count = sanction_io.template_bytes(self.svc)
        self.assertEqual(count, 43)
        wb = load_workbook(io.BytesIO(tmpl_bytes))
        ws = wb['Sanctioned strength']
        hdr = [c.value for c in ws[1]]
        row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == 'PS Tangi')
        self.assertEqual(row[hdr.index('SHO (Station House Officer) [SHO]')].value, 1)
        row[hdr.index('Assistant Sub-Inspector [ASI]')].value = 6
        row[hdr.index('Constable [FC]')].value = 40
        out = io.BytesIO()
        wb.save(out)
        res = sanction_io.read_sanction_bytes(self.svc, out.getvalue(), 't.xlsx')
        self.assertEqual(res['errors'], [])
        n, _ = sanction_io.apply_changes(self.svc, res, 't.xlsx')
        self.assertEqual(n, 2)
        self.assertEqual(self.svc.get_sanctioned(self.tangi, self.des['FC']), 40)

        bad_csv = b'Unit,SHO,ASI,Bogus\nPS Tangi,1,4,9\nPS Nowhere,1,1,\nPS Prang,-2,x,\nPS Tangi,1,1,\n'
        res2 = sanction_io.read_sanction_bytes(self.svc, bad_csv, 'bad.csv')
        self.assertEqual(len(res2['errors']), 4)
        self.assertEqual(len(res2['warnings']), 1)
        with self.assertRaises(ValueError):
            sanction_io.apply_changes(self.svc, res2, 'bad.csv')

    def test_resources_roster_and_snapshots(self):
        self.login_as('admin')
        items = self.svc.item_types()
        self.assertGreaterEqual(len(items), 20)
        self.assertTrue(all(i['name_ur'] for i in items))
        iid = items[0]['id']
        self.svc.set_unit_item(self.tangi, iid, 3, 2, 1, 'workshop')
        r = self.svc.get_unit_item(self.tangi, iid)
        self.assertEqual((r['sanctioned'], r['held'], r['unserviceable']), (3, 2, 1))
        with self.assertRaises(ValueError):
            self.svc.set_unit_item(self.tangi, iid, 3, 1, 2)

        a = self.add_staff('Officer A')
        b = self.add_staff('Officer B')
        c = self.add_staff('Officer C')
        naka = next(t['id'] for t in self.svc.duty_types() if t['on_sheet'])
        d1 = dict(date='2026-12-10', unit_id=self.tangi, duty_type_id=naka, point='Tangi bridge',
                  time_from='22:00', time_to='06:00', staff_ids=[a, c])
        self.svc.save_duty(None, **d1)
        d2 = dict(d1, point='Bazar', time_from='05:00', time_to='08:00', staff_ids=[a, b])
        warns = self.svc.duty_warnings(d2)
        self.assertTrue(any('Officer A' in w for w in warns))
        self.assertFalse(any('Officer B' in w for w in warns))
        self.svc.save_staff(c, name='Officer C', designation_id=self.des['FC'], unit_id=self.tangi, status='On leave')
        n, dropped = self.svc.copy_duties('2026-12-10', '2026-12-11', self.tangi)
        self.assertEqual(n, 1)
        self.assertIn('Officer C', ' '.join(dropped))

        self.svc.set_sanctioned(self.tangi, self.des['FC'], 10)
        self.svc.take_snapshot('2026-10')
        self.add_staff('X3')
        self.svc.take_snapshot('2026-11')
        self.svc.take_snapshot('2026-11')
        self.assertEqual(self.svc.snapshot_months(), ['2026-10', '2026-11'])
        tr = self.svc.trend([self.tangi], self.des['FC'])
        self.assertEqual([(m, s, p) for m, s, p, _ in tr], [('2026-10', 10, 3), ('2026-11', 10, 4)])

    def test_all_reports_en_and_urdu(self):
        self.login_as('admin')
        self.svc.set_sanctioned(self.tangi, self.des['ASI'], 4)
        for i in range(5):
            self.add_staff(f'Officer {i}', 'FC', 'PS Tangi', cnic=f'17301-{i:07d}-1', phone='03001234567')

        for lang in ('en', 'ur'):
            p1 = reports.station_return_bytes(self.svc, self.tangi, personal=(lang == 'en'), lang=lang)
            p2 = reports.district_statement_bytes(self.svc, lang=lang)
            p3 = reports.staff_list_bytes(self.svc, lang=lang)
            p4 = reports.resources_statement_bytes(self.svc, lang=lang)
            p5 = reports.duty_roster_bytes(self.svc, '2026-12-10', [self.tangi], 'PS Tangi', lang=lang)
            p6 = reports.nakabandi_sheet_bytes(self.svc, '2026-12-10', [self.tangi], 'PS Tangi', lang=lang)
            for pdf in (p1, p2, p3, p4, p5, p6):
                self.assertTrue(pdf.startswith(b'%PDF-'))
            if lang == 'en':
                t1 = _pdf_text(p1)
                self.assertIn('SANCTIONED STRENGTH RETURN', t1)
                self.assertIn('CONFIDENTIAL', t1)
                self.assertIn('17301-0000000-1', t1)
                t3 = _pdf_text(p3)
                self.assertNotIn('17301-', t3)
            else:
                self.assertIn(b'NotoNaskh', p2)

        net = RoadNetwork()
        ps_ids = [u['id'] for u in self.svc.units() if u['kind'] == 'Police station']
        dc_pdf = reports.distance_chart_bytes(self.svc, net, ps_ids, metric='km', lang='en')
        self.assertTrue(dc_pdf.startswith(b'%PDF-'))
        dc_xlsx = reports.distance_excel_bytes(self.svc, net, ps_ids, metric='km')
        wb = load_workbook(io.BytesIO(dc_xlsx))
        self.assertEqual(wb.sheetnames, ['Road km', 'Minutes', 'About'])

    def test_routing_and_boundaries(self):
        net = RoadNetwork()
        ps = {u['name']: (u['lon'], u['lat']) for u in self.svc.units() if u['kind'] == 'Police station'}
        r = net.route(ps['PS Tangi'], ps['PS Nisatta'])
        self.assertTrue(r['on_roads'])
        self.assertAlmostEqual(r['total_km'], 27.6, delta=1.0)
        s = net.route(ps['PS Tangi'], ps['PS Tarnab'], 'km')
        f = net.route(ps['PS Tangi'], ps['PS Tarnab'], 'min')
        self.assertLessEqual(f['minutes'], s['minutes'] + 1e-6)

        lon, lat = areas.utm_to_ll(500000, 3770000, 42)
        self.assertAlmostEqual(lon, 69.0, places=4)
        self.assertAlmostEqual(lat, 34.07, delta=0.01)

        ring = [[71.60, 34.20], [71.70, 34.20], [71.70, 34.30], [71.60, 34.30], [71.60, 34.20]]
        gj = {'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'properties': {'PS_NAME': 'Tangi'}, 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}
        ]}
        feats = areas.read_uploaded_files({'a.geojson': json.dumps(gj).encode('utf-8')})
        m = areas.match_units(feats, self.svc.units())
        self.assertEqual(m[0], self.tangi)
        self.login_as('admin')
        self.svc.save_areas({self.tangi: areas.to_geojson(feats[0]['rings'])}, 'TEST')
        al = areas.load(self.svc.areas())
        self.assertEqual(areas.unit_at(al, (71.65, 34.25)), self.tangi)
        self.assertIsNone(areas.unit_at(al, (71.80, 34.25)))


class WebInterfaceAndMigrationTests(TestCase):
    def setUp(self):
        StaffService.ensure_seeded()
        self.client = Client()

    def test_first_admin_setup_login_lock_urdu_and_apis(self):
        # 1. Redirects to /setup/ when 0 users exist
        r = self.client.get('/')
        self.assertRedirects(r, '/setup/')

        # 2. First admin creation -> recovery key screen
        r = self.client.post('/setup/', {
            'username': 'admin', 'full_name': 'DPO Admin',
            'password': 'Password123', 'password2': 'Password123',
        })
        self.assertRedirects(r, '/setup/recovery-key/')
        r2 = self.client.post('/setup/recovery-key/', {'confirmed': 'on'})
        self.assertRedirects(r2, '/login/')

        # 3. Login & access dashboard, map, APIs
        r3 = self.client.post('/login/', {'username': 'admin', 'password': 'Password123'})
        self.assertRedirects(r3, '/')
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/map/').status_code, 200)
        self.assertEqual(self.client.get('/overview/').status_code, 200)
        self.assertEqual(self.client.get('/sanctioned/').status_code, 200)
        self.assertEqual(self.client.get('/staff/').status_code, 200)
        self.assertEqual(self.client.get('/find/?q=ali').status_code, 200)
        self.assertEqual(self.client.get('/resources/').status_code, 200)
        self.assertEqual(self.client.get('/roster/').status_code, 200)
        self.assertEqual(self.client.get('/reports/').status_code, 200)
        self.assertEqual(self.client.get('/units/').status_code, 200)
        self.assertEqual(self.client.get('/audit/').status_code, 200)
        self.assertEqual(self.client.get('/settings/').status_code, 200)
        self.assertEqual(self.client.get('/users/').status_code, 200)

        # 4. GIS APIs
        st_res = self.client.get('/api/map/state/')
        self.assertEqual(st_res.status_code, 200)
        units = st_res.json()['units']
        self.assertEqual(len(units), 43)
        tangi_id = next(u['id'] for u in units if u['name'] == 'PS Tangi')
        nisatta_id = next(u['id'] for u in units if u['name'] == 'PS Nisatta')

        rd_res = self.client.get('/api/map/roads/?z=11')
        self.assertEqual(rd_res.status_code, 200)
        self.assertIn('motorway', rd_res.json()['roads'])

        rt_res = self.client.get(f'/api/map/route/?from={tangi_id}&to={nisatta_id}&compare=1')
        self.assertEqual(rt_res.status_code, 200)
        self.assertTrue(rt_res.json()['on_roads'])
        self.assertIn('comparison', rt_res.json())

        nr_res = self.client.get('/api/map/nearest/?lat=34.20&lon=71.70')
        self.assertEqual(nr_res.status_code, 200)
        self.assertEqual(len(nr_res.json()['police_stations']), 5)
        self.assertEqual(len(nr_res.json()['posts']), 3)

        # 5. Language switching to Urdu RTL
        self.client.post('/account/language/', {'lang': 'ur', 'next': '/'})
        dash_ur = self.client.get('/')
        self.assertContains(dash_ur, 'dir="rtl"')
        self.assertContains(dash_ur, 'ضلعی پولیس چارسدہ')

        # 6. Manual Lock & Unlock
        self.client.post('/lock-now/')
        self.assertRedirects(self.client.get('/'), '/lock/?next=/')
        self.client.post('/lock/', {'password': 'Password123'})
        self.assertEqual(self.client.get('/').status_code, 200)

        # 7. Idle session lock after 15+ minutes
        sess = self.client.session
        sess['last_activity_ts'] = time.time() - 20 * 60
        sess.save()
        self.assertRedirects(self.client.get('/staff/'), '/lock/?next=/staff/')

    def test_viewer_privacy_and_permissions_on_web(self):
        svc = StaffService(None)
        svc.create_user('admin', 'Admin', 'admin', 'Admin1234')
        svc.authenticate('admin', 'Admin1234')
        svc.create_user('viewer1', 'Viewer', 'viewer', 'Viewer123')
        u_map = {u['name']: u['id'] for u in svc.units()}
        d_map = {d['short']: d['id'] for d in svc.designations()}
        sid = svc.save_staff(
            None, name='Secret Officer', designation_id=d_map['ASI'], unit_id=u_map['PS Tangi'],
            cnic='17301-9876543-1', phone='03009998877', status='On duty',
        )
        svc.logout()

        self.client.post('/login/', {'username': 'viewer1', 'password': 'Viewer123'})
        staff_page = self.client.get('/staff/?scope=ALL')
        self.assertContains(staff_page, 'Secret Officer')
        self.assertNotContains(staff_page, '17301-9876543-1')
        self.assertNotContains(staff_page, '03009998877')

        detail_json = self.client.get(f'/api/staff/{sid}/').json()
        self.assertEqual(detail_json['staff']['cnic'], '')
        self.assertEqual(detail_json['staff']['phone'], '')

        # Blocked from personal PDF, export, edit, users, audit, settings
        rep = self.client.get('/reports/generate/?kind=roll&scope=ALL&personal=1')
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(self.client.get('/staff/export/csv/').status_code, 302)
        self.assertEqual(self.client.post('/api/staff/save/', {'name': 'Hack'}).status_code, 403)
        self.assertEqual(self.client.get('/audit/').status_code, 302)
        self.assertEqual(self.client.get('/users/').status_code, 302)
        self.assertEqual(self.client.get('/settings/').status_code, 302)

    def test_sqlite_to_pg_migration_command(self):
        legacy_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'legacy_desktop', 'Charsadda_staff_app'))
        sys.path.insert(0, legacy_dir)
        try:
            import staff_db as legacy_db
        finally:
            if legacy_dir in sys.path:
                sys.path.remove(legacy_dir)

        tmp_dir = tempfile.mkdtemp()
        legacy_path = os.path.join(tmp_dir, 'legacy_staff.db')
        ldb = legacy_db.StaffDB(legacy_path)
        ldb.create_user('legacyadmin', 'Legacy Admin', 'admin', 'Legacy1234')
        ldb.authenticate('legacyadmin', 'Legacy1234')
        lu = {u['name']: u['id'] for u in ldb.units()}
        ld = {d['short']: d['id'] for d in ldb.designations()}
        ldb.set_sanctioned(lu['PS Tangi'], ld['ASI'], 5)
        sid = ldb.save_staff(None, name='Legacy Officer', designation_id=ld['ASI'], unit_id=lu['PS Tangi'], cnic='17301-5555555-1', status='On duty')
        ldb.transfer(sid, lu['PS Mandani'], '2026-12-01')
        ldb.set_unit_item(lu['PS Tangi'], ldb.item_types()[0]['id'], 2, 1, 0, 'ok')
        ldb.take_snapshot('2026-12')
        ldb.con.close()

        call_command('migrate_sqlite_to_pg', legacy_path, '--replace')

        svc = StaffService(None)
        self.assertEqual(len(svc.units()), 43)
        self.assertEqual(svc.get_sanctioned(lu['PS Tangi'], ld['ASI']), 5)
        self.assertEqual(len(svc.find('Legacy Officer')), 1)
        self.assertTrue(svc.verify_audit()[0])

        # Verify legacy user can log into the web app directly with migrated hash!
        res = self.client.post('/login/', {'username': 'legacyadmin', 'password': 'Legacy1234'})
        self.assertRedirects(res, '/')

    def test_end_to_end_http_workflows_and_data_entry_role(self):
        # Bootstrap admin via HTTP
        self.client.post('/setup/', {
            'username': 'admin', 'full_name': 'DPO Admin',
            'password': 'Password123', 'password2': 'Password123',
        })
        rk = self.client.session['pending_recovery_key']['key']
        self.client.post('/setup/recovery-key/', {'confirmed': 'on'})

        # Forgot password via HTTP recovery key
        fp = self.client.post('/forgot-password/', {
            'username': 'admin', 'key': rk,
            'password': 'Password456', 'password2': 'Password456',
        })
        self.assertRedirects(fp, '/setup/recovery-key/')
        self.client.post('/setup/recovery-key/', {'confirmed': 'on'})
        self.assertRedirects(self.client.post('/login/', {'username': 'admin', 'password': 'Password456'}), '/')

        tangi_id = Unit.objects.get(name='PS Tangi').id
        mandani_id = Unit.objects.get(name='PS Mandani').id
        des_fc = self.client.get('/staff/').context['designations'][5]['id']

        # Sanctioned save + Excel template + import
        self.assertEqual(self.client.post('/sanctioned/save/', {
            'unit_id': tangi_id, 'scope': str(tangi_id), f'count_{des_fc}': '12',
        }).status_code, 302)
        tmpl_res = self.client.get('/sanctioned/template/')
        self.assertEqual(tmpl_res.status_code, 200)
        wb = load_workbook(io.BytesIO(tmpl_res.content))
        ws = wb['Sanctioned strength']
        hdr = [c.value for c in ws[1]]
        row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == 'PS Tangi')
        row[hdr.index('Constable [FC]')].value = 15
        xbuf = io.BytesIO()
        wb.save(xbuf)
        xbuf.seek(0)
        xbuf.name = 'sanction.xlsx'
        prev_res = self.client.post('/sanctioned/import/', {'action': 'preview', 'file': xbuf})
        self.assertContains(prev_res, 'PS Tangi')
        self.assertRedirects(self.client.post('/sanctioned/import/', {'action': 'apply'}), '/sanctioned/')

        # Staff save API (with belt warning confirm) + transfer + delete
        r1 = self.client.post('/api/staff/save/', json.dumps({
            'name': 'Test Officer 1', 'designation_id': des_fc, 'belt_no': '901',
            'unit_id': tangi_id, 'cnic': '17301-1234567-1', 'status': 'On duty',
        }), content_type='application/json')
        self.assertTrue(r1.json()['ok'])
        sid1 = r1.json()['id']

        r2 = self.client.post('/api/staff/save/', json.dumps({
            'name': 'Test Officer 2', 'designation_id': des_fc, 'belt_no': '901',
            'unit_id': tangi_id, 'cnic': '17301-1234567-2', 'status': 'On duty',
        }), content_type='application/json')
        self.assertTrue(r2.json()['needs_confirm'])
        r2c = self.client.post('/api/staff/save/', json.dumps({
            'name': 'Test Officer 2', 'designation_id': des_fc, 'belt_no': '901',
            'unit_id': tangi_id, 'cnic': '17301-1234567-2', 'status': 'On duty', 'confirm_warnings': True,
        }), content_type='application/json')
        self.assertTrue(r2c.json()['ok'])
        sid2 = r2c.json()['id']

        self.assertEqual(self.client.post(f'/api/staff/{sid1}/transfer/', json.dumps({
            'unit_id': mandani_id, 'posting_date': '2026-12-15',
        }), content_type='application/json').status_code, 200)

        # Resources save + item add
        iid = self.client.get('/resources/').context['all_item_types'][0]['id']
        self.assertEqual(self.client.post('/resources/save/', {
            'unit_id': tangi_id, f'sanctioned_{iid}': '3', f'held_{iid}': '2',
            f'unserviceable_{iid}': '1', f'remarks_{iid}': 'ok',
        }).status_code, 302)

        # Duty roster save + overlap warning + copy prev + delete
        dt_naka = self.client.get(f'/roster/?scope={tangi_id}').context['duty_types'][0]['id']
        self.assertTrue(self.client.post('/api/roster/save/', json.dumps({
            'date': '2026-12-15', 'unit_id': tangi_id, 'duty_type_id': dt_naka,
            'point': 'Gate 1', 'time_from': '22:00', 'time_to': '06:00', 'staff_ids': [sid2],
        }), content_type='application/json').json()['ok'])
        ov = self.client.post('/api/roster/save/', json.dumps({
            'date': '2026-12-15', 'unit_id': tangi_id, 'duty_type_id': dt_naka,
            'point': 'Gate 2', 'time_from': '05:00', 'time_to': '09:00', 'staff_ids': [sid2],
        }), content_type='application/json')
        self.assertTrue(ov.json()['needs_confirm'])
        self.assertEqual(self.client.post('/roster/copy-prev/', {
            'unit_id': tangi_id, 'date': '2026-12-16', 'scope': str(tangi_id),
        }).status_code, 302)

        # All 7 reports + distance excel via HTTP
        for kind in ('station', 'district', 'roll', 'resources', 'roster', 'naka', 'distance'):
            for lang in ('en', 'ur'):
                rep = self.client.get(
                    f'/reports/generate/?kind={kind}&unit_id={tangi_id}&scope=ALL&date=2026-12-15&lang={lang}&personal=1'
                )
                self.assertEqual(rep.status_code, 200, f'{kind}/{lang}')
                self.assertTrue(rep.content.startswith(b'%PDF-'), f'{kind}/{lang}')
        self.assertEqual(self.client.get('/reports/generate/?kind=distance&dist_fmt=xlsx').status_code, 200)
        self.assertEqual(self.client.get('/staff/export/excel/').status_code, 200)
        self.assertEqual(self.client.get('/staff/export/csv/').status_code, 200)

        # Boundary preview + save + delete via HTTP
        ring = [[71.60, 34.20], [71.70, 34.20], [71.70, 34.30], [71.60, 34.30], [71.60, 34.20]]
        gj = io.BytesIO(json.dumps({'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'properties': {'PS_NAME': 'Tangi'}, 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}
        ]}).encode('utf-8'))
        gj.name = 'tangi.geojson'
        bp = self.client.post('/api/map/boundaries/preview/', {'files': gj})
        self.assertEqual(bp.status_code, 200)
        bs = self.client.post('/api/map/boundaries/save/', json.dumps({
            'source': 'DPO Notification 123',
            'assignments': [{'index': 0, 'unit_id': tangi_id}],
        }), content_type='application/json')
        self.assertTrue(bs.json()['ok'])
        self.assertTrue(self.client.post('/api/map/boundaries/delete/').json()['ok'])

        # Audit verify + CSV + Settings + Backup/Restore
        av = self.client.post('/audit/', {'action': 'verify'})
        self.assertContains(av, 'intact')
        self.assertEqual(self.client.get('/audit/?export=csv').status_code, 200)
        self.assertEqual(self.client.post('/backups/now/').status_code, 302)
        dl = self.client.get('/backups/download/')
        self.assertEqual(dl.status_code, 200)
        bk_file = io.BytesIO(dl.content)
        bk_file.name = 'backup.json.gz'
        self.assertEqual(self.client.post('/backups/restore/', {'file': bk_file}).status_code, 302)

        # Create data_entry user (temp password -> forced change -> verify role boundaries)
        self.client.post('/users/', {
            'action': 'create', 'username': 'clerk1', 'full_name': 'Clerk One',
            'role': 'data_entry', 'password': 'TempPass123', 'password2': 'TempPass123',
        })
        self.client.get('/logout/')
        login_clerk = self.client.post('/login/', {'username': 'clerk1', 'password': 'TempPass123'})
        self.assertRedirects(login_clerk, '/change-password/?forced=1')
        self.assertRedirects(self.client.post('/change-password/', {
            'old_password': 'TempPass123', 'new_password': 'ClerkPass123', 'new_password2': 'ClerkPass123',
        }), '/')
        # Data entry allowed to edit staff & export, denied delete staff & sanctioned edit & settings
        self.assertEqual(self.client.get('/staff/export/csv/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/staff/{sid2}/delete/').status_code, 403)
        self.assertEqual(self.client.post('/sanctioned/save/', {'unit_id': tangi_id, f'count_{des_fc}': '99'}).status_code, 302)
        self.assertEqual(self.client.get('/settings/').status_code, 302)

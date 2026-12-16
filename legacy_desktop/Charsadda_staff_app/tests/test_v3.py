import json, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import staff_db
from staff_db import StaffDB
staff_db.PBKDF2_ITERATIONS = 2000
import areas, reports, urdu


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.db = StaffDB(os.path.join(self.d, 's.db'))
        self.db.create_user('admin', 'Admin', 'admin', 'Admin1234'); self.db.authenticate('admin', 'Admin1234')
        self.u = {u['name']: u['id'] for u in self.db.units()}
        self.des = {d['short']: d['id'] for d in self.db.designations()}
        self.tangi = self.u['PS Tangi']

    def staff(self, name, status='On duty', unit=None):
        return self.db.save_staff(None, name=name, designation_id=self.des['FC'], unit_id=unit or self.tangi, status=status)


class Resources(Base):
    def test_seeded_and_set(self):
        items = self.db.item_types()
        self.assertGreaterEqual(len(items), 20)
        self.assertTrue(all(i['name_ur'] for i in items))
        iid = items[0]['id']
        self.db.set_unit_item(self.tangi, iid, 3, 2, 1, 'one in workshop')
        r = self.db.get_unit_item(self.tangi, iid)
        self.assertEqual((r['sanctioned'], r['held'], r['unserviceable']), (3, 2, 1))
        with self.assertRaises(ValueError):
            self.db.set_unit_item(self.tangi, iid, 3, 1, 2)          # unserviceable > held
        with self.assertRaises(ValueError):
            self.db.set_unit_item(self.tangi, iid, -1, 0, 0)

    def test_viewer_cannot_edit(self):
        self.db.create_user('viewer1', 'V', 'viewer', 'Passw0rd99'); self.db.logout(); self.db.authenticate('viewer1', 'Passw0rd99')
        with self.assertRaises(PermissionError):
            self.db.set_unit_item(self.tangi, self.db.item_types()[0]['id'], 1, 1, 0)


class Roster(Base):
    def test_duty_overlap_and_copy(self):
        a, b = self.staff('Officer A'), self.staff('Officer B')
        c = self.staff('Officer C')
        naka = next(t['id'] for t in self.db.duty_types() if t['on_sheet'])
        d1 = dict(date='2026-12-10', unit_id=self.tangi, duty_type_id=naka, point='Tangi bridge',
                  time_from='22:00', time_to='06:00', staff_ids=[a, c])
        self.db.save_duty(None, **d1)
        d2 = dict(d1, point='Bazar', time_from='05:00', time_to='08:00', staff_ids=[a, b])
        w = self.db.duty_warnings(d2)
        self.assertTrue(any('Officer A' in x for x in w), w)               # past-midnight overlap found
        self.assertFalse(any('Officer B' in x for x in w))
        with self.assertRaises(ValueError):
            self.db.save_duty(None, **dict(d1, time_from='25:00'))
        self.db.save_staff(c, name='Officer C', designation_id=self.des['FC'], unit_id=self.tangi, status='On leave')
        n, left = self.db.copy_duties('2026-12-10', '2026-12-11', self.tangi)
        self.assertEqual(n, 1); self.assertIn('Officer C', ' '.join(left))
        team = self.db.duties('2026-12-11', [self.tangi])[0]['team']
        self.assertEqual([t['name'] for t in team], ['Officer A'])


class Snapshots(Base):
    def test_trend(self):
        self.db.set_sanctioned(self.tangi, self.des['FC'], 10)
        self.staff('X1'); self.staff('X2')
        self.db.take_snapshot('2026-10')
        self.staff('X3'); self.db.take_snapshot('2026-11'); self.db.take_snapshot('2026-11')   # refresh, no duplicate
        self.assertEqual(self.db.snapshot_months(), ['2026-10', '2026-11'])
        t = self.db.trend([self.tangi], self.des['FC'])
        self.assertEqual([(m, s, p) for m, s, p, _ in t], [('2026-10', 10, 2), ('2026-11', 10, 3)])


class Areas(Base):
    def test_utm(self):
        lon, lat = areas.utm_to_ll(500000, 3770000, 42)
        self.assertAlmostEqual(lon, 69.0, places=5); self.assertAlmostEqual(lat, 34.07, delta=0.01)

    def test_geojson_import_and_lookup(self):
        ring = [[71.60, 34.20], [71.70, 34.20], [71.70, 34.30], [71.60, 34.30], [71.60, 34.20]]
        gj = {'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'properties': {'PS_NAME': 'Tangi'}, 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}]}
        p = os.path.join(self.d, 'a.geojson'); open(p, 'w').write(json.dumps(gj))
        feats = areas.read_file(p)
        self.assertEqual(len(feats), 1)
        m = areas.match_units(feats, self.db.units())
        self.assertEqual(m[0], self.tangi)
        self.db.save_areas({self.tangi: areas.to_geojson(feats[0]['rings'])}, 'TEST')
        al = areas.load(self.db)
        self.assertEqual(areas.unit_at(al, (71.65, 34.25)), self.tangi)
        self.assertIsNone(areas.unit_at(al, (71.80, 34.25)))

    def test_far_away_file_rejected(self):
        ring = [[10, 10], [11, 10], [11, 11], [10, 10]]
        gj = {'type': 'Feature', 'properties': {}, 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}
        p = os.path.join(self.d, 'b.geojson'); open(p, 'w').write(json.dumps(gj))
        with self.assertRaises(ValueError):
            areas.read_file(p)


class UrduReports(Base):
    def test_shaping(self):
        s = urdu.shape('تھانہ')
        self.assertIsInstance(s, urdu.Shaped); self.assertEqual(urdu.shape(s), s)
        self.assertEqual(urdu.R('Sanctioned', 'en'), 'Sanctioned'); self.assertNotEqual(urdu.R('Sanctioned', 'ur'), 'Sanctioned')

    def test_reports_both_languages(self):
        self.staff('Officer A')
        for lang in ('en', 'ur'):
            for fn, args in ((reports.station_return, (self.tangi,)), (reports.district_statement, ()),
                             (reports.resources_statement, ()),):
                p = os.path.join(self.d, f'{fn.__name__}_{lang}.pdf')
                fn(self.db, p, *args, lang=lang) if fn is not reports.station_return else fn(self.db, self.tangi, p, lang=lang)
                self.assertTrue(open(p, 'rb').read(5) == b'%PDF-')
            p = os.path.join(self.d, f'roster_{lang}.pdf')
            reports.duty_roster(self.db, p, '2026-12-10', [self.tangi], 'PS Tangi', lang=lang)
            reports.nakabandi_sheet(self.db, p, '2026-12-10', [self.tangi], 'PS Tangi', lang=lang)
        data = open(os.path.join(self.d, 'district_statement_ur.pdf'), 'rb').read()
        self.assertIn(b'NotoNaskh', data)                                   # Urdu font embedded


if __name__ == '__main__':
    unittest.main()


class SatelliteTiles(unittest.TestCase):
    def test_tile_maths(self):
        import sat_tiles as st
        x, y = st.tile_xy(71.6536, 34.2988, 17)
        self.assertEqual((int(x), int(y)), (91624, 52227))          # tile verified against the Esri tile map
        self.assertAlmostEqual(st.tile_lon(x, 17), 71.6536, places=9)
        self.assertAlmostEqual(st.tile_lat(y, 17), 34.2988, places=9)
        self.assertEqual(st.zoom_for(1e9, 18), 18)                   # never beyond the source's last level
        self.assertLessEqual(st.zoom_for(1000, 18), 11)

    def test_source_setting(self):
        import sat_tiles as st
        d = tempfile.mkdtemp(); db = StaffDB(os.path.join(d, 's.db'))
        self.assertEqual(st.load_source(db)['name'], 'Esri World Imagery')
        db._put_setting('sat_source', json.dumps({'url': 'D:\\\\img\\\\{z}\\\\{x}\\\\{y}.jpg', 'max_zoom': 17}))
        s = st.load_source(db)
        self.assertEqual(s['max_zoom'], 17); self.assertTrue(st.is_local(s['url']))

    def test_local_folder_tiles(self):
        import sat_tiles as st
        from PIL import Image
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, '5', '3'))
        Image.new('RGB', (256, 256), (10, 120, 30)).save(os.path.join(d, '5', '3', '7.jpg'))
        c = st.TileCache(d, {'url': os.path.join(d, '{z}', '{x}', '{y}.jpg'), 'key': 'x', 'max_zoom': 18})
        self.assertIsNotNone(c.cached((5, 3, 7))); self.assertIsNone(c.cached((5, 3, 8)))
        c.close()


class Headquarters(Base):
    def test_dpo_office_seeded_once(self):
        hq = self.db.con.execute("SELECT * FROM units WHERE kind='Headquarters'").fetchall()
        self.assertEqual(len(hq), 1)
        self.assertEqual(hq[0]['name'], 'DPO Office Charsadda')
        self.assertAlmostEqual(hq[0]['lat'], 34.16129879447559, places=12)
        self.assertAlmostEqual(hq[0]['lon'], 71.79452776515988, places=12)
        StaffDB(self.db.path)                                    # reopening must not add a second one
        self.assertEqual(self.db.con.execute("SELECT COUNT(*) FROM units WHERE kind='Headquarters'").fetchone()[0], 1)

    def test_existing_hand_added_office_is_converted(self):
        con = self.db.con
        con.execute("DELETE FROM units WHERE kind='Headquarters'")
        con.execute("INSERT INTO units(name, kind, subdivision) VALUES ('DPO Office Charsadda', 'Office', '')"); con.commit()
        db2 = StaffDB(self.db.path)
        r = db2.con.execute("SELECT kind, lat FROM units WHERE name='DPO Office Charsadda'").fetchall()
        self.assertEqual(len(r), 1); self.assertEqual(r[0]['kind'], 'Headquarters'); self.assertAlmostEqual(r[0]['lat'], 34.1613, places=4)


class RecoveryKey(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.db = StaffDB(os.path.join(self.d, 's.db'))
        self.uid = self.db.create_user('admin', 'Admin', 'admin', 'Admin1234')
        self.key = self.db._set_recovery_key(self.uid, 'test')

    def test_key_format_and_storage(self):
        self.assertRegex(self.key, r'^[A-Z2-9]{5}(-[A-Z2-9]{5}){3}$')
        row = self.db.con.execute('SELECT rk_hash FROM users').fetchone()
        self.assertNotIn(self.db._norm_key(self.key), row[0])                # only a hash is stored

    def test_recover_then_key_is_used_up(self):
        new = self.db.recover_password('ADMIN', self.key.lower().replace('-', ' '), 'NewPass123')   # loose typing ok
        self.assertNotEqual(new, self.key)
        self.db.authenticate('admin', 'NewPass123')
        self.db.logout()
        with self.assertRaises(ValueError):
            self.db.recover_password('admin', self.key, 'Another123')         # old key no longer works
        self.db.recover_password('admin', new, 'Another123')
        acts = [r[0] for r in self.db.con.execute('SELECT action FROM audit')]
        self.assertIn('password recovered', acts)
        self.assertTrue(self.db.verify_audit()[0])

    def test_wrong_keys_lock(self):
        for _ in range(staff_db.MAX_FAILED - 1):
            with self.assertRaises(ValueError):
                self.db.recover_password('admin', 'AAAAA-AAAAA-AAAAA-AAAAA', 'NewPass123')
        with self.assertRaises(ValueError) as cm:
            self.db.recover_password('admin', 'AAAAA-AAAAA-AAAAA-AAAAA', 'NewPass123')
        self.assertIn('locked', str(cm.exception))
        with self.assertRaises(ValueError):                                     # even the right key waits for the lock
            self.db.recover_password('admin', self.key, 'NewPass123')

    def test_not_for_other_roles_and_weak_password(self):
        self.db.authenticate('admin', 'Admin1234')
        self.db.create_user('clerk', 'C', 'data_entry', 'Passw0rd99')
        with self.assertRaises(ValueError):
            self.db.recover_password('clerk', self.key, 'NewPass123')
        with self.assertRaises(ValueError):
            self.db.recover_password('admin', self.key, 'short')
        self.db.authenticate('admin', 'Admin1234')                              # weak password changed nothing

    def test_make_new_key_needs_password(self):
        self.db.authenticate('admin', 'Admin1234')
        with self.assertRaises(ValueError):
            self.db.make_recovery_key('wrong')
        k2 = self.db.make_recovery_key('Admin1234')
        with self.assertRaises(ValueError):
            self.db.recover_password('admin', self.key, 'NewPass123')           # replaced key stops working
        self.db.recover_password('admin', k2, 'NewPass123')

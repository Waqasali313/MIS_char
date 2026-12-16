import os, sqlite3, subprocess, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import staff_db
from staff_db import StaffDB
staff_db.PBKDF2_ITERATIONS = 2000          # fast hashing for tests only
import sanction_io, reports


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.db = StaffDB(os.path.join(self.d, 's.db'))
        self.u = {u['name']: u['id'] for u in self.db.units()}
        self.des = {d['short']: d['id'] for d in self.db.designations()}

    def login_as(self, role):
        name = f'{role}1'
        if not self.db.user_count():
            self.db.create_user('admin', 'Admin', 'admin', 'Admin1234')
        if role != 'admin':
            self.db.authenticate('admin', 'Admin1234')
            if not self.db.con.execute('select 1 from users where username=?', (name,)).fetchone():
                self.db.create_user(name, role, role, 'Passw0rd99')
            self.db.logout(); self.db.authenticate(name, 'Passw0rd99')
        else:
            self.db.authenticate('admin', 'Admin1234')


class Users(Base):
    def test_bootstrap_and_login(self):
        with self.assertRaises(ValueError):
            self.db.create_user('clerk', '', 'viewer', 'Abcdefg1')          # first must be admin
        self.db.create_user('admin', 'DPO Admin', 'admin', 'Admin1234')
        with self.assertRaises(ValueError):
            self.db.authenticate('admin', 'wrong')
        self.assertIsNone(self.db.user)
        self.db.authenticate('ADMIN', 'Admin1234')                         # user name case-insensitive
        self.assertEqual(self.db.user['role'], 'admin')
        row = self.db.con.execute('select pw_hash, salt from users').fetchone()
        self.assertNotIn('Admin1234', row['pw_hash']); self.assertEqual(len(row['salt']), 32)

    def test_password_rules(self):
        for bad in ('short1', 'allletters', '12345678'):
            with self.assertRaises(ValueError):
                self.db.create_user('admin', '', 'admin', bad)

    def test_lockout(self):
        self.db.create_user('admin', '', 'admin', 'Admin1234')
        for _ in range(staff_db.MAX_FAILED - 1):
            with self.assertRaises(ValueError):
                self.db.authenticate('admin', 'nope')
        with self.assertRaises(ValueError) as cm:
            self.db.authenticate('admin', 'nope')
        self.assertIn('locked', str(cm.exception))
        with self.assertRaises(ValueError):                                # even right password refused while locked
            self.db.authenticate('admin', 'Admin1234')

    def test_roles_enforced_in_data_layer(self):
        self.login_as('viewer')
        with self.assertRaises(PermissionError):
            self.db.save_staff(None, name='X', designation_id=self.des['HC'], unit_id=self.u['PS Tangi'], status='On duty')
        with self.assertRaises(PermissionError):
            self.db.set_sanctioned(self.u['PS Tangi'], self.des['HC'], 3)
        with self.assertRaises(PermissionError):
            self.db.export_staff_csv(os.path.join(self.d, 'x.csv'))
        self.db.logout(); self.login_as('data_entry')
        sid = self.db.save_staff(None, name='Y', designation_id=self.des['HC'], unit_id=self.u['PS Tangi'], status='On duty')
        with self.assertRaises(PermissionError):
            self.db.delete_staff(sid)
        with self.assertRaises(PermissionError):
            self.db.set_sanctioned(self.u['PS Tangi'], self.des['HC'], 3)

    def test_last_admin_protected_and_reset(self):
        self.login_as('admin')
        with self.assertRaises(ValueError):
            self.db.update_user(self.db.user['id'], 'Admin', 'viewer', True)
        uid = self.db.create_user('clerk', 'Clerk', 'data_entry', 'Clerk12345')
        self.db.reset_password(uid, 'Temp12345')
        self.db.logout(); u = self.db.authenticate('clerk', 'Temp12345')
        self.assertEqual(u['must_change'], 1)
        self.db.change_password('Temp12345', 'NewPass123')
        self.assertEqual(self.db.user['must_change'], 0)


class Audit(Base):
    def test_who_did_what_and_chain(self):
        self.login_as('admin')
        sid = self.db.save_staff(None, name='Ali', designation_id=self.des['ASI'], unit_id=self.u['PS Tangi'], status='On duty')
        self.db.transfer(sid, self.u['PS Mandani'], '2026-12-01')
        self.db.set_sanctioned(self.u['PS Tangi'], self.des['ASI'], 4)
        rows = self.db.audit_rows()
        acts = [(r['username'], r['action']) for r in rows]
        self.assertIn(('admin', 'add staff'), acts); self.assertIn(('admin', 'transfer'), acts)
        tr = next(r for r in rows if r['action'] == 'transfer')
        self.assertIn('Posted at: PS Tangi → PS Mandani', tr['details'])
        sc = next(r for r in rows if r['action'] == 'change sanctioned')
        self.assertIn('ASI: 0 → 4', sc['details'])
        ok, n, bad = self.db.verify_audit(); self.assertTrue(ok); self.assertGreater(n, 4)
        # tamper outside the app
        con = sqlite3.connect(self.db.path); con.execute("update audit set details='nothing' where action='transfer'"); con.commit(); con.close()
        ok, n, bad = self.db.verify_audit(); self.assertFalse(ok); self.assertEqual(bad, tr['id'])

    def test_failed_login_logged(self):
        self.db.create_user('admin', '', 'admin', 'Admin1234')
        with self.assertRaises(ValueError):
            self.db.authenticate('ghost', 'x')
        self.assertEqual(self.db.audit_rows()[0]['action'], 'login failed')


class Backups(Base):
    def test_daily_once_and_prune(self):
        p1, _ = self.db.auto_backup(); p2, _ = self.db.auto_backup()
        self.assertTrue(os.path.exists(p1)); self.assertIsNone(p2)            # once per day
        self.db._put_setting('backup_keep', '3'); self.db.con.commit()
        for i in range(5):
            self.db.auto_backup(f'test{i}'); time.sleep(1.05)
        self.assertEqual(len(self.db.list_backups()), 3)
        b = sqlite3.connect(self.db.list_backups()[0][0])
        self.assertEqual(b.execute('select count(*) from units').fetchone()[0], 43)

    def test_second_folder_unreachable_is_warning(self):
        self.db._put_setting('backup_dir2', '/proc/forbidden/x'); self.db.con.commit()
        p, warns = self.db.auto_backup('manual-test')
        self.assertTrue(os.path.exists(p)); self.assertTrue(warns)

    def test_restore_keeps_accounts_and_makes_safety_copy(self):
        old = os.path.join(self.d, 'old.db'); self.db._copy_db(old)          # backup without accounts
        self.login_as('admin')
        self.db.save_staff(None, name='After', designation_id=self.des['HC'], unit_id=self.u['PS Tangi'], status='On duty')
        safety = self.db.restore(old)
        self.assertTrue(os.path.exists(safety))
        self.assertEqual(len(self.db.find('After')), 0)
        self.assertEqual(self.db.user['username'], 'admin')                    # still logged in, account kept


class SanctionImport(Base):
    def test_template_roundtrip(self):
        from openpyxl import load_workbook
        self.login_as('admin')
        self.db.set_sanctioned(self.u['PS Tangi'], self.des['SHO'], 1)
        p = os.path.join(self.d, 't.xlsx'); n = sanction_io.write_template(self.db, p)
        self.assertEqual(n, 43)
        wb = load_workbook(p); ws = wb['Sanctioned strength']
        hdr = [c.value for c in ws[1]]
        row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == 'PS Tangi')
        self.assertEqual(row[hdr.index('SHO (Station House Officer) [SHO]')].value, 1)
        row[hdr.index('Assistant Sub-Inspector [ASI]')].value = 6
        row[hdr.index('Constable [FC]')].value = 40
        mand = next(r for r in ws.iter_rows(min_row=2) if r[0].value == 'PS Mandani')
        mand[hdr.index('Head Constable [HC]')].value = None                   # blank = unchanged
        wb.save(p)
        res = sanction_io.read_sanction_file(self.db, p)
        self.assertEqual(res['errors'], [])
        ch = {(c['unit'], c['designation']): (c['old'], c['new']) for c in res['changes']}
        self.assertEqual(ch, {('PS Tangi', 'ASI'): (0, 6), ('PS Tangi', 'FC'): (0, 40)})
        n, bk = sanction_io.apply_changes(self.db, res, 't.xlsx')
        self.assertEqual(n, 2); self.assertTrue(os.path.exists(bk))
        self.assertEqual(self.db.get_sanctioned(self.u['PS Tangi'], self.des['FC']), 40)
        self.assertEqual(sum(r['action'] == 'change sanctioned' for r in self.db.audit_rows()), 3)

    def test_errors_block_everything(self):
        self.login_as('admin')
        p = os.path.join(self.d, 's.csv')
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write('Unit,SHO,ASI,Bogus\nPS Tangi,1,4,9\nPS Nowhere,1,1,\nPS Prang,-2,x,\nPS Tangi,1,1,\n')
        res = sanction_io.read_sanction_file(self.db, p)
        self.assertEqual(len(res['errors']), 4)           # unknown unit, -2, x, duplicate
        self.assertEqual(len(res['warnings']), 1)         # Bogus column
        with self.assertRaises(ValueError):
            sanction_io.apply_changes(self.db, res, 's.csv')
        self.assertEqual(self.db.get_sanctioned(self.u['PS Tangi'], self.des['ASI']), 0)

    def test_viewer_cannot_import(self):
        self.login_as('viewer')
        with self.assertRaises(PermissionError):
            sanction_io.apply_changes(self.db, dict(changes=[dict(unit_id=1, designation_id=1, new=1)], errors=[]), 'x')


class Reports(Base):
    def _text(self, p):
        return subprocess.run(['pdftotext', '-layout', p, '-'], capture_output=True, text=True).stdout

    def test_three_reports(self):
        self.login_as('admin')
        self.db.set_sanctioned(self.u['PS Tangi'], self.des['ASI'], 4)
        for i in range(30):
            self.db.save_staff(None, name=f'Officer {i}', designation_id=self.des['FC'], unit_id=self.u['PP Jendi' if i % 3 else 'PS Tangi'],
                               cnic=f'17301-{i:07d}-1', status='On duty')
        a = reports.station_return(self.db, self.u['PS Tangi'], os.path.join(self.d, 'a.pdf'), personal=True)
        b = reports.district_statement(self.db, os.path.join(self.d, 'b.pdf'))
        c = reports.staff_list(self.db, os.path.join(self.d, 'c.pdf'))
        ta, tb, tc = self._text(a), self._text(b), self._text(c)
        self.assertIn('SANCTIONED STRENGTH RETURN', ta); self.assertIn('CONFIDENTIAL', ta); self.assertIn('17301-0000000-1', ta)
        self.assertIn('Page 1 of', ta); self.assertIn('Station House Officer', ta)
        self.assertIn('DISTRICT VACANCY STATEMENT', tb); self.assertIn('PS Khawajawas', tb); self.assertNotIn('CONFIDENTIAL', tb)
        self.assertIn('NOMINAL ROLL', tc); self.assertNotIn('17301-', tc)             # no personal data unless asked
        self.assertEqual(sum(r['action'] == 'print report' for r in self.db.audit_rows()), 3)

    def test_viewer_reports_without_personal_data(self):
        self.login_as('viewer')
        reports.district_statement(self.db, os.path.join(self.d, 'v.pdf'))
        with self.assertRaises(PermissionError):
            reports.staff_list(self.db, os.path.join(self.d, 'v2.pdf'), personal=True)


if __name__ == '__main__':
    unittest.main(verbosity=1)

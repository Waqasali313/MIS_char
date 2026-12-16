import csv, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from staff_db import StaffDB


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.db = StaffDB(os.path.join(self.d, 's.db'))
        self.u = {u['name']: u['id'] for u in self.db.units()}
        self.des = {d['short']: d['id'] for d in self.db.designations()}

    def add(self, name, short, unit, **k):
        return self.db.save_staff(None, name=name, designation_id=self.des[short], unit_id=self.u[unit], status=k.pop('status', 'On duty'), **k)

    def test_seed(self):
        us = self.db.units()
        self.assertEqual(sum(u['kind'] == 'Police station' for u in us), 13)
        self.assertEqual(sum(u['kind'] in ('Police post', 'Check post') for u in us), 29)
        self.assertEqual(len(self.db.children(self.u['PS Mandani'])), 4)
        self.assertEqual(len(self.db.designations()), 11)
        self.assertEqual(StaffDB(self.db.path).con.execute('select count(*) from units').fetchone()[0], 43)  # 42 PS/posts + DPO Office; no reseed

    def test_strength_and_vacancy(self):
        ps = self.u['PS Tangi']
        self.db.set_sanctioned(ps, self.des['SHO'], 1); self.db.set_sanctioned(ps, self.des['ASI'], 4)
        self.db.set_sanctioned(self.u['PP Jendi'], self.des['ASI'], 1)
        self.add('A', 'SHO', 'PS Tangi'); self.add('B', 'ASI', 'PS Tangi'); self.add('C', 'ASI', 'PP Jendi', status='On leave')
        self.add('D', 'ASI', 'PS Tangi', status='Transferred out')
        st = {r['short']: r for r in self.db.strength([ps])}
        self.assertEqual((st['SHO']['sanctioned'], st['SHO']['posted'], st['SHO']['vacant']), (1, 1, 0))
        self.assertEqual((st['ASI']['sanctioned'], st['ASI']['posted'], st['ASI']['vacant']), (4, 1, 3))
        both = {r['short']: r for r in self.db.strength([ps] + self.db.children(ps))}
        self.assertEqual((both['ASI']['sanctioned'], both['ASI']['posted'], both['ASI']['on_duty']), (5, 2, 1))
        dist = {r['short']: r for r in self.db.strength()}
        self.assertEqual(dist['ASI']['vacant'], 3)
        m = {r['unit']: r for r in self.db.vacancy_matrix()}
        self.assertEqual((m['PS Tangi']['sanctioned'], m['PS Tangi']['posted'], m['PS Tangi']['vacant']), (6, 3, 3))
        with self.assertRaises(ValueError):
            self.db.set_sanctioned(ps, self.des['HC'], -1)

    def test_excess(self):
        self.db.set_sanctioned(self.u['PS Prang'], self.des['FC'], 1)
        self.add('X', 'FC', 'PS Prang'); self.add('Y', 'FC', 'PS Prang')
        r = {r['short']: r for r in self.db.strength([self.u['PS Prang']])}['FC']
        self.assertEqual((r['vacant'], r['excess']), (0, 1))

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.add('', 'HC', 'PS Tangi')
        with self.assertRaises(ValueError):
            self.add('Bad', 'HC', 'PS Tangi', cnic='123')
        with self.assertRaises(ValueError):
            self.add('Bad', 'HC', 'PS Tangi', posting_date='15/01/2026')
        self.add('Ok', 'HC', 'PS Tangi', cnic='17301-1234567-1', belt_no='55')
        with self.assertRaises(ValueError):  # duplicate CNIC is an error
            self.add('Dup', 'HC', 'PS Tangi', cnic='17301-1234567-1')
        errs, warns = self.db.validate_staff(None, dict(name='Z', designation_id=1, belt_no='55'))
        self.assertEqual(errs, []); self.assertTrue(warns)  # duplicate belt no is a warning

    def test_find(self):
        self.add('Muhammad Ali Khan', 'SI', 'PS Sardheri', cnic='17301-1111111-1', phone='03001112233', belt_no='771')
        self.add('Ali Raza', 'HC', 'PP Turlandi', duty='Moharrir')
        self.add('Sajid Khan', 'FC', 'PS Tangi', status='Suspended')
        self.assertEqual(len(self.db.find('ali')), 2)
        self.assertEqual(len(self.db.find('ali khan')), 1)
        self.assertEqual(len(self.db.find('1730111111111')), 1)      # CNIC without dashes
        self.assertEqual(len(self.db.find('moharrir')), 1)
        self.assertEqual(len(self.db.find('turlandi')), 1)           # by unit
        self.assertEqual(len(self.db.find('', designation_id=self.des['FC'])), 1)
        self.assertEqual(len(self.db.find('', status='Suspended')), 1)
        self.assertEqual(len(self.db.find("'; drop table staff; --")), 0)
        self.assertEqual(len(self.db.find('')), 3)

    def test_transfer_history(self):
        s = self.add('T', 'ASI', 'PS Tangi')
        self.db.transfer(s, self.u['PS Mandani'], '2026-12-01')
        r = self.db.staff_one(s)
        self.assertEqual((r['unit_id'], r['posting_date']), (self.u['PS Mandani'], '2026-12-01'))
        ev = [h['event'] for h in self.db.history(s)]
        self.assertTrue(any('PS Tangi to PS Mandani' in e for e in ev))

    def test_units(self):
        o = self.db.save_unit(None, name='Police Lines Charsadda', kind='Office', subdivision='', lat='', lon='')
        with self.assertRaises(ValueError):
            self.db.save_unit(None, name='dpo office charsadda', kind='Office', lat='', lon='')   # name taken
        self.assertIsNotNone(self.db.unit(o))
        with self.assertRaises(ValueError):
            self.db.save_unit(None, name='Far', kind='Office', lat='31.5', lon='74.3')
        self.add('P', 'HC', 'PS Tarnab')
        with self.assertRaises(ValueError):
            self.db.delete_unit(self.u['PS Tarnab'])
        self.db.delete_unit(o)

    def test_csv_roundtrip_excel_backup(self):
        self.add('R1', 'SI', 'PS Tangi', cnic='17301-2222222-2'); self.add('R2', 'LC', 'PP Bazar')
        p = os.path.join(self.d, 'x.csv'); self.assertEqual(self.db.export_staff_csv(p), 2)
        db2 = StaffDB(os.path.join(self.d, 'b.db'))
        added, errs = db2.import_staff_csv(p)
        self.assertEqual((added, errs), (2, []))
        with open(p, 'a', newline='', encoding='utf-8') as fh:
            csv.writer(fh).writerow(['Bad', '', 'General', '', '', '', '', 'PS Tangi', '', '', '', ''])
        added, errs = db2.import_staff_csv(p)
        self.assertEqual(added, 0); self.assertEqual(len(errs), 3)  # 2 duplicate CNIC + 1 unknown designation
        try:
            import openpyxl
            x = os.path.join(self.d, 'x.xlsx'); self.db.export_excel(x)
            wb = openpyxl.load_workbook(x); self.assertEqual(wb.sheetnames, ['District summary', 'Vacancy by PS', 'Staff', 'Units'])
            self.assertEqual(wb['Units'].max_row, 44)
        except ImportError:
            pass
        bk = os.path.join(self.d, 'bk.db'); self.db.backup(bk)
        self.add('After', 'HC', 'PS Tangi'); self.db.restore(bk)
        self.assertEqual(len(self.db.find('')), 2)


if __name__ == '__main__':
    unittest.main(verbosity=1)

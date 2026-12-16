"""Database features added in v3: police-station boundaries, vehicles / weapons / equipment, duty roster,
monthly strength snapshots and Urdu names. Mixed into StaffDB (staff_db.py); uses its connection,
permission checks (_require) and change log (_audit)."""
import datetime as dt
import json

EXT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS unit_areas (
    unit_id INTEGER PRIMARY KEY REFERENCES units(id) ON DELETE CASCADE,
    geojson TEXT NOT NULL, source TEXT DEFAULT '', imported_at TEXT, imported_by TEXT);
CREATE TABLE IF NOT EXISTS item_types (
    id INTEGER PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL UNIQUE, short TEXT DEFAULT '',
    name_ur TEXT DEFAULT '', sort_order INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS unit_items (
    unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES item_types(id) ON DELETE CASCADE,
    sanctioned INTEGER NOT NULL DEFAULT 0 CHECK (sanctioned >= 0),
    held INTEGER NOT NULL DEFAULT 0 CHECK (held >= 0),
    unserviceable INTEGER NOT NULL DEFAULT 0 CHECK (unserviceable >= 0),
    remarks TEXT DEFAULT '', updated TEXT, PRIMARY KEY (unit_id, item_id));
CREATE TABLE IF NOT EXISTS duty_types (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, name_ur TEXT DEFAULT '', sort_order INTEGER DEFAULT 0,
    on_sheet INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS duties (
    id INTEGER PRIMARY KEY, date TEXT NOT NULL, unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    duty_type_id INTEGER NOT NULL REFERENCES duty_types(id), point TEXT DEFAULT '', time_from TEXT DEFAULT '',
    time_to TEXT DEFAULT '', vehicle TEXT DEFAULT '', remarks TEXT DEFAULT '', created TEXT, created_by TEXT);
CREATE INDEX IF NOT EXISTS ix_duties_date ON duties(date, unit_id);
CREATE TABLE IF NOT EXISTS duty_staff (
    duty_id INTEGER NOT NULL REFERENCES duties(id) ON DELETE CASCADE,
    staff_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE, PRIMARY KEY (duty_id, staff_id));
CREATE TABLE IF NOT EXISTS snapshots (
    month TEXT NOT NULL, unit_id INTEGER NOT NULL, designation_id INTEGER NOT NULL,
    sanctioned INTEGER, posted INTEGER, on_duty INTEGER, taken_at TEXT,
    PRIMARY KEY (month, unit_id, designation_id));
'''

ITEM_CATEGORIES = ['Vehicles', 'Weapons', 'Protective gear', 'Communication', 'Other equipment']
# Generic starting catalogue - every station's numbers start empty. Edit freely under Settings.
DEFAULT_ITEMS = [
    ('Vehicles', 'Police mobile (pick-up / double cabin)', 'Mobile', 'پولیس موبائل (پک اپ / ڈبل کیبن)'),
    ('Vehicles', 'Car / jeep', 'Car', 'کار / جیپ'),
    ('Vehicles', 'Motorcycle', 'M/cycle', 'موٹر سائیکل'),
    ('Vehicles', 'Armoured vehicle (APC)', 'APC', 'بکتر بند گاڑی (اے پی سی)'),
    ('Vehicles', 'Prisoner van', 'P/van', 'قیدی وین'),
    ('Weapons', 'SMG (sub-machine gun)', 'SMG', 'ایس ایم جی'),
    ('Weapons', 'G-3 rifle', 'G-3', 'جی تھری رائفل'),
    ('Weapons', 'MP-5', 'MP-5', 'ایم پی فائیو'),
    ('Weapons', 'Pistol', 'Pistol', 'پستول'),
    ('Weapons', 'LMG (light machine gun)', 'LMG', 'ایل ایم جی'),
    ('Weapons', 'Shotgun (repeater)', 'Shotgun', 'شاٹ گن (ریپیٹر)'),
    ('Protective gear', 'Bullet-proof jacket', 'BP jacket', 'بلٹ پروف جیکٹ'),
    ('Protective gear', 'Bullet-proof helmet', 'BP helmet', 'بلٹ پروف ہیلمٹ'),
    ('Protective gear', 'Riot gear set', 'Riot set', 'اینٹی رائٹ کٹ'),
    ('Communication', 'Wireless set (base station)', 'W/set base', 'وائرلیس سیٹ (بیس)'),
    ('Communication', 'Wireless set (handheld)', 'W/set hand', 'وائرلیس سیٹ (دستی)'),
    ('Other equipment', 'Computer', 'Computer', 'کمپیوٹر'),
    ('Other equipment', 'Printer', 'Printer', 'پرنٹر'),
    ('Other equipment', 'CCTV camera', 'CCTV', 'سی سی ٹی وی کیمرہ'),
    ('Other equipment', 'Metal detector (walk-through)', 'WTMD', 'واک تھرو گیٹ'),
    ('Other equipment', 'Metal detector (handheld)', 'HHMD', 'دستی میٹل ڈیٹیکٹر'),
    ('Other equipment', 'Generator / UPS', 'Generator', 'جنریٹر / یو پی ایس'),
]
# (name, Urdu, appears on the nakabandi / patrol sheet)
DEFAULT_DUTY_TYPES = [
    ('Nakabandi', 'ناکہ بندی', 1), ('Patrol / gasht', 'گشت', 1), ('Guard duty', 'گارد ڈیوٹی', 0),
    ('Court duty', 'عدالتی ڈیوٹی', 0), ('Escort', 'ایسکارٹ', 0), ('Picket', 'پکٹ', 0),
    ('Investigation', 'تفتیش', 0), ('Moharrir / office duty', 'محرر / دفتری ڈیوٹی', 0), ('Reserve', 'ریزرو', 0),
    ('VIP / security duty', 'وی آئی پی / سیکیورٹی ڈیوٹی', 0), ('Other duty', 'دیگر ڈیوٹی', 0),
]
# Urdu for the default rank titles (used for Urdu printing; editable under Settings -> Designations)
DESIGNATION_UR = {
    'SHO (Station House Officer)': 'ایس ایچ او', 'Inspector': 'انسپکٹر', 'Sub-Inspector': 'سب انسپکٹر',
    'Assistant Sub-Inspector': 'اسسٹنٹ سب انسپکٹر', 'Head Constable': 'ہیڈ کانسٹیبل', 'Constable': 'کانسٹیبل',
    'Lady Constable': 'لیڈی کانسٹیبل', 'Driver Constable': 'ڈرائیور کانسٹیبل', 'Computer Operator': 'کمپیوٹر آپریٹر',
    'Moharrir / Clerk': 'محرر / کلرک', 'Class-IV (Naib Qasid / Sweeper / Cook)': 'کلاس فور (نائب قاصد / خاکروب / باورچی)',
}
TIME_RE = r'^([01]\d|2[0-3]):[0-5]\d$'


def _now():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M')


class ExtMixin:
    # ------------------------------------------------------------------ schema / migration
    def _ext_schema(self):
        c = self.con
        c.executescript(EXT_SCHEMA)
        for table, col in (('units', 'name_ur'), ('designations', 'name_ur'), ('staff', 'name_ur')):
            cols = [r[1] for r in c.execute(f'PRAGMA table_info({table})')]
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT DEFAULT ''")
        for n, ur in DESIGNATION_UR.items():
            c.execute("UPDATE designations SET name_ur=? WHERE name=? AND COALESCE(name_ur,'')=''", (ur, n))
        from staff_db import HEADQUARTERS
        n, ur, la, lo, src = HEADQUARTERS
        if not c.execute("SELECT 1 FROM units WHERE kind='Headquarters'").fetchone():
            old = c.execute('SELECT id, lat FROM units WHERE lower(name)=lower(?)', (n,)).fetchone()
            if old:                                  # added earlier by hand as an office: make it the headquarters
                c.execute("UPDATE units SET kind='Headquarters', parent_id=NULL WHERE id=?", (old[0],))
                if old[1] is None:
                    c.execute('UPDATE units SET lat=?, lon=?, source=? WHERE id=?', (la, lo, src, old[0]))
            else:
                c.execute("INSERT INTO units(name, kind, subdivision, lat, lon, source, name_ur) VALUES (?,?,?,?,?,?,?)",
                          (n, 'Headquarters', '', la, lo, src, ur))
        if not c.execute('SELECT COUNT(*) FROM item_types').fetchone()[0]:
            for i, (cat, n, s, ur) in enumerate(DEFAULT_ITEMS):
                c.execute('INSERT INTO item_types(category, name, short, name_ur, sort_order) VALUES (?,?,?,?,?)', (cat, n, s, ur, i))
        if not c.execute('SELECT COUNT(*) FROM duty_types').fetchone()[0]:
            for i, (n, ur, sh) in enumerate(DEFAULT_DUTY_TYPES):
                c.execute('INSERT INTO duty_types(name, name_ur, sort_order, on_sheet) VALUES (?,?,?,?)', (n, ur, i, sh))
        c.commit()

    # ------------------------------------------------------------------ Urdu names
    def set_urdu_name(self, table, row_id, text):
        perm = {'units': 'edit_units', 'designations': 'edit_designations', 'item_types': 'edit_resources',
                'duty_types': 'edit_roster'}[table]
        self._require(perm)
        old = self.con.execute(f'SELECT name, name_ur FROM {table} WHERE id=?', (row_id,)).fetchone()
        text = (text or '').strip()
        if old and (old['name_ur'] or '') != text:
            self.con.execute(f'UPDATE {table} SET name_ur=? WHERE id=?', (text, row_id))
            self._audit('change Urdu name', table.rstrip('s'), row_id, old['name'], f'{old["name_ur"] or "(empty)"} → {text or "(empty)"}')
            self.con.commit()

    # ------------------------------------------------------------------ police-station boundaries
    def areas(self):
        return self.con.execute('SELECT a.*, u.name FROM unit_areas a JOIN units u ON u.id=a.unit_id ORDER BY u.name').fetchall()

    def save_areas(self, assignments, source):
        """assignments: {unit_id: geojson geometry dict}. Replaces boundaries of those units."""
        self._require('edit_areas')
        for uid, geom in assignments.items():
            self.con.execute('INSERT INTO unit_areas(unit_id, geojson, source, imported_at, imported_by) VALUES (?,?,?,?,?) '
                             'ON CONFLICT(unit_id) DO UPDATE SET geojson=excluded.geojson, source=excluded.source, '
                             'imported_at=excluded.imported_at, imported_by=excluded.imported_by',
                             (uid, json.dumps(geom), source, _now(), self.actor))
        self._audit('import boundaries', 'unit_areas', None, source,
                    f'{len(assignments)} police-station boundaries: ' + ', '.join(sorted(self._uname(u) for u in assignments)))
        self.con.commit()

    def delete_areas(self):
        self._require('edit_areas')
        n = self.con.execute('SELECT COUNT(*) FROM unit_areas').fetchone()[0]
        self.con.execute('DELETE FROM unit_areas')
        self._audit('delete boundaries', 'unit_areas', None, '', f'{n} boundaries removed')
        self.con.commit()

    # ------------------------------------------------------------------ vehicles, weapons, equipment
    def item_types(self, category=None):
        q, a = 'SELECT * FROM item_types', []
        if category:
            q += ' WHERE category=?'; a.append(category)
        return self.con.execute(q + ' ORDER BY sort_order, id', a).fetchall()

    def add_item_type(self, category, name, short='', name_ur=''):
        self._require('edit_resources')
        if category not in ITEM_CATEGORIES:
            raise ValueError('Unknown category.')
        if not name.strip():
            raise ValueError('Item name is required.')
        if self.con.execute('SELECT 1 FROM item_types WHERE name=?', (name.strip(),)).fetchone():
            raise ValueError('This item already exists.')
        mx = self.con.execute('SELECT COALESCE(MAX(sort_order),0) FROM item_types').fetchone()[0]
        iid = self.con.execute('INSERT INTO item_types(category, name, short, name_ur, sort_order) VALUES (?,?,?,?,?)',
                               (category, name.strip(), short.strip() or name.strip()[:10], name_ur.strip(), mx + 1)).lastrowid
        self._audit('add item type', 'item', iid, name.strip(), category)
        self.con.commit()
        return iid

    def delete_item_type(self, iid):
        self._require('edit_resources')
        n = self.con.execute('SELECT COUNT(*) FROM unit_items WHERE item_id=? AND (sanctioned>0 OR held>0)', (iid,)).fetchone()[0]
        if n:
            raise ValueError(f'{n} stations have numbers for this item; set them to 0 first.')
        r = self.con.execute('SELECT name FROM item_types WHERE id=?', (iid,)).fetchone()
        self.con.execute('DELETE FROM item_types WHERE id=?', (iid,))
        self._audit('delete item type', 'item', iid, r['name'] if r else '')
        self.con.commit()

    def get_unit_item(self, uid, iid):
        r = self.con.execute('SELECT * FROM unit_items WHERE unit_id=? AND item_id=?', (uid, iid)).fetchone()
        return dict(sanctioned=r['sanctioned'], held=r['held'], unserviceable=r['unserviceable'], remarks=r['remarks'] or '') if r \
            else dict(sanctioned=0, held=0, unserviceable=0, remarks='')

    def set_unit_item(self, uid, iid, sanctioned, held, unserviceable, remarks='', commit=True):
        self._require('edit_resources')
        vals = []
        for v, lab in ((sanctioned, 'Sanctioned'), (held, 'Held'), (unserviceable, 'Unserviceable')):
            try:
                v = int(str(v).strip() or 0)
            except ValueError:
                raise ValueError(f'{lab} must be a whole number.')
            if v < 0:
                raise ValueError(f'{lab} cannot be negative.')
            vals.append(v)
        s, h, u = vals
        if u > h:
            raise ValueError('Unserviceable cannot be more than held.')
        old = self.get_unit_item(uid, iid)
        new = dict(sanctioned=s, held=h, unserviceable=u, remarks=(remarks or '').strip())
        if old == new:
            return
        self.con.execute('INSERT INTO unit_items(unit_id, item_id, sanctioned, held, unserviceable, remarks, updated) VALUES (?,?,?,?,?,?,?) '
                         'ON CONFLICT(unit_id, item_id) DO UPDATE SET sanctioned=excluded.sanctioned, held=excluded.held, '
                         'unserviceable=excluded.unserviceable, remarks=excluded.remarks, updated=excluded.updated',
                         (uid, iid, s, h, u, new['remarks'], _now()))
        it = self.con.execute('SELECT short, name FROM item_types WHERE id=?', (iid,)).fetchone()
        diff = '; '.join(f'{k}: {old[k] or 0} → {new[k] or 0}' for k in ('sanctioned', 'held', 'unserviceable', 'remarks')
                         if old[k] != new[k])
        self._audit('change resources', 'unit_items', uid, self._uname(uid), f'{it["name"] if it else iid}: {diff}')
        if commit:
            self.con.commit()

    def resources(self, unit_ids=None, category=None):
        """Rows per item type summed over unit_ids (None = district): sanctioned, held, serviceable, unserviceable, shortage, surplus."""
        where, args = '', []
        if unit_ids is not None:
            unit_ids = list(unit_ids) or [-1]
            where = f' AND ui.unit_id IN ({",".join("?" * len(unit_ids))})'; args = unit_ids
        out = []
        for it in self.item_types(category):
            s, h, u = self.con.execute(f'SELECT COALESCE(SUM(sanctioned),0), COALESCE(SUM(held),0), COALESCE(SUM(unserviceable),0) '
                                       f'FROM unit_items ui WHERE item_id=?{where}', [it['id']] + args).fetchone()
            out.append(dict(item_id=it['id'], category=it['category'], item=it['name'], short=it['short'], name_ur=it['name_ur'],
                            sanctioned=s, held=h, unserviceable=u, serviceable=h - u, shortage=max(0, s - h), surplus=max(0, h - s)))
        return out

    # ------------------------------------------------------------------ duty roster
    def duty_types(self):
        return self.con.execute('SELECT * FROM duty_types ORDER BY sort_order, id').fetchall()

    def add_duty_type(self, name, name_ur='', on_sheet=0):
        self._require('edit_roster')
        if not name.strip():
            raise ValueError('Name is required.')
        if self.con.execute('SELECT 1 FROM duty_types WHERE name=?', (name.strip(),)).fetchone():
            raise ValueError('This duty type already exists.')
        mx = self.con.execute('SELECT COALESCE(MAX(sort_order),0) FROM duty_types').fetchone()[0]
        did = self.con.execute('INSERT INTO duty_types(name, name_ur, sort_order, on_sheet) VALUES (?,?,?,?)',
                               (name.strip(), name_ur.strip(), mx + 1, int(bool(on_sheet)))).lastrowid
        self._audit('add duty type', 'duty_type', did, name.strip())
        self.con.commit()
        return did

    def delete_duty_type(self, did):
        self._require('edit_roster')
        if self.con.execute('SELECT 1 FROM duties WHERE duty_type_id=?', (did,)).fetchone():
            raise ValueError('Duties already use this type; it cannot be deleted.')
        r = self.con.execute('SELECT name FROM duty_types WHERE id=?', (did,)).fetchone()
        self.con.execute('DELETE FROM duty_types WHERE id=?', (did,))
        self._audit('delete duty type', 'duty_type', did, r['name'] if r else '')
        self.con.commit()

    def duties(self, date, unit_ids):
        unit_ids = list(unit_ids) or [-1]
        rows = self.con.execute(f'''SELECT d.*, t.name AS duty, t.name_ur AS duty_ur, t.on_sheet, t.sort_order AS torder, u.name AS unit
            FROM duties d JOIN duty_types t ON t.id=d.duty_type_id JOIN units u ON u.id=d.unit_id
            WHERE d.date=? AND d.unit_id IN ({",".join("?" * len(unit_ids))})
            ORDER BY t.sort_order, d.time_from, d.id''', [date] + unit_ids).fetchall()
        out = []
        for r in rows:
            team = self.con.execute('''SELECT s.id, s.name, s.name_ur, s.belt_no, g.short AS dshort, g.name_ur AS dname_ur, g.sort_order
                FROM duty_staff x JOIN staff s ON s.id=x.staff_id JOIN designations g ON g.id=s.designation_id
                WHERE x.duty_id=? ORDER BY g.sort_order, s.name''', (r['id'],)).fetchall()
            out.append(dict(r, team=[dict(t) for t in team]))
        return out

    def _check_duty(self, f):
        import re
        if not f.get('unit_id'):
            raise ValueError('Choose the police station / post.')
        try:
            dt.date.fromisoformat(f.get('date', ''))
        except ValueError:
            raise ValueError('Date must be YYYY-MM-DD.')
        if not f.get('duty_type_id'):
            raise ValueError('Choose the type of duty.')
        for k in ('time_from', 'time_to'):
            v = (f.get(k) or '').strip()
            if v and not re.match(TIME_RE, v):
                raise ValueError('Times must be HH:MM in 24-hour form, e.g. 08:00 or 20:30.')
        if not f.get('staff_ids'):
            raise ValueError('Add at least one officer to the duty.')

    def duty_warnings(self, f, duty_id=None):
        """Officers who are not on duty, or already on another duty that day at an overlapping time."""
        warns = []
        def mins(t):
            return int(t[:2]) * 60 + int(t[3:]) if t else None
        a0, a1 = mins(f.get('time_from') or ''), mins(f.get('time_to') or '')
        for sid in f.get('staff_ids', []):
            s = self.staff_one(sid)
            if not s:
                continue
            if s['status'] != 'On duty':
                warns.append(f'{s["name"]} is marked "{s["status"]}".')
            for o in self.con.execute('''SELECT d.id, d.time_from, d.time_to, t.name FROM duties d JOIN duty_staff x ON x.duty_id=d.id
                    JOIN duty_types t ON t.id=d.duty_type_id WHERE x.staff_id=? AND d.date=? AND d.id != ?''',
                                      (sid, f['date'], duty_id or -1)):
                b0, b1 = mins(o['time_from']), mins(o['time_to'])
                overlap = True
                if None not in (a0, a1, b0, b1):
                    ra = [(a0, a1)] if a0 < a1 else [(a0, 1440), (0, a1)]      # duty past midnight
                    rb = [(b0, b1)] if b0 < b1 else [(b0, 1440), (0, b1)]
                    overlap = any(x0 < y1 and y0 < x1 for x0, x1 in ra for y0, y1 in rb)
                if overlap:
                    warns.append(f'{s["name"]} is already on {o["name"]} {o["time_from"]}–{o["time_to"]} that day.')
        return warns

    def save_duty(self, duty_id, **f):
        self._require('edit_roster')
        self._check_duty(f)
        cols = ['date', 'unit_id', 'duty_type_id', 'point', 'time_from', 'time_to', 'vehicle', 'remarks']
        vals = [f.get(k) if k in ('unit_id', 'duty_type_id') else (f.get(k) or '').strip() for k in cols]
        tname = self.con.execute('SELECT name FROM duty_types WHERE id=?', (f['duty_type_id'],)).fetchone()['name']
        names = ', '.join(self.staff_one(s)['name'] for s in f['staff_ids'])
        if duty_id:
            self.con.execute(f'UPDATE duties SET {", ".join(c + "=?" for c in cols)} WHERE id=?', vals + [duty_id])
            self.con.execute('DELETE FROM duty_staff WHERE duty_id=?', (duty_id,))
            action = 'change duty'
        else:
            duty_id = self.con.execute(f'INSERT INTO duties({", ".join(cols)}, created, created_by) VALUES ({",".join("?" * len(cols))},?,?)',
                                       vals + [_now(), self.actor]).lastrowid
            action = 'add duty'
        for s in dict.fromkeys(f['staff_ids']):
            self.con.execute('INSERT INTO duty_staff(duty_id, staff_id) VALUES (?,?)', (duty_id, s))
        self._audit(action, 'duty', duty_id, self._uname(f['unit_id']),
                    f'{f["date"]} {tname} {f.get("point", "")} {f.get("time_from", "")}–{f.get("time_to", "")}: {names}')
        self.con.commit()
        return duty_id

    def delete_duty(self, duty_id):
        self._require('edit_roster')
        r = self.con.execute('SELECT d.*, t.name FROM duties d JOIN duty_types t ON t.id=d.duty_type_id WHERE d.id=?', (duty_id,)).fetchone()
        self.con.execute('DELETE FROM duties WHERE id=?', (duty_id,))
        if r:
            self._audit('delete duty', 'duty', duty_id, self._uname(r['unit_id']), f'{r["date"]} {r["name"]} {r["point"]}')
        self.con.commit()

    def copy_duties(self, from_date, to_date, unit_id):
        """Copy one unit's roster to another date; officers no longer posted or not on duty are left out."""
        self._require('edit_roster')
        if self.con.execute('SELECT 1 FROM duties WHERE date=? AND unit_id=?', (to_date, unit_id)).fetchone():
            raise ValueError(f'{to_date} already has duties for this unit. Delete them first or add duties one by one.')
        n, dropped = 0, []
        for d in self.duties(from_date, [unit_id]):
            keep = []
            for t in d['team']:
                s = self.staff_one(t['id'])
                if s and s['unit_id'] == unit_id and s['status'] == 'On duty':
                    keep.append(t['id'])
                else:
                    dropped.append(t['name'])
            if not keep:
                continue
            nid = self.con.execute('''INSERT INTO duties(date, unit_id, duty_type_id, point, time_from, time_to, vehicle, remarks, created, created_by)
                VALUES (?,?,?,?,?,?,?,?,?,?)''', (to_date, unit_id, d['duty_type_id'], d['point'], d['time_from'], d['time_to'],
                                                  d['vehicle'], d['remarks'], _now(), self.actor)).lastrowid
            for s in keep:
                self.con.execute('INSERT INTO duty_staff(duty_id, staff_id) VALUES (?,?)', (nid, s))
            n += 1
        self._audit('copy duties', 'duty', None, self._uname(unit_id), f'{from_date} → {to_date}: {n} duties'
                    + (f'; left out (not on duty / transferred): {", ".join(dropped)}' if dropped else ''))
        self.con.commit()
        return n, dropped

    # ------------------------------------------------------------------ monthly snapshots and dashboard
    def take_snapshot(self, month=None):
        """Store the current sanctioned / posted / on-duty figures for every unit and rank under month (YYYY-MM).
        The current month's snapshot is simply refreshed, so the last figures of each month remain."""
        month = month or dt.date.today().strftime('%Y-%m')
        rows = []
        for u in self.units():
            for r in self.strength([u['id']]):
                if r['sanctioned'] or r['posted']:
                    rows.append((month, u['id'], r['designation_id'], r['sanctioned'], r['posted'], r['on_duty'], _now()))
        self.con.execute('DELETE FROM snapshots WHERE month=?', (month,))
        self.con.executemany('INSERT INTO snapshots VALUES (?,?,?,?,?,?,?)', rows)
        self._put_setting('last_snapshot', _now())
        self.con.commit()
        return len(rows)

    def snapshot_months(self):
        return [r[0] for r in self.con.execute('SELECT DISTINCT month FROM snapshots ORDER BY month')]

    def trend(self, unit_ids=None, designation_id=None):
        """[(month, sanctioned, posted, on_duty)] summed over unit_ids (None = district)."""
        q, a = 'SELECT month, SUM(sanctioned), SUM(posted), SUM(on_duty) FROM snapshots WHERE 1=1', []
        if unit_ids is not None:
            unit_ids = list(unit_ids) or [-1]
            q += f' AND unit_id IN ({",".join("?" * len(unit_ids))})'; a += unit_ids
        if designation_id:
            q += ' AND designation_id=?'; a.append(designation_id)
        return [tuple(r) for r in self.con.execute(q + ' GROUP BY month ORDER BY month', a)]

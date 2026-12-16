"""Data layer for the Charsadda Police Staff Manager (SQLite, no external dependencies).

Tables
  units        police stations, police posts, check posts and offices (tree via parent_id)
  designations SHO, Inspector, SI, ASI, HC, Constable ... (editable, ordered)
  sanctioned   sanctioned strength: unit x designation -> count
  staff        individual officers / officials posted to a unit
  history      transfer and status log for each staff member
  users        login accounts (PBKDF2 password hashes) and roles
  audit        change log: who did what and when, hash-chained so edits outside the app can be detected
  settings     key/value settings (backup folders, idle lock ...)
"""
import csv
import datetime as dt
import glob
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3

from ext_db import ExtMixin

SOURCE = 'PSs-PPs_Coordinates.docx (DPO office, 11 Dec 2026)'

# (name, subdivision, lat, lon) – from the DPO list
POLICE_STATIONS = [
    ('PS Charsadda (City)', 'Charsadda (City)', 34.15227, 71.7429702),
    ('PS Tarnab', '', 34.2096993, 71.6947691),
    ('PS Prang', 'Charsadda (City)', 34.1421731, 71.7391796),
    ('PS Sardheri', 'Sardheri', 34.17555, 71.861725),
    ('PS Khanmai', 'Sardheri', 34.233906, 71.8706961),
    ('PS Nisatta', 'Sardheri', 34.1115914, 71.7998683),
    ('PS Tangi', 'Tangi', 34.2987575, 71.65364),
    ('PS Umarzai', 'Tangi', 34.2441317, 71.723835),
    ('PS Mandani', 'Tangi', 34.3483596, 71.7880603),
    ('PS Shabqadar', 'Shabqadar', 34.2232051, 71.574484),
    ('PS Battagram', 'Shabqadar', 34.2202319, 71.6344556),
    ('PS Sro Killi', 'Shabqadar', 34.1987158, 71.5293418),
    ('PS Khawajawas', 'Shabqadar', 34.24318622, 71.55175634),
]
# (parent PS, name, lat, lon)
POSTS = [
    ('PS Charsadda (City)', 'PP Rajjar', 34.1805143, 71.7834031),
    ('PS Charsadda (City)', 'PP Utmanzai', 34.1996885, 71.7723788),
    ('PS Charsadda (City)', 'CP Sardaryab', 34.1312066, 71.6886734),
    ('PS Prang', 'CP Interchange Motorway', 34.12354, 71.78489),
    ('PS Sardheri', 'PP Aziz Abad', 34.13143, 71.8724483),
    ('PS Khanmai', 'PP Sarki', 34.2580505, 71.7986226),
    ('PS Khanmai', 'PP Shakh No.06', 34.2819462, 71.8091958),
    ('PS Nisatta', 'PP Turlandi', 34.090555, 71.8233499),
    ('PS Nisatta', 'PP Kalyas', 34.09312008, 71.84075683),
    ('PS Nisatta', 'CP Dheri Zardad', 34.0447217, 71.8390283),
    ('PS Tangi', 'CP Munda Head', 34.3493075, 71.5317781),
    ('PS Tangi', 'PP Jendi', 34.322307, 71.6981364),
    ('PS Tangi', 'PP Gandheri', 34.3631942, 71.666779),
    ('PS Umarzai', 'PP Ziam', 34.289492, 71.7390785),
    ('PS Umarzai', 'PP Sherpao', 34.2747817, 71.6966067),
    ('PS Mandani', 'PP Dhakki', 34.31547856, 71.78088131),
    ('PS Mandani', 'PP Cheel', 34.3807017, 71.7476167),
    ('PS Mandani', 'PP Shakoor', 34.3829133, 71.7343933),
    ('PS Mandani', 'CP Jamal Abad', 34.3650433, 71.799825),
    ('PS Shabqadar', 'CP Aranda', 34.2142384, 71.5490031),
    ('PS Shabqadar', 'CP Hajizai', 34.169969, 71.5947822),
    ('PS Shabqadar', 'PP Bazar', 34.2196361, 71.5664993),
    ('PS Shabqadar', 'PP Sadar Garhi', 34.2989765, 71.5760623),
    ('PS Shabqadar', 'PP Khair Abad', 34.2524525, 71.5611874),
    ('PS Battagram', 'CP Dildar Ghari', 34.2411141, 71.6437883),
    ('PS Battagram', 'PP Hassanzai', 34.2707664, 71.6057453),
    ('PS Sro Killi', 'CP Yakka Ghund', 34.2353085, 71.5035844),
    ('PS Sro Killi', 'PP (under construction)', 34.2155642, 71.514807),
    ('PS Khawajawas', 'PP Daryab Koroona', 34.262822, 71.541651),
]
# (name, short, is a posting rather than a rank)
DESIGNATIONS = [
    ('SHO (Station House Officer)', 'SHO', 1),
    ('Inspector', 'Insp', 0),
    ('Sub-Inspector', 'SI', 0),
    ('Assistant Sub-Inspector', 'ASI', 0),
    ('Head Constable', 'HC', 0),
    ('Constable', 'FC', 0),
    ('Lady Constable', 'LC', 0),
    ('Driver Constable', 'Driver', 0),
    ('Computer Operator', 'CO', 0),
    ('Moharrir / Clerk', 'Clerk', 0),
    ('Class-IV (Naib Qasid / Sweeper / Cook)', 'Class-IV', 0),
]
STATUSES = ['On duty', 'On leave', 'Under training', 'Attached elsewhere', 'Suspended', 'Absent', 'Transferred out', 'Retired']
NOT_COUNTED = ('Transferred out', 'Retired')  # do not count against posted strength
UNIT_KINDS = ['Headquarters', 'Police station', 'Police post', 'Check post', 'Office']
# District headquarters: (name, Urdu name, lat, lon, source). Coordinates supplied by the DPO office user, 12 Dec 2026.
HEADQUARTERS = ('DPO Office Charsadda', 'ڈی پی او آفس چارسدہ', 34.16129879447559, 71.79452776515988,
                'Coordinates supplied by the user (12 Dec 2026)')
CNIC_RE = re.compile(r'^\d{5}-\d{7}-\d$')

# ---------------------------------------------------------------- roles and permissions
ROLES = {'admin': 'Administrator', 'data_entry': 'Data entry', 'viewer': 'Viewer (read-only)'}
_ALL = {'admin', 'data_entry', 'viewer'}
PERMS = {
    'edit_staff': {'admin', 'data_entry'}, 'delete_staff': {'admin'}, 'edit_sanctioned': {'admin'},
    'edit_units': {'admin'}, 'edit_designations': {'admin'}, 'import_staff': {'admin', 'data_entry'},
    'export_data': {'admin', 'data_entry'}, 'reports': _ALL, 'backup': {'admin', 'data_entry'},
    'restore': {'admin'}, 'manage_users': {'admin'}, 'view_audit': {'admin'}, 'settings': {'admin'},
    'edit_resources': {'admin', 'data_entry'}, 'edit_roster': {'admin', 'data_entry'}, 'edit_areas': {'admin'},
}
PERM_TEXT = {
    'edit_staff': 'add or change staff records', 'delete_staff': 'delete staff records',
    'edit_sanctioned': 'change sanctioned strength', 'edit_units': 'add, change or delete stations / posts',
    'edit_designations': 'change designations', 'import_staff': 'import staff', 'export_data': 'export personal data',
    'reports': 'print reports', 'backup': 'make backups', 'restore': 'restore a backup',
    'manage_users': 'manage user accounts', 'view_audit': 'view the change log', 'settings': 'change settings',
    'edit_resources': 'change vehicles / weapons / equipment', 'edit_roster': 'change the duty roster',
    'edit_areas': 'import police-station boundaries',
}
PBKDF2_ITERATIONS = 240_000
MAX_FAILED = 5
LOCK_MINUTES = 5
STAFF_LABELS = {'name': 'Name', 'father_name': 'Father name', 'designation_id': 'Designation', 'belt_no': 'Belt No.',
                'personal_no': 'Personal No.', 'cnic': 'CNIC', 'phone': 'Phone', 'unit_id': 'Posted at',
                'posting_date': 'Posted since', 'status': 'Status', 'duty': 'Duty', 'remarks': 'Remarks',
                'name_ur': 'Name (Urdu)'}


def password_problem(pw):
    """Return a message if the password is too weak, else ''."""
    if len(pw) < 8:
        return 'Password must be at least 8 characters.'
    if not re.search(r'[A-Za-z]', pw) or not re.search(r'\d', pw):
        return 'Password must contain letters and at least one digit.'
    return ''


def _pw_hash(pw, salt_hex, iterations):
    return hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), bytes.fromhex(salt_hex), iterations).hex()


def default_db_path():
    base = os.path.join(os.path.expanduser('~'), 'Documents', 'CharsaddaPoliceStaff')
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, 'staff.db')


def now():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M')


class StaffDB(ExtMixin):
    def __init__(self, path=None):
        self.user = None            # logged-in user row; None = system (scripts / tests) with full rights
        self.path = path or default_db_path()
        self.con = sqlite3.connect(self.path)
        self.con.row_factory = sqlite3.Row
        self.con.execute('PRAGMA foreign_keys = ON')
        self._schema()
        if not self.con.execute('SELECT COUNT(*) FROM units').fetchone()[0]:
            self._seed()
        self._ext_schema()
        self._recovery_columns()

    # ------------------------------------------------------------------ schema
    def _schema(self):
        self.con.executescript('''
        CREATE TABLE IF NOT EXISTS units (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
            parent_id INTEGER REFERENCES units(id) ON DELETE SET NULL,
            subdivision TEXT DEFAULT '', lat REAL, lon REAL, phone TEXT DEFAULT '',
            notes TEXT DEFAULT '', source TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS designations (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, short TEXT NOT NULL,
            is_posting INTEGER DEFAULT 0, sort_order INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sanctioned (
            unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
            designation_id INTEGER NOT NULL REFERENCES designations(id) ON DELETE CASCADE,
            count INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
            PRIMARY KEY (unit_id, designation_id));
        CREATE TABLE IF NOT EXISTS staff (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, father_name TEXT DEFAULT '',
            designation_id INTEGER NOT NULL REFERENCES designations(id),
            belt_no TEXT DEFAULT '', personal_no TEXT DEFAULT '', cnic TEXT DEFAULT '', phone TEXT DEFAULT '',
            unit_id INTEGER REFERENCES units(id) ON DELETE SET NULL,
            posting_date TEXT DEFAULT '', status TEXT DEFAULT 'On duty', duty TEXT DEFAULT '',
            remarks TEXT DEFAULT '', created TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY, staff_id INTEGER REFERENCES staff(id) ON DELETE CASCADE,
            at TEXT, event TEXT);
        CREATE INDEX IF NOT EXISTS ix_staff_unit ON staff(unit_id);
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, full_name TEXT DEFAULT '',
            role TEXT NOT NULL, pw_hash TEXT NOT NULL, salt TEXT NOT NULL, iterations INTEGER NOT NULL,
            active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 0, failed INTEGER DEFAULT 0,
            locked_until TEXT DEFAULT '', created TEXT, last_login TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY, at TEXT, username TEXT, action TEXT, entity TEXT, entity_id INTEGER,
            entity_name TEXT, details TEXT, prev_hash TEXT, hash TEXT);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
        ''')
        self.con.commit()

    def _seed(self):
        c = self.con
        for i, (n, s, p) in enumerate(DESIGNATIONS):
            c.execute('INSERT INTO designations(name, short, is_posting, sort_order) VALUES (?,?,?,?)', (n, s, p, i))
        for n, sd, la, lo in POLICE_STATIONS:
            c.execute('INSERT INTO units(name, kind, subdivision, lat, lon, source) VALUES (?,?,?,?,?,?)',
                      (n, 'Police station', sd, la, lo, SOURCE))
        for parent, n, la, lo in POSTS:
            pid, sd = c.execute('SELECT id, subdivision FROM units WHERE name=?', (parent,)).fetchone()
            c.execute('INSERT INTO units(name, kind, parent_id, subdivision, lat, lon, source) VALUES (?,?,?,?,?,?,?)',
                      (n, 'Check post' if n.startswith('CP') else 'Police post', pid, sd, la, lo, SOURCE))
        c.commit()

    # ------------------------------------------------------------------ permissions
    @property
    def actor(self):
        return self.user['username'] if self.user else 'system'

    def can(self, perm):
        return self.user is None or self.user['role'] in PERMS.get(perm, set())

    def _require(self, perm):
        if not self.can(perm):
            raise PermissionError(f'Your account ({ROLES.get(self.user["role"], self.user["role"])}) is not allowed to '
                                  f'{PERM_TEXT.get(perm, perm)}.')

    # ------------------------------------------------------------------ change log (audit)
    def _audit(self, action, entity, entity_id=None, entity_name='', details=''):
        """Append one change-log row. Each row stores the hash of the previous row, so editing or deleting
        rows outside the app breaks the chain (see verify_audit). The caller commits."""
        last = self.con.execute('SELECT hash FROM audit ORDER BY id DESC LIMIT 1').fetchone()
        prev = last[0] if last else 'GENESIS'
        at = dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        row = [at, self.actor, action, entity, entity_id, entity_name or '', details or '']
        h = hashlib.sha256(json.dumps([prev] + row, ensure_ascii=False).encode('utf-8')).hexdigest()
        self.con.execute('INSERT INTO audit(at, username, action, entity, entity_id, entity_name, details, prev_hash, hash) '
                         'VALUES (?,?,?,?,?,?,?,?,?)', row + [prev, h])

    def audit_rows(self, text='', username='', date_from='', date_to='', limit=5000):
        q, a = 'SELECT * FROM audit WHERE 1=1', []
        for w in text.split():
            q += ' AND (action LIKE ? OR entity LIKE ? OR entity_name LIKE ? OR details LIKE ?)'; a += [f'%{w}%'] * 4
        if username:
            q += ' AND username = ? COLLATE NOCASE'; a.append(username)
        if date_from:
            q += ' AND at >= ?'; a.append(date_from)
        if date_to:
            q += ' AND at <= ?'; a.append(date_to + ' 23:59:59')
        return self.con.execute(q + ' ORDER BY id DESC LIMIT ?', a + [limit]).fetchall()

    def verify_audit(self):
        """Recompute the hash chain. Returns (ok, rows_checked, first_bad_id_or_None)."""
        prev = 'GENESIS'; n = 0
        for r in self.con.execute('SELECT * FROM audit ORDER BY id'):
            row = [r['at'], r['username'], r['action'], r['entity'], r['entity_id'], r['entity_name'], r['details']]
            h = hashlib.sha256(json.dumps([prev] + row, ensure_ascii=False).encode('utf-8')).hexdigest()
            if r['prev_hash'] != prev or r['hash'] != h:
                return False, n, r['id']
            prev = r['hash']; n += 1
        return True, n, None

    def export_audit_csv(self, path, rows):
        self._require('view_audit')
        with open(path, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh); w.writerow(['Time', 'User', 'Action', 'Item type', 'Item', 'Details'])
            for r in rows:
                w.writerow([r['at'], r['username'], r['action'], r['entity'], r['entity_name'], r['details']])
        self._audit('export', 'change log', None, os.path.basename(path), f'{len(rows)} rows exported'); self.con.commit()

    # ------------------------------------------------------------------ settings
    def get_setting(self, key, default=''):
        r = self.con.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return r[0] if r else default

    def _put_setting(self, key, value):
        self.con.execute('INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                         (key, str(value)))

    def set_setting(self, key, value):
        self._require('settings')
        old = self.get_setting(key)
        if old != str(value):
            self._put_setting(key, value)
            self._audit('change setting', 'setting', None, key, f'{old or "(empty)"} → {value or "(empty)"}')
            self.con.commit()

    # ------------------------------------------------------------------ users and login
    def user_count(self, active_only=True):
        return self.con.execute('SELECT COUNT(*) FROM users' + (' WHERE active=1' if active_only else '')).fetchone()[0]

    def list_users(self):
        return self.con.execute('SELECT * FROM users ORDER BY active DESC, role, username').fetchall()

    def create_user(self, username, full_name, role, password, must_change=False):
        bootstrap = self.user_count(active_only=False) == 0
        if not bootstrap:
            self._require('manage_users')
        username = (username or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_.-]{3,30}', username):
            raise ValueError('Username: 3–30 letters, digits, dot, dash or underscore (no spaces).')
        if role not in ROLES:
            raise ValueError('Unknown role.')
        if bootstrap and role != 'admin':
            raise ValueError('The first account must be an administrator.')
        p = password_problem(password)
        if p:
            raise ValueError(p)
        if self.con.execute('SELECT 1 FROM users WHERE username=?', (username,)).fetchone():
            raise ValueError(f'User name "{username}" already exists.')
        salt = secrets.token_hex(16)
        uid = self.con.execute('INSERT INTO users(username, full_name, role, pw_hash, salt, iterations, must_change, created) '
                               'VALUES (?,?,?,?,?,?,?,?)', (username, full_name.strip(), role,
                                                            _pw_hash(password, salt, PBKDF2_ITERATIONS), salt,
                                                            PBKDF2_ITERATIONS, int(must_change), now())).lastrowid
        self._audit('create user', 'user', uid, username, f'role {ROLES[role]}' + (' (first administrator)' if bootstrap else ''))
        self.con.commit()
        return uid

    def authenticate(self, username, password):
        """Check a login. On success sets self.user and returns the user row; otherwise raises ValueError."""
        r = self.con.execute('SELECT * FROM users WHERE username=?', ((username or '').strip(),)).fetchone()
        nowdt = dt.datetime.now()
        if r is None:
            _pw_hash(password or 'x', '00' * 16, PBKDF2_ITERATIONS)   # same work as a real check
            self._audit('login failed', 'user', None, (username or '')[:40], 'unknown user name'); self.con.commit()
            raise ValueError('Wrong user name or password.')
        if not r['active']:
            self._audit('login failed', 'user', r['id'], r['username'], 'account disabled'); self.con.commit()
            raise ValueError('This account is disabled. Ask the administrator.')
        if r['locked_until'] and r['locked_until'] > nowdt.strftime('%Y-%m-%d %H:%M:%S'):
            raise ValueError(f'Too many wrong passwords. Try again after {r["locked_until"][11:16]}.')
        if not hmac.compare_digest(_pw_hash(password or '', r['salt'], r['iterations']), r['pw_hash']):
            failed = r['failed'] + 1
            lock = (nowdt + dt.timedelta(minutes=LOCK_MINUTES)).strftime('%Y-%m-%d %H:%M:%S') if failed >= MAX_FAILED else ''
            self.con.execute('UPDATE users SET failed=?, locked_until=? WHERE id=?', (0 if lock else failed, lock, r['id']))
            self._audit('login failed', 'user', r['id'], r['username'], 'wrong password' + (f' – locked for {LOCK_MINUTES} min' if lock else ''))
            self.con.commit()
            raise ValueError(f'Too many wrong passwords. Account locked for {LOCK_MINUTES} minutes.' if lock
                             else 'Wrong user name or password.')
        self.con.execute('UPDATE users SET failed=0, locked_until="", last_login=? WHERE id=?', (now(), r['id']))
        self.user = self.con.execute('SELECT * FROM users WHERE id=?', (r['id'],)).fetchone()
        self._audit('login', 'user', r['id'], r['username'], ROLES[r['role']]); self.con.commit()
        return self.user

    def logout(self):
        if self.user:
            self._audit('logout', 'user', self.user['id'], self.user['username']); self.con.commit()
        self.user = None

    def change_password(self, old, new):
        if not self.user:
            raise ValueError('Not logged in.')
        r = self.con.execute('SELECT * FROM users WHERE id=?', (self.user['id'],)).fetchone()
        if not hmac.compare_digest(_pw_hash(old, r['salt'], r['iterations']), r['pw_hash']):
            raise ValueError('Current password is wrong.')
        p = password_problem(new)
        if p:
            raise ValueError(p)
        if new == old:
            raise ValueError('Choose a password different from the current one.')
        salt = secrets.token_hex(16)
        self.con.execute('UPDATE users SET pw_hash=?, salt=?, iterations=?, must_change=0 WHERE id=?',
                         (_pw_hash(new, salt, PBKDF2_ITERATIONS), salt, PBKDF2_ITERATIONS, r['id']))
        self._audit('change password', 'user', r['id'], r['username']); self.con.commit()
        self.user = self.con.execute('SELECT * FROM users WHERE id=?', (r['id'],)).fetchone()

    def reset_password(self, user_id, new):
        """Administrator sets a temporary password; the user must change it at next login."""
        self._require('manage_users')
        p = password_problem(new)
        if p:
            raise ValueError(p)
        r = self.con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        salt = secrets.token_hex(16)
        self.con.execute('UPDATE users SET pw_hash=?, salt=?, iterations=?, must_change=1, failed=0, locked_until="" WHERE id=?',
                         (_pw_hash(new, salt, PBKDF2_ITERATIONS), salt, PBKDF2_ITERATIONS, user_id))
        self._audit('reset password', 'user', user_id, r['username'], 'temporary password set; must change at next login')
        self.con.commit()

    # ------------------------------------------------------------------ administrator recovery key
    # A one-time key (like "K7P2M-QX9RT-4HD8W-ZB3NC") shown once to an administrator. Only a salted PBKDF2 hash is
    # stored. With it the administrator can set a new password on the log-in window if the password is forgotten;
    # it is then used up and a new key is issued. Wrong keys count as wrong passwords (same lock-out).
    def _recovery_columns(self):
        cols = [r[1] for r in self.con.execute('PRAGMA table_info(users)')]
        for c, d in (('rk_hash', "''"), ('rk_salt', "''"), ('rk_created', "''")):
            if c not in cols:
                self.con.execute(f'ALTER TABLE users ADD COLUMN {c} TEXT DEFAULT {d}')
        self.con.commit()

    @staticmethod
    def _new_key():
        abc = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'          # no I, O, 0, 1 (easy to misread)
        raw = ''.join(secrets.choice(abc) for _ in range(20))
        return '-'.join(raw[i:i + 5] for i in range(0, 20, 5))

    @staticmethod
    def _norm_key(k):
        return ''.join(ch for ch in (k or '').upper() if ch.isalnum())

    def _set_recovery_key(self, user_id, reason):
        key = self._new_key(); salt = secrets.token_hex(16)
        self.con.execute('UPDATE users SET rk_hash=?, rk_salt=?, rk_created=? WHERE id=?',
                         (_pw_hash(self._norm_key(key), salt, PBKDF2_ITERATIONS), salt, now(), user_id))
        name = self.con.execute('SELECT username FROM users WHERE id=?', (user_id,)).fetchone()[0]
        self._audit('new recovery key', 'user', user_id, name, reason)
        self.con.commit()
        return key

    def has_recovery_key(self, user_id):
        r = self.con.execute('SELECT rk_hash FROM users WHERE id=?', (user_id,)).fetchone()
        return bool(r and r[0])

    def make_recovery_key(self, password):
        """Logged-in administrator: issue a new recovery key for their own account (the old one stops working)."""
        if not self.user or self.user['role'] != 'admin':
            raise PermissionError('Only an administrator can have a recovery key.')
        r = self.con.execute('SELECT * FROM users WHERE id=?', (self.user['id'],)).fetchone()
        if not hmac.compare_digest(_pw_hash(password or '', r['salt'], r['iterations']), r['pw_hash']):
            raise ValueError('Password is wrong.')
        return self._set_recovery_key(r['id'], 'issued by the administrator (old key no longer works)')

    def recover_password(self, username, key, new_password):
        """Forgotten administrator password: set a new one with the recovery key. Returns the NEW recovery key."""
        r = self.con.execute('SELECT * FROM users WHERE username=?', ((username or '').strip(),)).fetchone()
        nowdt = dt.datetime.now()
        if r is None or r['role'] != 'admin' or not r['active'] or not r['rk_hash']:
            _pw_hash(self._norm_key(key) or 'x', '00' * 16, PBKDF2_ITERATIONS)
            self._audit('recovery failed', 'user', r['id'] if r else None, (username or '')[:40],
                        'no active administrator with a recovery key'); self.con.commit()
            raise ValueError('Recovery is not possible for this user name. Recovery keys exist only for administrators '
                             'who created one.')
        if r['locked_until'] and r['locked_until'] > nowdt.strftime('%Y-%m-%d %H:%M:%S'):
            raise ValueError(f'Too many wrong attempts. Try again after {r["locked_until"][11:16]}.')
        if not hmac.compare_digest(_pw_hash(self._norm_key(key), r['rk_salt'], PBKDF2_ITERATIONS), r['rk_hash']):
            failed = r['failed'] + 1
            lock = (nowdt + dt.timedelta(minutes=LOCK_MINUTES)).strftime('%Y-%m-%d %H:%M:%S') if failed >= MAX_FAILED else ''
            self.con.execute('UPDATE users SET failed=?, locked_until=? WHERE id=?', (0 if lock else failed, lock, r['id']))
            self._audit('recovery failed', 'user', r['id'], r['username'], 'wrong recovery key' + (f' – locked for {LOCK_MINUTES} min' if lock else ''))
            self.con.commit()
            raise ValueError(f'Too many wrong attempts. Account locked for {LOCK_MINUTES} minutes.' if lock
                             else 'The recovery key is not correct.')
        p = password_problem(new_password)
        if p:
            raise ValueError(p)
        salt = secrets.token_hex(16)
        self.con.execute('UPDATE users SET pw_hash=?, salt=?, iterations=?, must_change=0, failed=0, locked_until="" WHERE id=?',
                         (_pw_hash(new_password, salt, PBKDF2_ITERATIONS), salt, PBKDF2_ITERATIONS, r['id']))
        self._audit('password recovered', 'user', r['id'], r['username'], 'new password set with the recovery key')
        return self._set_recovery_key(r['id'], 'old key used for password recovery')

    def update_user(self, user_id, full_name, role, active):
        self._require('manage_users')
        r = self.con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if role not in ROLES:
            raise ValueError('Unknown role.')
        active = int(bool(active))
        if r['role'] == 'admin' and r['active'] and (role != 'admin' or not active):
            n_admin = self.con.execute('SELECT COUNT(*) FROM users WHERE role="admin" AND active=1').fetchone()[0]
            if n_admin <= 1:
                raise ValueError('This is the only active administrator – create another administrator first.')
        changes = []
        if (r['full_name'] or '') != full_name.strip():
            changes.append(f'name {r["full_name"] or "(empty)"} → {full_name.strip() or "(empty)"}')
        if r['role'] != role:
            changes.append(f'role {ROLES[r["role"]]} → {ROLES[role]}')
        if r['active'] != active:
            changes.append('enabled' if active else 'disabled')
        if changes:
            self.con.execute('UPDATE users SET full_name=?, role=?, active=? WHERE id=?', (full_name.strip(), role, active, user_id))
            self._audit('change user', 'user', user_id, r['username'], '; '.join(changes)); self.con.commit()

    # ------------------------------------------------------------------ automatic backups
    def backup_dir(self):
        return self.get_setting('backup_dir') or os.path.join(os.path.dirname(os.path.abspath(self.path)), 'backups')

    def auto_backup(self, reason='daily'):
        """Daily: one copy per day (skipped if today's exists). Other reasons ('before-restore', 'before-import' ...)
        always make a time-stamped copy. Copies also go to the optional second folder. Old copies beyond the
        'keep' setting (default 30) are deleted. Returns (path or None, list of warnings)."""
        warnings = []
        today = dt.date.today().isoformat()
        name = f'staff_{today}.db' if reason == 'daily' else f'staff_{today}_{dt.datetime.now():%H%M%S}_{reason}.db'
        keep = max(3, int(self.get_setting('backup_keep', '30') or 30))
        primary = self.backup_dir()
        os.makedirs(primary, exist_ok=True)
        dest = os.path.join(primary, name)
        if reason == 'daily' and os.path.exists(dest):
            return None, warnings
        self._audit('backup', 'database', None, name, f'automatic ({reason})')
        self._put_setting('last_backup', now())
        self.con.commit()
        self._copy_db(dest)
        self._prune(primary, keep)
        second = self.get_setting('backup_dir2')
        if second:
            try:
                os.makedirs(second, exist_ok=True)
                shutil.copyfile(dest, os.path.join(second, name))
                self._prune(second, keep)
            except OSError as e:
                warnings.append(f'Second backup folder not reachable ({second}): {e.strerror or e}')
        return dest, warnings

    @staticmethod
    def _prune(folder, keep):
        files = sorted(glob.glob(os.path.join(folder, 'staff_*.db')), key=os.path.getmtime, reverse=True)
        for f in files[keep:]:
            try:
                os.remove(f)
            except OSError:
                pass

    def list_backups(self):
        files = glob.glob(os.path.join(self.backup_dir(), 'staff_*.db'))
        return sorted(((f, os.path.getmtime(f), os.path.getsize(f)) for f in files), key=lambda x: -x[1])

    def _copy_db(self, dest):
        self.con.commit()
        b = sqlite3.connect(dest)
        with b:
            self.con.backup(b)
        b.close()

    # ------------------------------------------------------------------ units
    def units(self):
        return self.con.execute('SELECT * FROM units ORDER BY kind != "Office", subdivision, name').fetchall()

    def unit(self, uid):
        return self.con.execute('SELECT * FROM units WHERE id=?', (uid,)).fetchone()

    def children(self, uid):
        return [r['id'] for r in self.con.execute('SELECT id FROM units WHERE parent_id=?', (uid,))]

    def save_unit(self, uid, **f):
        self._require('edit_units')
        if not f.get('name', '').strip():
            raise ValueError('Unit name is required.')
        if f.get('kind') not in UNIT_KINDS:
            raise ValueError('Unknown unit type.')
        if self.con.execute('SELECT 1 FROM units WHERE lower(name)=lower(?) AND id IS NOT ?', (f['name'].strip(), uid)).fetchone():
            raise ValueError(f'A unit named "{f["name"].strip()}" already exists.')
        for k in ('lat', 'lon'):
            v = f.get(k)
            f[k] = float(v) if v not in (None, '') else None
        if f['lat'] is not None and not (33.5 < f['lat'] < 34.8 and 71.0 < (f['lon'] or 0) < 72.5):
            raise ValueError('Coordinates are outside the Charsadda area – check latitude / longitude.')
        cols = ['name', 'kind', 'parent_id', 'subdivision', 'lat', 'lon', 'phone', 'notes', 'name_ur']
        if uid and 'name_ur' not in f:
            f['name_ur'] = self.unit(uid)['name_ur']
        vals = [f.get(k) for k in cols]
        if uid:
            old = self.unit(uid)
            self.con.execute(f'UPDATE units SET {", ".join(c + "=?" for c in cols)} WHERE id=?', vals + [uid])
            diff = []
            for c, v in zip(cols, vals):
                ov = old[c]
                if c == 'parent_id':
                    ov, v = self._uname(ov) if ov else '(none)', self._uname(v) if v else '(none)'
                if (ov if ov is not None else '') != (v if v is not None else ''):
                    diff.append(f'{c.replace("_id", "").replace("_", " ")}: {ov if ov not in (None, "") else "(empty)"} → '
                                f'{v if v not in (None, "") else "(empty)"}')
            if diff:
                self._audit('change unit', 'unit', uid, f['name'], '; '.join(diff))
        else:
            uid = self.con.execute(f'INSERT INTO units({", ".join(cols)}) VALUES ({",".join("?" * len(cols))})', vals).lastrowid
            self._audit('add unit', 'unit', uid, f['name'], f['kind'])
        self.con.commit()
        return uid

    def delete_unit(self, uid):
        self._require('edit_units')
        n = self.con.execute('SELECT COUNT(*) FROM staff WHERE unit_id=? AND status NOT IN (?,?)', (uid, *NOT_COUNTED)).fetchone()[0]
        if n:
            raise ValueError(f'{n} staff are still posted here. Transfer them first.')
        u = self.unit(uid)
        self.con.execute('DELETE FROM units WHERE id=?', (uid,))
        self._audit('delete unit', 'unit', uid, u['name'] if u else '', u['kind'] if u else '')
        self.con.commit()

    # ------------------------------------------------------------------ designations
    def designations(self):
        return self.con.execute('SELECT * FROM designations ORDER BY sort_order, id').fetchall()

    def add_designation(self, name, short, is_posting=0):
        self._require('edit_designations')
        if not name.strip() or not short.strip():
            raise ValueError('Name and short form are required.')
        mx = self.con.execute('SELECT COALESCE(MAX(sort_order), 0) FROM designations').fetchone()[0]
        self.con.execute('INSERT INTO designations(name, short, is_posting, sort_order) VALUES (?,?,?,?)',
                         (name.strip(), short.strip(), int(is_posting), mx + 1))
        self._audit('add designation', 'designation', None, name.strip(), f'short form {short.strip()}')
        self.con.commit()

    def delete_designation(self, did):
        self._require('edit_designations')
        if self.con.execute('SELECT COUNT(*) FROM staff WHERE designation_id=?', (did,)).fetchone()[0]:
            raise ValueError('Staff records use this designation; it cannot be deleted.')
        d = self.con.execute('SELECT name FROM designations WHERE id=?', (did,)).fetchone()
        self.con.execute('DELETE FROM designations WHERE id=?', (did,))
        self._audit('delete designation', 'designation', did, d['name'] if d else '')
        self.con.commit()

    def move_designation(self, did, step):
        self._require('edit_designations')
        ds = [r['id'] for r in self.designations()]
        i = ds.index(did); j = max(0, min(len(ds) - 1, i + step))
        ds[i], ds[j] = ds[j], ds[i]
        for k, d in enumerate(ds):
            self.con.execute('UPDATE designations SET sort_order=? WHERE id=?', (k, d))
        nm = self.con.execute('SELECT name FROM designations WHERE id=?', (did,)).fetchone()['name']
        self._audit('reorder designation', 'designation', did, nm, 'moved up' if step < 0 else 'moved down')
        self.con.commit()

    # ------------------------------------------------------------------ sanctioned strength
    def get_sanctioned(self, uid, did):
        r = self.con.execute('SELECT count FROM sanctioned WHERE unit_id=? AND designation_id=?', (uid, did)).fetchone()
        return r[0] if r else 0

    def set_sanctioned(self, uid, did, count, commit=True, source=''):
        self._require('edit_sanctioned')
        count = int(count)
        if count < 0:
            raise ValueError('Sanctioned strength cannot be negative.')
        old = self.get_sanctioned(uid, did)
        self.con.execute('INSERT INTO sanctioned(unit_id, designation_id, count) VALUES (?,?,?) '
                         'ON CONFLICT(unit_id, designation_id) DO UPDATE SET count=excluded.count', (uid, did, count))
        if old != count:
            d = self.con.execute('SELECT short FROM designations WHERE id=?', (did,)).fetchone()
            self._audit('change sanctioned', 'sanctioned', uid, self._uname(uid),
                        f'{d["short"] if d else did}: {old} → {count}' + (f' ({source})' if source else ''))
        if commit:
            self.con.commit()

    def strength(self, unit_ids=None):
        """Rows: designation, sanctioned, posted, on_duty, vacant, excess. unit_ids None = whole district."""
        where, args = '', []
        if unit_ids is not None:
            unit_ids = list(unit_ids) or [-1]
            where = f'AND unit_id IN ({",".join("?" * len(unit_ids))})'; args = unit_ids
        out = []
        for d in self.designations():
            s = self.con.execute(f'SELECT COALESCE(SUM(count),0) FROM sanctioned WHERE designation_id=? {where}',
                                 [d['id']] + args).fetchone()[0]
            p = self.con.execute(f'SELECT COUNT(*) FROM staff WHERE designation_id=? AND status NOT IN (?,?) {where}',
                                 [d['id'], *NOT_COUNTED] + args).fetchone()[0]
            od = self.con.execute(f'SELECT COUNT(*) FROM staff WHERE designation_id=? AND status=? {where}',
                                  [d['id'], 'On duty'] + args).fetchone()[0]
            out.append(dict(designation_id=d['id'], designation=d['name'], short=d['short'], sanctioned=s, posted=p,
                            on_duty=od, vacant=max(0, s - p), excess=max(0, p - s)))
        return out

    def vacancy_matrix(self):
        """One row per police station (its posts included): short designation -> (sanctioned, posted)."""
        rows = []
        for u in self.con.execute('SELECT * FROM units WHERE parent_id IS NULL ORDER BY kind, subdivision, name'):
            ids = [u['id']] + self.children(u['id'])
            st = self.strength(ids)
            rows.append(dict(unit=u['name'], subdivision=u['subdivision'], strength=st,
                             sanctioned=sum(r['sanctioned'] for r in st), posted=sum(r['posted'] for r in st),
                             vacant=sum(r['vacant'] for r in st)))
        return rows

    # ------------------------------------------------------------------ staff
    def validate_staff(self, sid, f):
        errs, warns = [], []
        if not f.get('name', '').strip():
            errs.append('Name is required.')
        if not f.get('designation_id'):
            errs.append('Designation is required.')
        if f.get('cnic') and not CNIC_RE.match(f['cnic']):
            errs.append('CNIC must look like 17301-1234567-1.')
        if f.get('posting_date'):
            try:
                dt.date.fromisoformat(f['posting_date'])
            except ValueError:
                errs.append('Posting date must be YYYY-MM-DD.')
        if f.get('status') and f['status'] not in STATUSES:
            errs.append('Unknown status.')
        for col, label in (('belt_no', 'Belt No.'), ('cnic', 'CNIC'), ('personal_no', 'Personal No.')):
            v = (f.get(col) or '').strip()
            if v:
                r = self.con.execute(f'SELECT name FROM staff WHERE {col}=? AND id != ?', (v, sid or -1)).fetchone()
                if r:
                    (errs if col == 'cnic' else warns).append(f'{label} {v} is already used by {r["name"]}.')
        return errs, warns

    def _staff_val(self, col, v):
        if col == 'designation_id':
            d = self.con.execute('SELECT name FROM designations WHERE id=?', (v,)).fetchone() if v else None
            return d['name'] if d else '(none)'
        if col == 'unit_id':
            return self._uname(v)
        return v if v not in (None, '') else '(empty)'

    def save_staff(self, sid, **f):
        self._require('edit_staff')
        errs, _ = self.validate_staff(sid, f)
        if errs:
            raise ValueError('\n'.join(errs))
        cols = ['name', 'father_name', 'designation_id', 'belt_no', 'personal_no', 'cnic', 'phone', 'unit_id',
                'posting_date', 'status', 'duty', 'remarks', 'name_ur']
        if sid and 'name_ur' not in f:
            f['name_ur'] = self.staff_one(sid)['name_ur']
        vals = [(f.get(k) or '').strip() if k not in ('designation_id', 'unit_id') else f.get(k) for k in cols]
        if sid:
            old = self.staff_one(sid)
            self.con.execute(f'UPDATE staff SET {", ".join(c + "=?" for c in cols)}, updated=? WHERE id=?', vals + [now(), sid])
            if old['unit_id'] != f.get('unit_id'):
                self._log(sid, f'Transferred from {self._uname(old["unit_id"])} to {self._uname(f.get("unit_id"))}')
            if old['status'] != f.get('status'):
                self._log(sid, f'Status changed from {old["status"]} to {f.get("status")}')
            diff = [f'{STAFF_LABELS[c]}: {self._staff_val(c, old[c])} → {self._staff_val(c, v)}'
                    for c, v in zip(cols, vals) if (old[c] if old[c] is not None else '') != (v if v is not None else '')]
            if diff:
                action = 'transfer' if old['unit_id'] != f.get('unit_id') else 'change staff'
                self._audit(action, 'staff', sid, vals[0], '; '.join(diff))
        else:
            sid = self.con.execute(f'INSERT INTO staff({", ".join(cols)}, created, updated) VALUES '
                                   f'({",".join("?" * len(cols))},?,?)', vals + [now(), now()]).lastrowid
            self._log(sid, f'Record created – posted at {self._uname(f.get("unit_id"))}')
            self._audit('add staff', 'staff', sid, vals[0],
                        f'{self._staff_val("designation_id", f.get("designation_id"))}, {self._uname(f.get("unit_id"))}')
        self.con.commit()
        return sid

    def transfer(self, sid, new_unit, date=''):
        s = dict(self.staff_one(sid))
        s['unit_id'] = new_unit; s['posting_date'] = date or dt.date.today().isoformat()
        if s['status'] == 'Transferred out':
            s['status'] = 'On duty'
        return self.save_staff(sid, **s)

    def delete_staff(self, sid):
        self._require('delete_staff')
        s = self.staff_one(sid)
        self.con.execute('DELETE FROM staff WHERE id=?', (sid,))
        if s:
            self._audit('delete staff', 'staff', sid, s['name'],
                        f'{self._staff_val("designation_id", s["designation_id"])}, {self._uname(s["unit_id"])}, '
                        f'belt {s["belt_no"] or "-"}, CNIC {s["cnic"] or "-"}')
        self.con.commit()

    def _uname(self, uid):
        u = self.unit(uid) if uid else None
        return u['name'] if u else '(no unit)'

    def _log(self, sid, ev):
        self.con.execute('INSERT INTO history(staff_id, at, event) VALUES (?,?,?)', (sid, now(), ev))

    def history(self, sid):
        return self.con.execute('SELECT * FROM history WHERE staff_id=? ORDER BY id DESC', (sid,)).fetchall()

    def staff_one(self, sid):
        return self.con.execute('SELECT * FROM staff WHERE id=?', (sid,)).fetchone()

    _STAFF_SELECT = '''SELECT s.*, d.name AS designation, d.short AS dshort, d.sort_order AS dorder,
                       u.name AS unit, u.subdivision AS subdivision
                       FROM staff s JOIN designations d ON d.id = s.designation_id
                       LEFT JOIN units u ON u.id = s.unit_id'''

    def staff_list(self, unit_ids=None, include_out=False):
        q, a = self._STAFF_SELECT + ' WHERE 1=1', []
        if unit_ids is not None:
            unit_ids = list(unit_ids) or [-1]
            q += f' AND s.unit_id IN ({",".join("?" * len(unit_ids))})'; a += unit_ids
        if not include_out:
            q += ' AND s.status NOT IN (?,?)'; a += list(NOT_COUNTED)
        return self.con.execute(q + ' ORDER BY d.sort_order, s.name', a).fetchall()

    def find(self, text='', designation_id=None, status=None, unit_id=None):
        """Search staff by name, father name, belt no, personal no, CNIC, phone, duty, remarks or unit name."""
        q, a = self._STAFF_SELECT + ' WHERE 1=1', []
        for word in text.split():
            like = f'%{word}%'
            q += (' AND (s.name LIKE ? OR s.father_name LIKE ? OR s.belt_no LIKE ? OR s.personal_no LIKE ? OR '
                  'REPLACE(s.cnic, "-", "") LIKE REPLACE(?, "-", "") OR s.phone LIKE ? OR s.duty LIKE ? OR '
                  's.remarks LIKE ? OR u.name LIKE ? OR d.name LIKE ? OR d.short LIKE ?)')
            a += [like] * 11
        if designation_id:
            q += ' AND s.designation_id=?'; a.append(designation_id)
        if status:
            q += ' AND s.status=?'; a.append(status)
        if unit_id:
            q += ' AND s.unit_id=?'; a.append(unit_id)
        return self.con.execute(q + ' ORDER BY d.sort_order, s.name LIMIT 2000', a).fetchall()

    # ------------------------------------------------------------------ import / export / backup
    STAFF_COLS = ['name', 'father_name', 'designation', 'belt_no', 'personal_no', 'cnic', 'phone', 'unit',
                  'posting_date', 'status', 'duty', 'remarks']

    def export_staff_csv(self, path, rows=None):
        self._require('export_data')
        rows = rows if rows is not None else self.staff_list(include_out=True)
        with open(path, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh); w.writerow(self.STAFF_COLS)
            for r in rows:
                w.writerow([r[c] if c in r.keys() else '' for c in self.STAFF_COLS])
        self._audit('export', 'staff', None, os.path.basename(path), f'{len(rows)} staff records (CSV)'); self.con.commit()
        return len(rows)

    def import_staff_csv(self, path):
        """Columns as STAFF_COLS; designation and unit are matched by name or short form. Returns (added, errors)."""
        self._require('import_staff')
        self.auto_backup('before-staff-import')
        dmap = {}
        for d in self.designations():
            dmap[d['name'].lower()] = d['id']; dmap[d['short'].lower()] = d['id']
        umap = {u['name'].lower(): u['id'] for u in self.units()}
        added, errors = 0, []
        with open(path, newline='', encoding='utf-8-sig') as fh:
            for i, r in enumerate(csv.DictReader(fh), start=2):
                r = {k.strip().lower(): (v or '').strip() for k, v in r.items() if k}
                did = dmap.get(r.get('designation', '').lower())
                uid = umap.get(r.get('unit', '').lower())
                if not did:
                    errors.append(f'Row {i}: unknown designation "{r.get("designation", "")}"'); continue
                if r.get('unit') and not uid:
                    errors.append(f'Row {i}: unknown unit "{r.get("unit")}"'); continue
                f = {k: r.get(k, '') for k in self.STAFF_COLS if k not in ('designation', 'unit')}
                f.update(designation_id=did, unit_id=uid, status=r.get('status') or 'On duty')
                if self.con.execute('SELECT 1 FROM staff WHERE name=? AND father_name=? AND designation_id=? AND belt_no=?',
                                    (f['name'], f['father_name'], did, f['belt_no'])).fetchone():
                    errors.append(f'Row {i}: {f["name"]} ({r.get("designation")}) already exists – skipped'); continue
                try:
                    self.save_staff(None, **f); added += 1
                except ValueError as e:
                    errors.append(f'Row {i}: {e}'.replace('\n', '; '))
        self._audit('import', 'staff', None, os.path.basename(path), f'{added} added, {len(errors)} rows skipped')
        self.con.commit()
        return added, errors

    def export_excel(self, path):
        self._require('export_data')
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        head = Font(bold=True, color='FFFFFF'); fill = PatternFill('solid', fgColor='1F3A93')

        def header(ws, cols):
            ws.append(cols)
            for c in ws[ws.max_row]:
                c.font = head; c.fill = fill; c.alignment = Alignment(wrap_text=True, vertical='center')

        ws = wb.active; ws.title = 'District summary'
        header(ws, ['Designation', 'Sanctioned', 'Posted', 'On duty', 'Vacant', 'Excess'])
        for r in self.strength():
            ws.append([r['designation'], r['sanctioned'], r['posted'], r['on_duty'], r['vacant'], r['excess']])
        ds = self.designations()
        ws = wb.create_sheet('Vacancy by PS')
        header(ws, ['Police station', 'Sub-division'] + [f'{d["short"]} S/P' for d in ds] + ['Total sanctioned', 'Total posted', 'Total vacant'])
        for m in self.vacancy_matrix():
            ws.append([m['unit'], m['subdivision']] + [f'{r["sanctioned"]}/{r["posted"]}' for r in m['strength']]
                      + [m['sanctioned'], m['posted'], m['vacant']])
        ws = wb.create_sheet('Staff')
        header(ws, [c.replace('_', ' ').title() for c in self.STAFF_COLS])
        for r in self.staff_list(include_out=True):
            ws.append([r[c] for c in self.STAFF_COLS])
        ws = wb.create_sheet('Units')
        header(ws, ['Unit', 'Type', 'Parent PS', 'Sub-division', 'Latitude', 'Longitude', 'Phone', 'Source'])
        for u in self.units():
            ws.append([u['name'], u['kind'], self._uname(u['parent_id']) if u['parent_id'] else '', u['subdivision'],
                       u['lat'], u['lon'], u['phone'], u['source']])
        for w in wb.worksheets:
            for col in w.columns:
                w.column_dimensions[col[0].column_letter].width = min(40, max(10, max(len(str(c.value or '')) for c in col) + 2))
            w.freeze_panes = 'A2'
        wb.save(path)
        self._audit('export', 'all data', None, os.path.basename(path), 'Excel workbook incl. staff personal data'); self.con.commit()

    def backup(self, dest):
        """Manual backup to a file the user chose."""
        self._require('backup')
        self._audit('backup', 'database', None, os.path.basename(dest), 'manual backup')
        self._put_setting('last_backup', now())
        self._copy_db(dest)

    def restore(self, src):
        """Replace all data with a backup. A safety copy of the current data is made first. If the backup has no
        user accounts (made by an older version), the current accounts are kept so nobody is locked out."""
        self._require('restore')
        test = sqlite3.connect(src)
        try:
            tabs = {r[0] for r in test.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            has_users = 'users' in tabs and test.execute('SELECT COUNT(*) FROM users WHERE active=1').fetchone()[0] > 0
        finally:
            test.close()
        if not {'units', 'staff', 'designations', 'sanctioned'} <= tabs:
            raise ValueError('That file is not a Staff Manager backup.')
        safety, _ = self.auto_backup('before-restore')
        users = [dict(r) for r in self.list_users()] if not has_users else []
        me = self.user['username'] if self.user else None
        self.con.close()
        shutil.copyfile(src, self.path)
        self.__init__(self.path)
        for u in users:
            if not self.con.execute('SELECT 1 FROM users WHERE username=?', (u['username'],)).fetchone():
                cols = [k for k in u if k != 'id']
                self.con.execute(f'INSERT INTO users({",".join(cols)}) VALUES ({",".join("?" * len(cols))})', [u[k] for k in cols])
        if me:
            self.user = self.con.execute('SELECT * FROM users WHERE username=?', (me,)).fetchone()
        self._audit('restore', 'database', None, os.path.basename(src),
                    f'data replaced from backup; previous data saved as {os.path.basename(safety)}')
        self.con.commit()
        return safety

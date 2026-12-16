"""Django / PostgreSQL service layer preserving 100% of Charsadda Police Staff Manager v3.3 business logic."""
import csv
import datetime as dt
import gzip
import hashlib
import hmac
import io
import json
import re
import secrets

from django.db import connection, transaction
from django.db.models import Count, F, Max, Q, Sum

from core.models import (
    AppUser,
    AuditEntry,
    BackupRecord,
    Designation,
    Duty,
    DutyStaff,
    DutyType,
    ItemType,
    Sanctioned,
    Setting,
    Snapshot,
    Staff,
    StaffHistory,
    Unit,
    UnitArea,
    UnitItem,
)
from core.services.constants import (
    CNIC_RE,
    DEFAULT_DUTY_TYPES,
    DEFAULT_ITEMS,
    DESIGNATION_UR,
    DESIGNATIONS,
    HEADQUARTERS,
    ITEM_CATEGORIES,
    LOCK_MINUTES,
    MAX_FAILED,
    NOT_COUNTED,
    PBKDF2_ITERATIONS,
    PERM_TEXT,
    PERMS,
    POLICE_STATIONS,
    POSTS,
    ROLES,
    SOURCE,
    STAFF_COLS,
    STAFF_LABELS,
    STATUSES,
    TIME_RE,
    UNIT_KINDS,
)


def password_problem(pw):
    """Return a message if the password is too weak, else ''."""
    if len(pw) < 8:
        return 'Password must be at least 8 characters.'
    if not re.search(r'[A-Za-z]', pw) or not re.search(r'\d', pw):
        return 'Password must contain letters and at least one digit.'
    return ''


def _pw_hash(pw, salt_hex, iterations):
    return hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), bytes.fromhex(salt_hex), iterations).hex()


def now_str():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M')


def _unit_dict(u):
    if u is None:
        return None
    return {
        'id': u.id,
        'name': u.name,
        'kind': u.kind,
        'parent_id': u.parent_id,
        'subdivision': u.subdivision or '',
        'lat': u.lat,
        'lon': u.lon,
        'phone': u.phone or '',
        'notes': u.notes or '',
        'source': u.source or '',
        'name_ur': u.name_ur or '',
    }


def _des_dict(d):
    return {
        'id': d.id,
        'name': d.name,
        'short': d.short,
        'is_posting': d.is_posting,
        'sort_order': d.sort_order,
        'name_ur': d.name_ur or '',
    }


def _user_dict(u):
    if u is None:
        return None
    return {
        'id': u.id,
        'username': u.username,
        'full_name': u.full_name or '',
        'role': u.role,
        'pw_hash': u.pw_hash,
        'salt': u.salt,
        'iterations': u.iterations,
        'active': u.active,
        'must_change': u.must_change,
        'failed': u.failed,
        'locked_until': u.locked_until or '',
        'created': u.created or '',
        'last_login': u.last_login or '',
        'rk_hash': u.rk_hash or '',
        'rk_salt': u.rk_salt or '',
        'rk_created': u.rk_created or '',
    }


def _staff_dict(s, mask_personal=False):
    if s is None:
        return None
    d = getattr(s, 'designation', None)
    u = getattr(s, 'unit', None)
    return {
        'id': s.id,
        'name': s.name,
        'father_name': s.father_name or '',
        'designation_id': s.designation_id,
        'designation': d.name if d else '',
        'dshort': d.short if d else '',
        'dorder': d.sort_order if d else 0,
        'belt_no': s.belt_no or '',
        'personal_no': s.personal_no or '',
        'cnic': '' if mask_personal else (s.cnic or ''),
        'phone': '' if mask_personal else (s.phone or ''),
        'unit_id': s.unit_id,
        'unit': u.name if u else '',
        'subdivision': (u.subdivision or '') if u else '',
        'posting_date': s.posting_date or '',
        'status': s.status or 'On duty',
        'duty': s.duty or '',
        'remarks': s.remarks or '',
        'created': s.created or '',
        'updated': s.updated or '',
        'name_ur': s.name_ur or '',
    }


class StaffService:
    """Thread-safe, request-scoped service mirroring StaffDB + ExtMixin."""

    def __init__(self, user=None):
        # user: dict or AppUser or None (system)
        if isinstance(user, AppUser):
            self.user = _user_dict(user)
        else:
            self.user = user

    # ------------------------------------------------------------------ seeding
    @staticmethod
    def ensure_seeded():
        with transaction.atomic():
            Setting.objects.get_or_create(key='__audit_lock__', defaults={'value': '1'})
            if not Unit.objects.exists():
                if not Designation.objects.exists():
                    Designation.objects.bulk_create([
                        Designation(
                            name=n, short=s, is_posting=p, sort_order=i, name_ur=DESIGNATION_UR.get(n, '')
                        )
                        for i, (n, s, p) in enumerate(DESIGNATIONS)
                    ])
                Unit.objects.bulk_create([
                    Unit(name=n, kind='Police station', subdivision=sd, lat=la, lon=lo, source=SOURCE)
                    for n, sd, la, lo in POLICE_STATIONS
                ])
                ps_map = {u.name: u for u in Unit.objects.filter(kind='Police station')}
                Unit.objects.bulk_create([
                    Unit(
                        name=n,
                        kind='Check post' if n.startswith('CP') else 'Police post',
                        parent=ps_map[parent_name],
                        subdivision=ps_map[parent_name].subdivision,
                        lat=la,
                        lon=lo,
                        source=SOURCE,
                    )
                    for parent_name, n, la, lo in POSTS
                ])
            elif Designation.objects.filter(name_ur='').exists():
                for n, ur in DESIGNATION_UR.items():
                    Designation.objects.filter(name=n, name_ur='').update(name_ur=ur)

            # Headquarters (DPO Office Charsadda)
            n, ur, la, lo, src = HEADQUARTERS
            if not Unit.objects.filter(kind='Headquarters').exists():
                old = Unit.objects.filter(name__iexact=n).first()
                if old:
                    old.kind = 'Headquarters'
                    old.parent = None
                    if old.lat is None:
                        old.lat, old.lon, old.source = la, lo, src
                    if not old.name_ur:
                        old.name_ur = ur
                    old.save()
                else:
                    Unit.objects.create(
                        name=n, kind='Headquarters', subdivision='', lat=la, lon=lo, source=src, name_ur=ur
                    )

            if not ItemType.objects.exists():
                ItemType.objects.bulk_create([
                    ItemType(category=cat, name=name, short=short, name_ur=name_ur, sort_order=i)
                    for i, (cat, name, short, name_ur) in enumerate(DEFAULT_ITEMS)
                ])

            if not DutyType.objects.exists():
                DutyType.objects.bulk_create([
                    DutyType(name=name, name_ur=name_ur, sort_order=i, on_sheet=on_sheet)
                    for i, (name, name_ur, on_sheet) in enumerate(DEFAULT_DUTY_TYPES)
                ])

    # ------------------------------------------------------------------ permissions
    @property
    def actor(self):
        return self.user['username'] if self.user else 'system'

    def can(self, perm):
        return self.user is None or self.user['role'] in PERMS.get(perm, set())

    def _require(self, perm):
        if not self.can(perm):
            role = ROLES.get(self.user['role'], self.user['role'])
            raise PermissionError(f'Your account ({role}) is not allowed to {PERM_TEXT.get(perm, perm)}.')

    # ------------------------------------------------------------------ change log (audit)
    def _audit(self, action, entity, entity_id=None, entity_name='', details=''):
        # Lock a dedicated row so concurrent PostgreSQL writes never race on prev_hash
        Setting.objects.get_or_create(key='__audit_lock__', defaults={'value': '1'})
        Setting.objects.select_for_update().get(key='__audit_lock__')
        last = AuditEntry.objects.order_by('-id').values_list('hash', flat=True).first()
        prev = last or 'GENESIS'
        at = dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        row = [at, self.actor, action, entity, entity_id, entity_name or '', details or '']
        h = hashlib.sha256(json.dumps([prev] + row, ensure_ascii=False).encode('utf-8')).hexdigest()
        AuditEntry.objects.create(
            at=at,
            username=self.actor,
            action=action,
            entity=entity,
            entity_id=entity_id,
            entity_name=(entity_name or '')[:255],
            details=details or '',
            prev_hash=prev,
            hash=h,
        )

    def audit_rows(self, text='', username='', date_from='', date_to='', limit=5000):
        qs = AuditEntry.objects.all()
        for w in (text or '').split():
            qs = qs.filter(
                Q(action__icontains=w) | Q(entity__icontains=w) | Q(entity_name__icontains=w) | Q(details__icontains=w)
            )
        if username:
            qs = qs.filter(username__iexact=username)
        if date_from:
            qs = qs.filter(at__gte=date_from)
        if date_to:
            qs = qs.filter(at__lte=date_to + ' 23:59:59')
        return list(qs.order_by('-id')[:limit].values())

    def verify_audit(self):
        prev = 'GENESIS'
        n = 0
        for r in AuditEntry.objects.order_by('id').iterator():
            row = [r.at, r.username, r.action, r.entity, r.entity_id, r.entity_name, r.details]
            h = hashlib.sha256(json.dumps([prev] + row, ensure_ascii=False).encode('utf-8')).hexdigest()
            if r.prev_hash != prev or r.hash != h:
                return False, n, r.id
            prev = r.hash
            n += 1
        return True, n, None

    def export_audit_csv_bytes(self, rows):
        self._require('view_audit')
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['Time', 'User', 'Action', 'Item type', 'Item', 'Details'])
        for r in rows:
            w.writerow([r['at'], r['username'], r['action'], r['entity'], r['entity_name'], r['details']])
        with transaction.atomic():
            self._audit('export', 'change log', None, 'change_log.csv', f'{len(rows)} rows exported')
        return buf.getvalue().encode('utf-8-sig')

    # ------------------------------------------------------------------ settings
    def get_setting(self, key, default=''):
        r = Setting.objects.filter(key=key).values_list('value', flat=True).first()
        return r if r is not None else default

    def _put_setting(self, key, value):
        Setting.objects.update_or_create(key=key, defaults={'value': str(value)})

    def set_setting(self, key, value):
        self._require('settings')
        with transaction.atomic():
            old = self.get_setting(key)
            if old != str(value):
                self._put_setting(key, value)
                self._audit('change setting', 'setting', None, key, f'{old or "(empty)"} → {value or "(empty)"}')

    # ------------------------------------------------------------------ users and login
    def user_count(self, active_only=True):
        qs = AppUser.objects.all()
        if active_only:
            qs = qs.filter(active=1)
        return qs.count()

    def list_users(self):
        return [_user_dict(u) for u in AppUser.objects.order_by('-active', 'role', 'username')]

    def get_user(self, uid):
        u = AppUser.objects.filter(id=uid).first()
        return _user_dict(u)

    def create_user(self, username, full_name, role, password, must_change=False):
        with transaction.atomic():
            bootstrap = AppUser.objects.count() == 0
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
            if AppUser.objects.filter(username__iexact=username).exists():
                raise ValueError(f'User name "{username}" already exists.')
            salt = secrets.token_hex(16)
            u = AppUser.objects.create(
                username=username,
                full_name=(full_name or '').strip(),
                role=role,
                pw_hash=_pw_hash(password, salt, PBKDF2_ITERATIONS),
                salt=salt,
                iterations=PBKDF2_ITERATIONS,
                must_change=int(bool(must_change)),
                created=now_str(),
            )
            self._audit(
                'create user', 'user', u.id, username,
                f'role {ROLES[role]}' + (' (first administrator)' if bootstrap else ''),
            )
            return u.id

    def authenticate(self, username, password):
        uname = (username or '').strip()
        err_msg = None
        with transaction.atomic():
            u = AppUser.objects.select_for_update().filter(username__iexact=uname).first()
            nowdt = dt.datetime.now()
            if u is None:
                _pw_hash(password or 'x', '00' * 16, PBKDF2_ITERATIONS)
                self._audit('login failed', 'user', None, uname[:40], 'unknown user name')
                err_msg = 'Wrong user name or password.'
            elif not u.active:
                self._audit('login failed', 'user', u.id, u.username, 'account disabled')
                err_msg = 'This account is disabled. Ask the administrator.'
            elif u.locked_until and u.locked_until > nowdt.strftime('%Y-%m-%d %H:%M:%S'):
                err_msg = f'Too many wrong passwords. Try again after {u.locked_until[11:16]}.'
            elif not hmac.compare_digest(_pw_hash(password or '', u.salt, u.iterations), u.pw_hash):
                failed = u.failed + 1
                lock = (nowdt + dt.timedelta(minutes=LOCK_MINUTES)).strftime('%Y-%m-%d %H:%M:%S') if failed >= MAX_FAILED else ''
                u.failed = 0 if lock else failed
                u.locked_until = lock
                u.save(update_fields=['failed', 'locked_until'])
                self._audit(
                    'login failed', 'user', u.id, u.username,
                    'wrong password' + (f' – locked for {LOCK_MINUTES} min' if lock else ''),
                )
                err_msg = (
                    f'Too many wrong passwords. Account locked for {LOCK_MINUTES} minutes.' if lock
                    else 'Wrong user name or password.'
                )
            else:
                u.failed = 0
                u.locked_until = ''
                u.last_login = now_str()
                u.save(update_fields=['failed', 'locked_until', 'last_login'])
                self.user = _user_dict(u)
                self._audit('login', 'user', u.id, u.username, ROLES[u.role])
                return self.user
        raise ValueError(err_msg)

    def logout(self):
        if self.user:
            with transaction.atomic():
                self._audit('logout', 'user', self.user['id'], self.user['username'])
        self.user = None

    def log_lock(self):
        if self.user:
            with transaction.atomic():
                self._audit('lock', 'user', self.user['id'], self.user['username'], 'locked (idle or by user)')

    def change_password(self, old, new):
        if not self.user:
            raise ValueError('Not logged in.')
        with transaction.atomic():
            u = AppUser.objects.select_for_update().get(id=self.user['id'])
            if not hmac.compare_digest(_pw_hash(old or '', u.salt, u.iterations), u.pw_hash):
                raise ValueError('Current password is wrong.')
            p = password_problem(new)
            if p:
                raise ValueError(p)
            if new == old:
                raise ValueError('Choose a password different from the current one.')
            salt = secrets.token_hex(16)
            u.pw_hash = _pw_hash(new, salt, PBKDF2_ITERATIONS)
            u.salt = salt
            u.iterations = PBKDF2_ITERATIONS
            u.must_change = 0
            u.save(update_fields=['pw_hash', 'salt', 'iterations', 'must_change'])
            self._audit('change password', 'user', u.id, u.username)
            self.user = _user_dict(u)

    def reset_password(self, user_id, new):
        self._require('manage_users')
        p = password_problem(new)
        if p:
            raise ValueError(p)
        with transaction.atomic():
            u = AppUser.objects.select_for_update().get(id=user_id)
            salt = secrets.token_hex(16)
            u.pw_hash = _pw_hash(new, salt, PBKDF2_ITERATIONS)
            u.salt = salt
            u.iterations = PBKDF2_ITERATIONS
            u.must_change = 1
            u.failed = 0
            u.locked_until = ''
            u.save(update_fields=['pw_hash', 'salt', 'iterations', 'must_change', 'failed', 'locked_until'])
            self._audit('reset password', 'user', user_id, u.username, 'temporary password set; must change at next login')

    # ------------------------------------------------------------------ administrator recovery key
    @staticmethod
    def _new_key():
        abc = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
        raw = ''.join(secrets.choice(abc) for _ in range(20))
        return '-'.join(raw[i:i + 5] for i in range(0, 20, 5))

    @staticmethod
    def _norm_key(k):
        return ''.join(ch for ch in (k or '').upper() if ch.isalnum())

    def _set_recovery_key(self, user_id, reason):
        key = self._new_key()
        salt = secrets.token_hex(16)
        with transaction.atomic():
            u = AppUser.objects.select_for_update().get(id=user_id)
            u.rk_hash = _pw_hash(self._norm_key(key), salt, PBKDF2_ITERATIONS)
            u.rk_salt = salt
            u.rk_created = now_str()
            u.save(update_fields=['rk_hash', 'rk_salt', 'rk_created'])
            self._audit('new recovery key', 'user', user_id, u.username, reason)
        return key

    def has_recovery_key(self, user_id):
        rk = AppUser.objects.filter(id=user_id).values_list('rk_hash', flat=True).first()
        return bool(rk)

    def make_recovery_key(self, password):
        if not self.user or self.user['role'] != 'admin':
            raise PermissionError('Only an administrator can have a recovery key.')
        u = AppUser.objects.get(id=self.user['id'])
        if not hmac.compare_digest(_pw_hash(password or '', u.salt, u.iterations), u.pw_hash):
            raise ValueError('Password is wrong.')
        return self._set_recovery_key(u.id, 'issued by the administrator (old key no longer works)')

    def recover_password(self, username, key, new_password):
        uname = (username or '').strip()
        err_msg = None
        uid = None
        with transaction.atomic():
            u = AppUser.objects.select_for_update().filter(username__iexact=uname).first()
            nowdt = dt.datetime.now()
            if u is None or u.role != 'admin' or not u.active or not u.rk_hash:
                _pw_hash(self._norm_key(key) or 'x', '00' * 16, PBKDF2_ITERATIONS)
                self._audit(
                    'recovery failed', 'user', u.id if u else None, uname[:40],
                    'no active administrator with a recovery key',
                )
                err_msg = (
                    'Recovery is not possible for this user name. Recovery keys exist only for administrators '
                    'who created one.'
                )
            elif u.locked_until and u.locked_until > nowdt.strftime('%Y-%m-%d %H:%M:%S'):
                err_msg = f'Too many wrong attempts. Try again after {u.locked_until[11:16]}.'
            elif not hmac.compare_digest(_pw_hash(self._norm_key(key), u.rk_salt, PBKDF2_ITERATIONS), u.rk_hash):
                failed = u.failed + 1
                lock = (nowdt + dt.timedelta(minutes=LOCK_MINUTES)).strftime('%Y-%m-%d %H:%M:%S') if failed >= MAX_FAILED else ''
                u.failed = 0 if lock else failed
                u.locked_until = lock
                u.save(update_fields=['failed', 'locked_until'])
                self._audit(
                    'recovery failed', 'user', u.id, u.username,
                    'wrong recovery key' + (f' – locked for {LOCK_MINUTES} min' if lock else ''),
                )
                err_msg = (
                    f'Too many wrong attempts. Account locked for {LOCK_MINUTES} minutes.' if lock
                    else 'The recovery key is not correct.'
                )
            else:
                p = password_problem(new_password)
                if p:
                    raise ValueError(p)
                salt = secrets.token_hex(16)
                u.pw_hash = _pw_hash(new_password, salt, PBKDF2_ITERATIONS)
                u.salt = salt
                u.iterations = PBKDF2_ITERATIONS
                u.must_change = 0
                u.failed = 0
                u.locked_until = ''
                u.save(update_fields=['pw_hash', 'salt', 'iterations', 'must_change', 'failed', 'locked_until'])
                self._audit('password recovered', 'user', u.id, u.username, 'new password set with the recovery key')
                uid = u.id
        if err_msg:
            raise ValueError(err_msg)
        return self._set_recovery_key(uid, 'old key used for password recovery')

    def update_user(self, user_id, full_name, role, active):
        self._require('manage_users')
        if role not in ROLES:
            raise ValueError('Unknown role.')
        active = int(bool(active))
        with transaction.atomic():
            u = AppUser.objects.select_for_update().get(id=user_id)
            if u.role == 'admin' and u.active and (role != 'admin' or not active):
                n_admin = AppUser.objects.filter(role='admin', active=1).count()
                if n_admin <= 1:
                    raise ValueError('This is the only active administrator – create another administrator first.')
            changes = []
            fn = (full_name or '').strip()
            if (u.full_name or '') != fn:
                changes.append(f'name {u.full_name or "(empty)"} → {fn or "(empty)"}')
            if u.role != role:
                changes.append(f'role {ROLES[u.role]} → {ROLES[role]}')
            if u.active != active:
                changes.append('enabled' if active else 'disabled')
            if changes:
                u.full_name = fn
                u.role = role
                u.active = active
                u.save(update_fields=['full_name', 'role', 'active'])
                self._audit('change user', 'user', user_id, u.username, '; '.join(changes))

    # ------------------------------------------------------------------ units
    def units(self):
        rows = list(Unit.objects.all())
        rows.sort(key=lambda u: (u.kind != 'Office', u.subdivision or '', u.name))
        return [_unit_dict(u) for u in rows]

    def unit(self, uid):
        return _unit_dict(Unit.objects.filter(id=uid).first())

    def children(self, uid):
        return list(Unit.objects.filter(parent_id=uid).values_list('id', flat=True))

    def _uname(self, uid):
        if not uid:
            return '(no unit)'
        name = Unit.objects.filter(id=uid).values_list('name', flat=True).first()
        return name if name else '(no unit)'

    def save_unit(self, uid, **f):
        self._require('edit_units')
        name = (f.get('name') or '').strip()
        if not name:
            raise ValueError('Unit name is required.')
        if f.get('kind') not in UNIT_KINDS:
            raise ValueError('Unknown unit type.')
        qs = Unit.objects.filter(name__iexact=name)
        if uid:
            qs = qs.exclude(id=uid)
        if qs.exists():
            raise ValueError(f'A unit named "{name}" already exists.')
        for k in ('lat', 'lon'):
            v = f.get(k)
            f[k] = float(v) if v not in (None, '') else None
        if f['lat'] is not None and not (33.5 < f['lat'] < 34.8 and 71.0 < (f['lon'] or 0) < 72.5):
            raise ValueError('Coordinates are outside the Charsadda area – check latitude / longitude.')
        if uid and f.get('parent_id') == uid:
            raise ValueError('A unit cannot be its own parent.')
        cols = ['name', 'kind', 'parent_id', 'subdivision', 'lat', 'lon', 'phone', 'notes', 'name_ur']
        f['name'] = name
        with transaction.atomic():
            if uid:
                old = _unit_dict(Unit.objects.select_for_update().get(id=uid))
                if 'name_ur' not in f:
                    f['name_ur'] = old['name_ur']
                u = Unit.objects.get(id=uid)
                for c in cols:
                    val = f.get(c)
                    if c in ('subdivision', 'phone', 'notes', 'name_ur') and val is None:
                        val = ''
                    setattr(u, c, val)
                u.save()
                diff = []
                for c in cols:
                    ov = old[c]
                    v = f.get(c)
                    if c == 'parent_id':
                        ov = self._uname(ov) if ov else '(none)'
                        v = self._uname(v) if v else '(none)'
                    if (ov if ov is not None else '') != (v if v is not None else ''):
                        diff.append(
                            f'{c.replace("_id", "").replace("_", " ")}: '
                            f'{ov if ov not in (None, "") else "(empty)"} → '
                            f'{v if v not in (None, "") else "(empty)"}'
                        )
                if diff:
                    self._audit('change unit', 'unit', uid, f['name'], '; '.join(diff))
            else:
                u = Unit.objects.create(
                    name=name,
                    kind=f['kind'],
                    parent_id=f.get('parent_id') or None,
                    subdivision=(f.get('subdivision') or '').strip(),
                    lat=f.get('lat'),
                    lon=f.get('lon'),
                    phone=(f.get('phone') or '').strip(),
                    notes=(f.get('notes') or '').strip(),
                    name_ur=(f.get('name_ur') or '').strip(),
                )
                uid = u.id
                self._audit('add unit', 'unit', uid, name, f['kind'])
        return uid

    def delete_unit(self, uid):
        self._require('edit_units')
        with transaction.atomic():
            n = Staff.objects.filter(unit_id=uid).exclude(status__in=NOT_COUNTED).count()
            if n:
                raise ValueError(f'{n} staff are still posted here. Transfer them first.')
            u = Unit.objects.filter(id=uid).first()
            name = u.name if u else ''
            kind = u.kind if u else ''
            if u:
                u.delete()
            self._audit('delete unit', 'unit', uid, name, kind)

    # ------------------------------------------------------------------ designations
    def designations(self):
        return [_des_dict(d) for d in Designation.objects.order_by('sort_order', 'id')]

    def add_designation(self, name, short, is_posting=0):
        self._require('edit_designations')
        name, short = (name or '').strip(), (short or '').strip()
        if not name or not short:
            raise ValueError('Name and short form are required.')
        if Designation.objects.filter(name__iexact=name).exists():
            raise ValueError(f'Designation "{name}" already exists.')
        with transaction.atomic():
            mx = Designation.objects.aggregate(m=Max('sort_order'))['m'] or 0
            d = Designation.objects.create(name=name, short=short, is_posting=int(bool(is_posting)), sort_order=mx + 1)
            self._audit('add designation', 'designation', d.id, name, f'short form {short}')
            return d.id

    def delete_designation(self, did):
        self._require('edit_designations')
        with transaction.atomic():
            if Staff.objects.filter(designation_id=did).exists():
                raise ValueError('Staff records use this designation; it cannot be deleted.')
            d = Designation.objects.filter(id=did).first()
            name = d.name if d else ''
            if d:
                d.delete()
            self._audit('delete designation', 'designation', did, name)

    def move_designation(self, did, step):
        self._require('edit_designations')
        with transaction.atomic():
            ds = list(Designation.objects.order_by('sort_order', 'id').values_list('id', flat=True))
            i = ds.index(did)
            j = max(0, min(len(ds) - 1, i + step))
            ds[i], ds[j] = ds[j], ds[i]
            for k, d_id in enumerate(ds):
                Designation.objects.filter(id=d_id).update(sort_order=k)
            nm = Designation.objects.get(id=did).name
            self._audit('reorder designation', 'designation', did, nm, 'moved up' if step < 0 else 'moved down')

    # ------------------------------------------------------------------ sanctioned strength
    def get_sanctioned(self, uid, did):
        c = Sanctioned.objects.filter(unit_id=uid, designation_id=did).values_list('count', flat=True).first()
        return c if c is not None else 0

    def sanctioned_map(self, uid=None):
        qs = Sanctioned.objects.all()
        if uid is not None:
            qs = qs.filter(unit_id=uid)
        return {(r['unit_id'], r['designation_id']): r['count'] for r in qs.values('unit_id', 'designation_id', 'count')}

    def set_sanctioned(self, uid, did, count, source=''):
        self._require('edit_sanctioned')
        count = int(count)
        if count < 0:
            raise ValueError('Sanctioned strength cannot be negative.')
        with transaction.atomic():
            old = self.get_sanctioned(uid, did)
            Sanctioned.objects.update_or_create(unit_id=uid, designation_id=did, defaults={'count': count})
            if old != count:
                short = Designation.objects.filter(id=did).values_list('short', flat=True).first() or did
                self._audit(
                    'change sanctioned', 'sanctioned', uid, self._uname(uid),
                    f'{short}: {old} → {count}' + (f' ({source})' if source else ''),
                )

    def strength(self, unit_ids=None):
        """Rows: designation, sanctioned, posted, on_duty, vacant, excess. unit_ids None = whole district."""
        des_list = self.designations()
        s_qs = Sanctioned.objects.all()
        p_qs = Staff.objects.exclude(status__in=NOT_COUNTED)
        o_qs = Staff.objects.filter(status='On duty')
        if unit_ids is not None:
            uids = list(unit_ids) or [-1]
            s_qs = s_qs.filter(unit_id__in=uids)
            p_qs = p_qs.filter(unit_id__in=uids)
            o_qs = o_qs.filter(unit_id__in=uids)
        s_map = {r['designation_id']: r['total'] or 0 for r in s_qs.values('designation_id').annotate(total=Sum('count'))}
        p_map = {r['designation_id']: r['cnt'] for r in p_qs.values('designation_id').annotate(cnt=Count('id'))}
        o_map = {r['designation_id']: r['cnt'] for r in o_qs.values('designation_id').annotate(cnt=Count('id'))}
        out = []
        for d in des_list:
            s = s_map.get(d['id'], 0)
            p = p_map.get(d['id'], 0)
            od = o_map.get(d['id'], 0)
            out.append(dict(
                designation_id=d['id'],
                designation=d['name'],
                short=d['short'],
                name_ur=d['name_ur'],
                sanctioned=s,
                posted=p,
                on_duty=od,
                vacant=max(0, s - p),
                excess=max(0, p - s),
            ))
        return out

    def vacancy_matrix(self):
        """One row per top-level unit (its posts included): short designation -> (sanctioned, posted)."""
        des_list = self.designations()
        all_units = list(Unit.objects.filter(parent__isnull=True).order_by('kind', 'subdivision', 'name'))
        children_map = {}
        for c in Unit.objects.filter(parent__isnull=False).values('id', 'parent_id'):
            children_map.setdefault(c['parent_id'], []).append(c['id'])

        # Preload all sanctioned and staff counts grouped by (unit_id, designation_id)
        s_by_ud = {}
        for r in Sanctioned.objects.values('unit_id', 'designation_id').annotate(total=Sum('count')):
            s_by_ud[(r['unit_id'], r['designation_id'])] = r['total'] or 0
        p_by_ud = {}
        for r in Staff.objects.exclude(status__in=NOT_COUNTED).values('unit_id', 'designation_id').annotate(cnt=Count('id')):
            p_by_ud[(r['unit_id'], r['designation_id'])] = r['cnt']
        o_by_ud = {}
        for r in Staff.objects.filter(status='On duty').values('unit_id', 'designation_id').annotate(cnt=Count('id')):
            o_by_ud[(r['unit_id'], r['designation_id'])] = r['cnt']

        rows = []
        for u in all_units:
            ids = [u.id] + children_map.get(u.id, [])
            st = []
            for d in des_list:
                did = d['id']
                s = sum(s_by_ud.get((uid, did), 0) for uid in ids)
                p = sum(p_by_ud.get((uid, did), 0) for uid in ids)
                od = sum(o_by_ud.get((uid, did), 0) for uid in ids)
                st.append(dict(
                    designation_id=did, designation=d['name'], short=d['short'],
                    sanctioned=s, posted=p, on_duty=od,
                    vacant=max(0, s - p), excess=max(0, p - s),
                ))
            rows.append(dict(
                unit_id=u.id,
                unit=u.name,
                name_ur=u.name_ur or '',
                kind=u.kind,
                subdivision=u.subdivision or '',
                strength=st,
                sanctioned=sum(r['sanctioned'] for r in st),
                posted=sum(r['posted'] for r in st),
                vacant=sum(r['vacant'] for r in st),
            ))
        return rows

    # ------------------------------------------------------------------ staff
    def validate_staff(self, sid, f):
        errs, warns = [], []
        if not (f.get('name') or '').strip():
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
                qs = Staff.objects.filter(**{col: v})
                if sid:
                    qs = qs.exclude(id=sid)
                r = qs.values_list('name', flat=True).first()
                if r:
                    (errs if col == 'cnic' else warns).append(f'{label} {v} is already used by {r}.')
        return errs, warns

    def _staff_val(self, col, v):
        if col == 'designation_id':
            d = Designation.objects.filter(id=v).values_list('name', flat=True).first() if v else None
            return d if d else '(none)'
        if col == 'unit_id':
            return self._uname(v)
        return v if v not in (None, '') else '(empty)'

    def save_staff(self, sid, **f):
        self._require('edit_staff')
        errs, _ = self.validate_staff(sid, f)
        if errs:
            raise ValueError('\n'.join(errs))
        cols = [
            'name', 'father_name', 'designation_id', 'belt_no', 'personal_no',
            'cnic', 'phone', 'unit_id', 'posting_date', 'status', 'duty', 'remarks', 'name_ur',
        ]
        with transaction.atomic():
            if sid:
                s_obj = Staff.objects.select_for_update().get(id=sid)
                old = {
                    'name': s_obj.name, 'father_name': s_obj.father_name, 'designation_id': s_obj.designation_id,
                    'belt_no': s_obj.belt_no, 'personal_no': s_obj.personal_no, 'cnic': s_obj.cnic,
                    'phone': s_obj.phone, 'unit_id': s_obj.unit_id, 'posting_date': s_obj.posting_date,
                    'status': s_obj.status, 'duty': s_obj.duty, 'remarks': s_obj.remarks, 'name_ur': s_obj.name_ur,
                }
                if 'name_ur' not in f:
                    f['name_ur'] = old['name_ur']
                vals = [(f.get(k) or '').strip() if k not in ('designation_id', 'unit_id') else (f.get(k) or None) for k in cols]
                for c, v in zip(cols, vals):
                    setattr(s_obj, c, v if c in ('designation_id', 'unit_id') else v)
                s_obj.updated = now_str()
                s_obj.save()
                if old['unit_id'] != f.get('unit_id'):
                    self._log(sid, f'Transferred from {self._uname(old["unit_id"])} to {self._uname(f.get("unit_id"))}')
                if old['status'] != f.get('status'):
                    self._log(sid, f'Status changed from {old["status"]} to {f.get("status")}')
                diff = [
                    f'{STAFF_LABELS[c]}: {self._staff_val(c, old[c])} → {self._staff_val(c, v)}'
                    for c, v in zip(cols, vals)
                    if (old[c] if old[c] is not None else '') != (v if v is not None else '')
                ]
                if diff:
                    action = 'transfer' if old['unit_id'] != f.get('unit_id') else 'change staff'
                    self._audit(action, 'staff', sid, vals[0], '; '.join(diff))
            else:
                vals = {
                    c: ((f.get(c) or '').strip() if c not in ('designation_id', 'unit_id') else (f.get(c) or None))
                    for c in cols
                }
                vals['status'] = vals['status'] or 'On duty'
                vals['created'] = now_str()
                vals['updated'] = now_str()
                s_obj = Staff.objects.create(**vals)
                sid = s_obj.id
                self._log(sid, f'Record created – posted at {self._uname(f.get("unit_id"))}')
                self._audit(
                    'add staff', 'staff', sid, vals['name'],
                    f'{self._staff_val("designation_id", f.get("designation_id"))}, {self._uname(f.get("unit_id"))}',
                )
        return sid

    def transfer(self, sid, new_unit, date=''):
        s = self.staff_one(sid, mask_personal=False)
        if not s:
            raise ValueError('Staff member not found.')
        s['unit_id'] = new_unit
        s['posting_date'] = date or dt.date.today().isoformat()
        if s['status'] == 'Transferred out':
            s['status'] = 'On duty'
        return self.save_staff(sid, **s)

    def delete_staff(self, sid):
        self._require('delete_staff')
        with transaction.atomic():
            s_obj = Staff.objects.select_related('designation', 'unit').filter(id=sid).first()
            if s_obj:
                d_name = s_obj.designation.name if s_obj.designation else '(none)'
                u_name = s_obj.unit.name if s_obj.unit else '(no unit)'
                details = f'{d_name}, {u_name}, belt {s_obj.belt_no or "-"}, CNIC {s_obj.cnic or "-"}'
                name = s_obj.name
                s_obj.delete()
                self._audit('delete staff', 'staff', sid, name, details)

    def _log(self, sid, ev):
        StaffHistory.objects.create(staff_id=sid, at=now_str(), event=ev)

    def history(self, sid):
        return list(StaffHistory.objects.filter(staff_id=sid).order_by('-id').values('id', 'staff_id', 'at', 'event'))

    def staff_one(self, sid, mask_personal=None):
        if mask_personal is None:
            mask_personal = not self.can('export_data')
        s = Staff.objects.select_related('designation', 'unit').filter(id=sid).first()
        return _staff_dict(s, mask_personal=mask_personal)

    def staff_list(self, unit_ids=None, include_out=False, mask_personal=None):
        if mask_personal is None:
            mask_personal = not self.can('export_data')
        qs = Staff.objects.select_related('designation', 'unit').all()
        if unit_ids is not None:
            uids = list(unit_ids) or [-1]
            qs = qs.filter(unit_id__in=uids)
        if not include_out:
            qs = qs.exclude(status__in=NOT_COUNTED)
        qs = qs.order_by('designation__sort_order', 'name')
        return [_staff_dict(s, mask_personal=mask_personal) for s in qs]

    def find(self, text='', designation_id=None, status=None, unit_id=None, mask_personal=None):
        if mask_personal is None:
            mask_personal = not self.can('export_data')
        qs = Staff.objects.select_related('designation', 'unit').all()
        can_search_personal = self.can('export_data')
        for word in (text or '').split():
            cond = (
                Q(name__icontains=word)
                | Q(father_name__icontains=word)
                | Q(belt_no__icontains=word)
                | Q(personal_no__icontains=word)
                | Q(duty__icontains=word)
                | Q(remarks__icontains=word)
                | Q(unit__name__icontains=word)
                | Q(designation__name__icontains=word)
                | Q(designation__short__icontains=word)
            )
            if can_search_personal:
                w_nodash = word.replace('-', '')
                cond = cond | Q(phone__icontains=word) | Q(cnic__icontains=word)
                if w_nodash and w_nodash != word:
                    cond = cond | Q(cnic__icontains=w_nodash)
                elif w_nodash.isdigit() and len(w_nodash) >= 5:
                    # Match dashed CNIC when user types digits without dashes (e.g. 1730111111111)
                    if len(w_nodash) == 13:
                        dashed = f'{w_nodash[:5]}-{w_nodash[5:12]}-{w_nodash[12]}'
                        cond = cond | Q(cnic__icontains=dashed)
                    elif len(w_nodash) >= 6:
                        cond = cond | Q(cnic__icontains=f'{w_nodash[:5]}-{w_nodash[5:]}')
            qs = qs.filter(cond)
        if designation_id:
            qs = qs.filter(designation_id=designation_id)
        if status:
            qs = qs.filter(status=status)
        if unit_id:
            qs = qs.filter(unit_id=unit_id)
        qs = qs.order_by('designation__sort_order', 'name')[:2000]
        return [_staff_dict(s, mask_personal=mask_personal) for s in qs]

    # ------------------------------------------------------------------ CSV / Excel import-export
    def export_staff_csv_bytes(self, rows=None, filename='Charsadda_staff.csv'):
        self._require('export_data')
        rows = rows if rows is not None else self.staff_list(include_out=True, mask_personal=False)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(STAFF_COLS)
        for r in rows:
            w.writerow([r.get(c, '') for c in STAFF_COLS])
        with transaction.atomic():
            self._audit('export', 'staff', None, filename, f'{len(rows)} staff records (CSV)')
        return buf.getvalue().encode('utf-8-sig')

    def import_staff_csv_bytes(self, data_bytes, filename='staff.csv'):
        self._require('import_staff')
        self.auto_backup('before-staff-import')
        text = data_bytes.decode('utf-8-sig')
        dmap = {}
        for d in self.designations():
            dmap[d['name'].lower()] = d['id']
            dmap[d['short'].lower()] = d['id']
        umap = {u['name'].lower(): u['id'] for u in self.units()}
        added, errors = 0, []
        for i, r in enumerate(csv.DictReader(io.StringIO(text)), start=2):
            r = {k.strip().lower(): (v or '').strip() for k, v in r.items() if k}
            did = dmap.get(r.get('designation', '').lower())
            uid = umap.get(r.get('unit', '').lower())
            if not did:
                errors.append(f'Row {i}: unknown designation "{r.get("designation", "")}"')
                continue
            if r.get('unit') and not uid:
                errors.append(f'Row {i}: unknown unit "{r.get("unit")}"')
                continue
            f = {k: r.get(k, '') for k in STAFF_COLS if k not in ('designation', 'unit')}
            f.update(designation_id=did, unit_id=uid, status=r.get('status') or 'On duty')
            if Staff.objects.filter(
                name=f['name'], father_name=f['father_name'], designation_id=did, belt_no=f['belt_no']
            ).exists():
                errors.append(f'Row {i}: {f["name"]} ({r.get("designation")}) already exists – skipped')
                continue
            try:
                self.save_staff(None, **f)
                added += 1
            except ValueError as e:
                errors.append(f'Row {i}: {e}'.replace('\n', '; '))
        with transaction.atomic():
            self._audit('import', 'staff', None, filename, f'{added} added, {len(errors)} rows skipped')
        return added, errors

    def export_excel_bytes(self, filename='Charsadda_police_strength.xlsx'):
        self._require('export_data')
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = Workbook()
        head = Font(bold=True, color='FFFFFF')
        fill = PatternFill('solid', fgColor='1F3A93')

        def header(ws, cols):
            ws.append(cols)
            for c in ws[ws.max_row]:
                c.font = head
                c.fill = fill
                c.alignment = Alignment(wrap_text=True, vertical='center')

        ws = wb.active
        ws.title = 'District summary'
        header(ws, ['Designation', 'Sanctioned', 'Posted', 'On duty', 'Vacant', 'Excess'])
        for r in self.strength():
            ws.append([r['designation'], r['sanctioned'], r['posted'], r['on_duty'], r['vacant'], r['excess']])

        ds = self.designations()
        ws = wb.create_sheet('Vacancy by PS')
        header(
            ws,
            ['Police station', 'Sub-division'] + [f'{d["short"]} S/P' for d in ds] + ['Total sanctioned', 'Total posted', 'Total vacant'],
        )
        for m in self.vacancy_matrix():
            ws.append(
                [m['unit'], m['subdivision']]
                + [f'{r["sanctioned"]}/{r["posted"]}' for r in m['strength']]
                + [m['sanctioned'], m['posted'], m['vacant']]
            )

        ws = wb.create_sheet('Staff')
        header(ws, [c.replace('_', ' ').title() for c in STAFF_COLS])
        for r in self.staff_list(include_out=True, mask_personal=False):
            ws.append([r[c] for c in STAFF_COLS])

        ws = wb.create_sheet('Units')
        header(ws, ['Unit', 'Type', 'Parent PS', 'Sub-division', 'Latitude', 'Longitude', 'Phone', 'Source'])
        for u in self.units():
            ws.append([
                u['name'], u['kind'], self._uname(u['parent_id']) if u['parent_id'] else '',
                u['subdivision'], u['lat'], u['lon'], u['phone'], u['source'],
            ])

        for w in wb.worksheets:
            for col in w.columns:
                w.column_dimensions[col[0].column_letter].width = min(
                    40, max(10, max(len(str(c.value or '')) for c in col) + 2)
                )
            w.freeze_panes = 'A2'

        buf = io.BytesIO()
        wb.save(buf)
        with transaction.atomic():
            self._audit('export', 'all data', None, filename, 'Excel workbook incl. staff personal data')
        return buf.getvalue()

    # ------------------------------------------------------------------ Urdu names
    def set_urdu_name(self, table, row_id, text):
        perm_map = {
            'units': 'edit_units',
            'designations': 'edit_designations',
            'item_types': 'edit_resources',
            'duty_types': 'edit_roster',
        }
        model_map = {
            'units': Unit,
            'designations': Designation,
            'item_types': ItemType,
            'duty_types': DutyType,
        }
        self._require(perm_map[table])
        mdl = model_map[table]
        text = (text or '').strip()
        with transaction.atomic():
            obj = mdl.objects.select_for_update().filter(id=row_id).first()
            if obj and (obj.name_ur or '') != text:
                old_ur = obj.name_ur or ''
                obj.name_ur = text
                obj.save(update_fields=['name_ur'])
                self._audit(
                    'change Urdu name', table.rstrip('s'), row_id, obj.name,
                    f'{old_ur or "(empty)"} → {text or "(empty)"}',
                )

    # ------------------------------------------------------------------ boundaries
    def areas(self):
        return [
            {
                'unit_id': a.unit_id,
                'geojson': a.geojson,
                'source': a.source or '',
                'imported_at': a.imported_at or '',
                'imported_by': a.imported_by or '',
                'name': a.unit.name,
            }
            for a in UnitArea.objects.select_related('unit').order_by('unit__name')
        ]

    def save_areas(self, assignments, source):
        self._require('edit_areas')
        with transaction.atomic():
            for uid, geom in assignments.items():
                UnitArea.objects.update_or_create(
                    unit_id=uid,
                    defaults={
                        'geojson': json.dumps(geom),
                        'source': source,
                        'imported_at': now_str(),
                        'imported_by': self.actor,
                    },
                )
            self._audit(
                'import boundaries', 'unit_areas', None, source,
                f'{len(assignments)} police-station boundaries: '
                + ', '.join(sorted(self._uname(u) for u in assignments)),
            )

    def delete_areas(self):
        self._require('edit_areas')
        with transaction.atomic():
            n = UnitArea.objects.count()
            UnitArea.objects.all().delete()
            self._audit('delete boundaries', 'unit_areas', None, '', f'{n} boundaries removed')

    # ------------------------------------------------------------------ resources (vehicles, weapons, equipment)
    def item_types(self, category=None):
        qs = ItemType.objects.all()
        if category:
            qs = qs.filter(category=category)
        return [
            {'id': it.id, 'category': it.category, 'name': it.name, 'short': it.short, 'name_ur': it.name_ur, 'sort_order': it.sort_order}
            for it in qs.order_by('sort_order', 'id')
        ]

    def add_item_type(self, category, name, short='', name_ur=''):
        self._require('edit_resources')
        if category not in ITEM_CATEGORIES:
            raise ValueError('Unknown category.')
        name = (name or '').strip()
        if not name:
            raise ValueError('Item name is required.')
        if ItemType.objects.filter(name=name).exists():
            raise ValueError('This item already exists.')
        with transaction.atomic():
            mx = ItemType.objects.aggregate(m=Max('sort_order'))['m'] or 0
            it = ItemType.objects.create(
                category=category,
                name=name,
                short=(short or '').strip() or name[:10],
                name_ur=(name_ur or '').strip(),
                sort_order=mx + 1,
            )
            self._audit('add item type', 'item', it.id, name, category)
            return it.id

    def delete_item_type(self, iid):
        self._require('edit_resources')
        with transaction.atomic():
            n = UnitItem.objects.filter(item_id=iid).filter(Q(sanctioned__gt=0) | Q(held__gt=0)).count()
            if n:
                raise ValueError(f'{n} stations have numbers for this item; set them to 0 first.')
            it = ItemType.objects.filter(id=iid).first()
            name = it.name if it else ''
            if it:
                it.delete()
            self._audit('delete item type', 'item', iid, name)

    def get_unit_item(self, uid, iid):
        r = UnitItem.objects.filter(unit_id=uid, item_id=iid).first()
        if r:
            return dict(sanctioned=r.sanctioned, held=r.held, unserviceable=r.unserviceable, remarks=r.remarks or '')
        return dict(sanctioned=0, held=0, unserviceable=0, remarks='')

    def set_unit_item(self, uid, iid, sanctioned, held, unserviceable, remarks=''):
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
        with transaction.atomic():
            old = self.get_unit_item(uid, iid)
            new = dict(sanctioned=s, held=h, unserviceable=u, remarks=(remarks or '').strip())
            if old == new:
                return
            UnitItem.objects.update_or_create(
                unit_id=uid, item_id=iid,
                defaults={
                    'sanctioned': s, 'held': h, 'unserviceable': u,
                    'remarks': new['remarks'], 'updated': now_str(),
                },
            )
            it = ItemType.objects.filter(id=iid).first()
            diff = '; '.join(
                f'{k}: {old[k] or 0} → {new[k] or 0}'
                for k in ('sanctioned', 'held', 'unserviceable', 'remarks')
                if old[k] != new[k]
            )
            self._audit('change resources', 'unit_items', uid, self._uname(uid), f'{it.name if it else iid}: {diff}')

    def resources(self, unit_ids=None, category=None):
        qs = UnitItem.objects.all()
        if unit_ids is not None:
            uids = list(unit_ids) or [-1]
            qs = qs.filter(unit_id__in=uids)
        agg = {
            r['item_id']: (r['s'] or 0, r['h'] or 0, r['u'] or 0)
            for r in qs.values('item_id').annotate(s=Sum('sanctioned'), h=Sum('held'), u=Sum('unserviceable'))
        }
        out = []
        for it in self.item_types(category):
            s, h, u = agg.get(it['id'], (0, 0, 0))
            out.append(dict(
                item_id=it['id'],
                category=it['category'],
                item=it['name'],
                short=it['short'],
                name_ur=it['name_ur'],
                sanctioned=s,
                held=h,
                unserviceable=u,
                serviceable=h - u,
                shortage=max(0, s - h),
                surplus=max(0, h - s),
            ))
        return out

    # ------------------------------------------------------------------ duty roster
    def duty_types(self):
        return [
            {'id': d.id, 'name': d.name, 'name_ur': d.name_ur, 'sort_order': d.sort_order, 'on_sheet': d.on_sheet}
            for d in DutyType.objects.order_by('sort_order', 'id')
        ]

    def add_duty_type(self, name, name_ur='', on_sheet=0):
        self._require('edit_roster')
        name = (name or '').strip()
        if not name:
            raise ValueError('Name is required.')
        if DutyType.objects.filter(name=name).exists():
            raise ValueError('This duty type already exists.')
        with transaction.atomic():
            mx = DutyType.objects.aggregate(m=Max('sort_order'))['m'] or 0
            d = DutyType.objects.create(
                name=name, name_ur=(name_ur or '').strip(), sort_order=mx + 1, on_sheet=int(bool(on_sheet))
            )
            self._audit('add duty type', 'duty_type', d.id, name)
            return d.id

    def delete_duty_type(self, did):
        self._require('edit_roster')
        with transaction.atomic():
            if Duty.objects.filter(duty_type_id=did).exists():
                raise ValueError('Duties already use this type; it cannot be deleted.')
            d = DutyType.objects.filter(id=did).first()
            name = d.name if d else ''
            if d:
                d.delete()
            self._audit('delete duty type', 'duty_type', did, name)

    def duties(self, date, unit_ids):
        uids = list(unit_ids) or [-1]
        rows = list(
            Duty.objects.select_related('duty_type', 'unit')
            .filter(date=date, unit_id__in=uids)
            .order_by('duty_type__sort_order', 'time_from', 'id')
        )
        duty_ids = [r.id for r in rows]
        links = list(
            DutyStaff.objects.select_related('staff', 'staff__designation')
            .filter(duty_id__in=duty_ids)
            .order_by('staff__designation__sort_order', 'staff__name')
        )
        team_map = {}
        for x in links:
            s = x.staff
            g = s.designation
            team_map.setdefault(x.duty_id, []).append({
                'id': s.id,
                'name': s.name,
                'name_ur': s.name_ur or '',
                'belt_no': s.belt_no or '',
                'dshort': g.short if g else '',
                'dname_ur': (g.name_ur or '') if g else '',
                'sort_order': g.sort_order if g else 0,
            })
        out = []
        for r in rows:
            out.append({
                'id': r.id,
                'date': r.date,
                'unit_id': r.unit_id,
                'duty_type_id': r.duty_type_id,
                'point': r.point or '',
                'time_from': r.time_from or '',
                'time_to': r.time_to or '',
                'vehicle': r.vehicle or '',
                'remarks': r.remarks or '',
                'created': r.created or '',
                'created_by': r.created_by or '',
                'duty': r.duty_type.name,
                'duty_ur': r.duty_type.name_ur or '',
                'on_sheet': r.duty_type.on_sheet,
                'torder': r.duty_type.sort_order,
                'unit': r.unit.name,
                'unit_ur': r.unit.name_ur or '',
                'team': team_map.get(r.id, []),
            })
        return out

    def _check_duty(self, f):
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
        warns = []

        def mins(t):
            return int(t[:2]) * 60 + int(t[3:]) if t else None

        a0, a1 = mins(f.get('time_from') or ''), mins(f.get('time_to') or '')
        for sid in f.get('staff_ids', []):
            s = Staff.objects.filter(id=sid).first()
            if not s:
                continue
            if s.status != 'On duty':
                warns.append(f'{s.name} is marked "{s.status}".')
            others = Duty.objects.select_related('duty_type').filter(
                team_links__staff_id=sid, date=f['date']
            )
            if duty_id:
                others = others.exclude(id=duty_id)
            for o in others:
                b0, b1 = mins(o.time_from), mins(o.time_to)
                overlap = True
                if None not in (a0, a1, b0, b1):
                    ra = [(a0, a1)] if a0 < a1 else [(a0, 1440), (0, a1)]
                    rb = [(b0, b1)] if b0 < b1 else [(b0, 1440), (0, b1)]
                    overlap = any(x0 < y1 and y0 < x1 for x0, x1 in ra for y0, y1 in rb)
                if overlap:
                    warns.append(f'{s.name} is already on {o.duty_type.name} {o.time_from}–{o.time_to} that day.')
        return warns

    def save_duty(self, duty_id, **f):
        self._require('edit_roster')
        self._check_duty(f)
        with transaction.atomic():
            tname = DutyType.objects.get(id=f['duty_type_id']).name
            staff_ids = list(dict.fromkeys(int(x) for x in f['staff_ids']))
            names_map = dict(Staff.objects.filter(id__in=staff_ids).values_list('id', 'name'))
            names = ', '.join(names_map.get(s, '') for s in staff_ids)
            vals = dict(
                date=(f.get('date') or '').strip(),
                unit_id=int(f['unit_id']),
                duty_type_id=int(f['duty_type_id']),
                point=(f.get('point') or '').strip(),
                time_from=(f.get('time_from') or '').strip(),
                time_to=(f.get('time_to') or '').strip(),
                vehicle=(f.get('vehicle') or '').strip(),
                remarks=(f.get('remarks') or '').strip(),
            )
            if duty_id:
                d = Duty.objects.select_for_update().get(id=duty_id)
                for k, v in vals.items():
                    setattr(d, k, v)
                d.save()
                DutyStaff.objects.filter(duty_id=duty_id).delete()
                action = 'change duty'
            else:
                d = Duty.objects.create(**vals, created=now_str(), created_by=self.actor)
                duty_id = d.id
                action = 'add duty'
            DutyStaff.objects.bulk_create([DutyStaff(duty_id=duty_id, staff_id=s) for s in staff_ids])
            self._audit(
                action, 'duty', duty_id, self._uname(f['unit_id']),
                f'{f["date"]} {tname} {f.get("point", "")} {f.get("time_from", "")}–{f.get("time_to", "")}: {names}',
            )
            return duty_id

    def delete_duty(self, duty_id):
        self._require('edit_roster')
        with transaction.atomic():
            d = Duty.objects.select_related('duty_type').filter(id=duty_id).first()
            if d:
                uname = self._uname(d.unit_id)
                details = f'{d.date} {d.duty_type.name} {d.point}'
                d.delete()
                self._audit('delete duty', 'duty', duty_id, uname, details)

    def copy_duties(self, from_date, to_date, unit_id):
        self._require('edit_roster')
        with transaction.atomic():
            if Duty.objects.filter(date=to_date, unit_id=unit_id).exists():
                raise ValueError(f'{to_date} already has duties for this unit. Delete them first or add duties one by one.')
            n, dropped = 0, []
            for d in self.duties(from_date, [unit_id]):
                keep = []
                for t in d['team']:
                    s = Staff.objects.filter(id=t['id']).first()
                    if s and s.unit_id == unit_id and s.status == 'On duty':
                        keep.append(t['id'])
                    else:
                        dropped.append(t['name'])
                if not keep:
                    continue
                nd = Duty.objects.create(
                    date=to_date,
                    unit_id=unit_id,
                    duty_type_id=d['duty_type_id'],
                    point=d['point'],
                    time_from=d['time_from'],
                    time_to=d['time_to'],
                    vehicle=d['vehicle'],
                    remarks=d['remarks'],
                    created=now_str(),
                    created_by=self.actor,
                )
                DutyStaff.objects.bulk_create([DutyStaff(duty_id=nd.id, staff_id=s) for s in keep])
                n += 1
            self._audit(
                'copy duties', 'duty', None, self._uname(unit_id),
                f'{from_date} → {to_date}: {n} duties'
                + (f'; left out (not on duty / transferred): {", ".join(dropped)}' if dropped else ''),
            )
            return n, dropped

    # ------------------------------------------------------------------ monthly snapshots & dashboard
    def take_snapshot(self, month=None):
        month = month or dt.date.today().strftime('%Y-%m')
        des_list = self.designations()
        all_units = list(Unit.objects.values_list('id', flat=True))
        s_map = {(r['unit_id'], r['designation_id']): r['total'] or 0
                 for r in Sanctioned.objects.values('unit_id', 'designation_id').annotate(total=Sum('count'))}
        p_map = {(r['unit_id'], r['designation_id']): r['cnt']
                 for r in Staff.objects.exclude(status__in=NOT_COUNTED).values('unit_id', 'designation_id').annotate(cnt=Count('id'))}
        o_map = {(r['unit_id'], r['designation_id']): r['cnt']
                 for r in Staff.objects.filter(status='On duty').values('unit_id', 'designation_id').annotate(cnt=Count('id'))}
        ts = now_str()
        objs = []
        for uid in all_units:
            for d in des_list:
                did = d['id']
                s = s_map.get((uid, did), 0)
                p = p_map.get((uid, did), 0)
                od = o_map.get((uid, did), 0)
                if s or p:
                    objs.append(Snapshot(
                        month=month, unit_id=uid, designation_id=did,
                        sanctioned=s, posted=p, on_duty=od, taken_at=ts,
                    ))
        with transaction.atomic():
            Snapshot.objects.filter(month=month).delete()
            Snapshot.objects.bulk_create(objs)
            self._put_setting('last_snapshot', ts)
        return len(objs)

    def ensure_daily_auto_backup_and_snapshot(self):
        """Called at login / dashboard view: ensures today's snapshot & daily backup exist."""
        today = dt.date.today().isoformat()
        last_snap = self.get_setting('last_snapshot', '')
        if not last_snap.startswith(today):
            self.take_snapshot()
        self.auto_backup('daily')

    def snapshot_months(self):
        return list(Snapshot.objects.values_list('month', flat=True).distinct().order_by('month'))

    def trend(self, unit_ids=None, designation_id=None):
        qs = Snapshot.objects.all()
        if unit_ids is not None:
            uids = list(unit_ids) or [-1]
            qs = qs.filter(unit_id__in=uids)
        if designation_id:
            qs = qs.filter(designation_id=designation_id)
        rows = (
            qs.values('month')
            .annotate(s=Sum('sanctioned'), p=Sum('posted'), od=Sum('on_duty'))
            .order_by('month')
        )
        return [(r['month'], r['s'] or 0, r['p'] or 0, r['od'] or 0) for r in rows]

    # ------------------------------------------------------------------ cloud-safe backups & restore
    def export_backup_payload(self):
        """Serialize entire database cleanly into a versioned JSON-compatible dictionary."""
        return {
            'format': 'charsadda-staff-backup-v1',
            'created_at': dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'units': list(Unit.objects.order_by('id').values()),
            'designations': list(Designation.objects.order_by('id').values()),
            'sanctioned': list(Sanctioned.objects.order_by('id').values('id', 'unit_id', 'designation_id', 'count')),
            'staff': list(Staff.objects.order_by('id').values()),
            'history': list(StaffHistory.objects.order_by('id').values()),
            'users': list(AppUser.objects.order_by('id').values()),
            'audit': list(AuditEntry.objects.order_by('id').values()),
            'settings': list(Setting.objects.exclude(key='__audit_lock__').order_by('key').values()),
            'unit_areas': list(UnitArea.objects.order_by('unit_id').values()),
            'item_types': list(ItemType.objects.order_by('id').values()),
            'unit_items': list(UnitItem.objects.order_by('id').values()),
            'duty_types': list(DutyType.objects.order_by('id').values()),
            'duties': list(Duty.objects.order_by('id').values()),
            'duty_staff': list(DutyStaff.objects.order_by('id').values()),
            'snapshots': list(Snapshot.objects.order_by('id').values()),
        }

    def auto_backup(self, reason='daily'):
        today = dt.date.today().isoformat()
        name = f'staff_{today}.json.gz' if reason == 'daily' else f'staff_{today}_{dt.datetime.now():%H%M%S}_{reason}.json.gz'
        if reason == 'daily' and BackupRecord.objects.filter(filename=name).exists():
            return None, []
        keep = max(3, int(self.get_setting('backup_keep', '30') or 30))
        with transaction.atomic():
            self._audit('backup', 'database', None, name, f'automatic ({reason})')
            self._put_setting('last_backup', now_str())
            payload = self.export_backup_payload()
            raw = gzip.compress(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
            rec, _ = BackupRecord.objects.update_or_create(
                filename=name,
                defaults={
                    'reason': reason,
                    'created_at': now_str(),
                    'created_by': self.actor,
                    'size_bytes': len(raw),
                    'payload_gz': raw,
                },
            )
            # Prune oldest beyond keep
            old_ids = list(BackupRecord.objects.order_by('-id').values_list('id', flat=True)[keep:])
            if old_ids:
                BackupRecord.objects.filter(id__in=old_ids).delete()
        return name, []

    def manual_backup_bytes(self, filename=None):
        self._require('backup')
        fname = filename or f'staff_backup_{dt.date.today().isoformat()}.json.gz'
        with transaction.atomic():
            self._audit('backup', 'database', None, fname, 'manual backup')
            self._put_setting('last_backup', now_str())
            payload = self.export_backup_payload()
            raw = gzip.compress(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
        return fname, raw

    def list_backups(self):
        return list(
            BackupRecord.objects.order_by('-id').values('id', 'filename', 'reason', 'created_at', 'created_by', 'size_bytes')
        )

    def get_backup_bytes(self, backup_id):
        self._require('backup')
        r = BackupRecord.objects.get(id=backup_id)
        return r.filename, bytes(r.payload_gz)

    def restore_from_bytes(self, raw_bytes, source_name='uploaded_backup'):
        self._require('restore')
        if raw_bytes[:2] == b'\x1f\x8b':
            raw_bytes = gzip.decompress(raw_bytes)
        # Support either our JSON backup or an uploaded SQLite .db file!
        if raw_bytes[:16] == b'SQLite format 3\x00':
            return self._restore_from_sqlite_bytes(raw_bytes, source_name)
        data = json.loads(raw_bytes.decode('utf-8'))
        if data.get('format') != 'charsadda-staff-backup-v1' or not all(
            k in data for k in ('units', 'designations', 'sanctioned', 'staff')
        ):
            raise ValueError('That file is not a valid Staff Manager backup.')
        return self._apply_restore_payload(data, source_name)

    def _restore_from_sqlite_bytes(self, raw_bytes, source_name):
        import os
        import sqlite3
        import tempfile
        fd, tmp_path = tempfile.mkstemp(suffix='.db')
        try:
            with os.fdopen(fd, 'wb') as fh:
                fh.write(raw_bytes)
            con = sqlite3.connect(tmp_path)
            con.row_factory = sqlite3.Row
            try:
                tabs = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {'units', 'staff', 'designations', 'sanctioned'} <= tabs:
                    raise ValueError('That SQLite file is not a Staff Manager backup.')
                fetch = lambda t: [dict(r) for r in con.execute(f'SELECT * FROM {t}')] if t in tabs else []
                data = {
                    'format': 'charsadda-staff-backup-v1',
                    'units': fetch('units'),
                    'designations': fetch('designations'),
                    'sanctioned': fetch('sanctioned'),
                    'staff': fetch('staff'),
                    'history': fetch('history'),
                    'users': fetch('users'),
                    'audit': fetch('audit'),
                    'settings': fetch('settings'),
                    'unit_areas': fetch('unit_areas'),
                    'item_types': fetch('item_types'),
                    'unit_items': fetch('unit_items'),
                    'duty_types': fetch('duty_types'),
                    'duties': fetch('duties'),
                    'duty_staff': fetch('duty_staff'),
                    'snapshots': fetch('snapshots'),
                }
            finally:
                con.close()
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        return self._apply_restore_payload(data, source_name)

    def _apply_restore_payload(self, data, source_name):
        safety_name, _ = self.auto_backup('before-restore')
        current_users = list(AppUser.objects.values())
        me_username = self.user['username'] if self.user else None

        with transaction.atomic():
            # Delete in dependency order
            DutyStaff.objects.all().delete()
            Duty.objects.all().delete()
            DutyType.objects.all().delete()
            UnitItem.objects.all().delete()
            ItemType.objects.all().delete()
            UnitArea.objects.all().delete()
            Snapshot.objects.all().delete()
            StaffHistory.objects.all().delete()
            Staff.objects.all().delete()
            Sanctioned.objects.all().delete()
            Unit.objects.all().delete()
            Designation.objects.all().delete()
            AuditEntry.objects.all().delete()
            AppUser.objects.all().delete()
            Setting.objects.exclude(key='__audit_lock__').delete()

            # Insert units parents first, then children
            units = data.get('units', [])
            parents = [u for u in units if not u.get('parent_id')]
            children = [u for u in units if u.get('parent_id')]
            Unit.objects.bulk_create([Unit(**{k: v for k, v in u.items()}) for u in parents])
            Unit.objects.bulk_create([Unit(**{k: v for k, v in u.items()}) for u in children])

            Designation.objects.bulk_create([Designation(**d) for d in data.get('designations', [])])
            Sanctioned.objects.bulk_create([Sanctioned(**s) for s in data.get('sanctioned', [])])
            Staff.objects.bulk_create([Staff(**s) for s in data.get('staff', [])])
            StaffHistory.objects.bulk_create([StaffHistory(**h) for h in data.get('history', [])])

            backup_users = data.get('users', [])
            has_active_users = any(u.get('active') for u in backup_users)
            if has_active_users:
                AppUser.objects.bulk_create([AppUser(**u) for u in backup_users])
            else:
                AppUser.objects.bulk_create([AppUser(**u) for u in current_users])

            if me_username and not AppUser.objects.filter(username__iexact=me_username).exists():
                me_row = next((u for u in current_users if u['username'].lower() == me_username.lower()), None)
                if me_row:
                    u_copy = dict(me_row)
                    u_copy.pop('id', None)
                    AppUser.objects.create(**u_copy)

            AuditEntry.objects.bulk_create([AuditEntry(**a) for a in data.get('audit', [])])
            for s in data.get('settings', []):
                if s['key'] != '__audit_lock__':
                    Setting.objects.update_or_create(key=s['key'], defaults={'value': s['value']})

            UnitArea.objects.bulk_create([UnitArea(**a) for a in data.get('unit_areas', [])])
            ItemType.objects.bulk_create([ItemType(**it) for it in data.get('item_types', [])])
            UnitItem.objects.bulk_create([UnitItem(**ui) for ui in data.get('unit_items', [])])
            DutyType.objects.bulk_create([DutyType(**dt_) for dt_ in data.get('duty_types', [])])
            Duty.objects.bulk_create([Duty(**d) for d in data.get('duties', [])])
            DutyStaff.objects.bulk_create([DutyStaff(**ds) for ds in data.get('duty_staff', [])])
            Snapshot.objects.bulk_create([Snapshot(**sn) for sn in data.get('snapshots', [])])

            self._sync_pg_sequences()
            self._audit(
                'restore', 'database', None, source_name,
                f'data replaced from backup; previous data saved as {safety_name}',
            )
            if me_username:
                me_obj = AppUser.objects.filter(username__iexact=me_username).first()
                if me_obj:
                    self.user = _user_dict(me_obj)
        return safety_name

    @staticmethod
    def _sync_pg_sequences():
        if connection.vendor != 'postgresql':
            return
        models = [
            Unit, Designation, Sanctioned, Staff, StaffHistory, AppUser,
            AuditEntry, ItemType, UnitItem, DutyType, Duty, DutyStaff, Snapshot, BackupRecord,
        ]
        with connection.cursor() as cur:
            for m in models:
                tbl = m._meta.db_table
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence(%s, 'id'), COALESCE((SELECT MAX(id) FROM {tbl}), 1), true)",
                    [tbl],
                )

"""Safely migrate a legacy SQLite staff.db file to PostgreSQL (or configured Django DB) and verify all counts."""
import os
import sqlite3

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from core.models import (
    AppUser,
    AuditEntry,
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
from core.services.db_service import StaffService


class Command(BaseCommand):
    help = 'Migrate legacy desktop SQLite database (staff.db) into PostgreSQL without modifying the original SQLite file.'

    def add_arguments(self, parser):
        parser.add_argument('sqlite_path', type=str, help='Path to the legacy desktop staff.db file')
        parser.add_argument(
            '--replace',
            action='store_true',
            help='Replace existing data in the target database (required if target database already has units/staff)',
        )

    def handle(self, *args, **options):
        sqlite_path = options['sqlite_path']
        if not os.path.isfile(sqlite_path):
            raise CommandError(f'SQLite file not found: {sqlite_path}')

        # Open original SQLite strictly read-only via URI so it is never modified
        uri = f'file:{os.path.abspath(sqlite_path)}?mode=ro'
        con = sqlite3.connect(uri, uri=True)
        con.row_factory = sqlite3.Row
        try:
            tabs = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required = {'units', 'designations', 'sanctioned', 'staff'}
            if not required <= tabs:
                raise CommandError(f'Invalid Staff Manager SQLite database. Missing tables: {required - tabs}')

            def fetch(table):
                if table not in tabs:
                    return []
                return [dict(r) for r in con.execute(f'SELECT * FROM {table}')]

            src_data = {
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

        if not options['replace'] and (Unit.objects.exists() or Staff.objects.exists() or AppUser.objects.exists()):
            raise CommandError(
                'Target database already contains records. Pass --replace to overwrite target tables safely in an atomic transaction.'
            )

        with transaction.atomic():
            Setting.objects.get_or_create(key='__audit_lock__', defaults={'value': '1'})
            if options['replace']:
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

            # Insert parent units before child units
            units = src_data['units']
            parents = [u for u in units if not u.get('parent_id')]
            children = [u for u in units if u.get('parent_id')]
            for batch in (parents, children):
                Unit.objects.bulk_create([
                    Unit(
                        id=u['id'], name=u['name'], kind=u['kind'], parent_id=u.get('parent_id'),
                        subdivision=u.get('subdivision') or '', lat=u.get('lat'), lon=u.get('lon'),
                        phone=u.get('phone') or '', notes=u.get('notes') or '', source=u.get('source') or '',
                        name_ur=u.get('name_ur') or '',
                    )
                    for u in batch
                ])

            Designation.objects.bulk_create([
                Designation(
                    id=d['id'], name=d['name'], short=d['short'],
                    is_posting=d.get('is_posting') or 0, sort_order=d.get('sort_order') or 0,
                    name_ur=d.get('name_ur') or '',
                )
                for d in src_data['designations']
            ])

            Sanctioned.objects.bulk_create([
                Sanctioned(unit_id=s['unit_id'], designation_id=s['designation_id'], count=s['count'])
                for s in src_data['sanctioned']
            ])

            Staff.objects.bulk_create([
                Staff(
                    id=s['id'], name=s['name'], father_name=s.get('father_name') or '',
                    designation_id=s['designation_id'], belt_no=s.get('belt_no') or '',
                    personal_no=s.get('personal_no') or '', cnic=s.get('cnic') or '',
                    phone=s.get('phone') or '', unit_id=s.get('unit_id'),
                    posting_date=s.get('posting_date') or '', status=s.get('status') or 'On duty',
                    duty=s.get('duty') or '', remarks=s.get('remarks') or '',
                    created=s.get('created') or '', updated=s.get('updated') or '',
                    name_ur=s.get('name_ur') or '',
                )
                for s in src_data['staff']
            ])

            StaffHistory.objects.bulk_create([
                StaffHistory(id=h['id'], staff_id=h['staff_id'], at=h.get('at') or '', event=h.get('event') or '')
                for h in src_data['history']
            ])

            AppUser.objects.bulk_create([
                AppUser(
                    id=u['id'], username=u['username'], full_name=u.get('full_name') or '',
                    role=u['role'], pw_hash=u['pw_hash'], salt=u['salt'], iterations=u['iterations'],
                    active=u.get('active', 1), must_change=u.get('must_change', 0),
                    failed=u.get('failed', 0), locked_until=u.get('locked_until') or '',
                    created=u.get('created') or '', last_login=u.get('last_login') or '',
                    rk_hash=u.get('rk_hash') or '', rk_salt=u.get('rk_salt') or '',
                    rk_created=u.get('rk_created') or '',
                )
                for u in src_data['users']
            ])

            AuditEntry.objects.bulk_create([
                AuditEntry(
                    id=a['id'], at=a.get('at') or '', username=a.get('username') or '',
                    action=a.get('action') or '', entity=a.get('entity') or '',
                    entity_id=a.get('entity_id'), entity_name=a.get('entity_name') or '',
                    details=a.get('details') or '', prev_hash=a.get('prev_hash') or '',
                    hash=a.get('hash') or '',
                )
                for a in src_data['audit']
            ])

            for st in src_data['settings']:
                if st['key'] != '__audit_lock__':
                    Setting.objects.update_or_create(key=st['key'], defaults={'value': st.get('value') or ''})

            UnitArea.objects.bulk_create([
                UnitArea(
                    unit_id=a['unit_id'], geojson=a['geojson'], source=a.get('source') or '',
                    imported_at=a.get('imported_at') or '', imported_by=a.get('imported_by') or '',
                )
                for a in src_data['unit_areas']
            ])

            ItemType.objects.bulk_create([
                ItemType(
                    id=it['id'], category=it['category'], name=it['name'],
                    short=it.get('short') or '', name_ur=it.get('name_ur') or '',
                    sort_order=it.get('sort_order') or 0,
                )
                for it in src_data['item_types']
            ])

            UnitItem.objects.bulk_create([
                UnitItem(
                    unit_id=ui['unit_id'], item_id=ui['item_id'],
                    sanctioned=ui.get('sanctioned', 0), held=ui.get('held', 0),
                    unserviceable=ui.get('unserviceable', 0), remarks=ui.get('remarks') or '',
                    updated=ui.get('updated') or '',
                )
                for ui in src_data['unit_items']
            ])

            DutyType.objects.bulk_create([
                DutyType(
                    id=dt_['id'], name=dt_['name'], name_ur=dt_.get('name_ur') or '',
                    sort_order=dt_.get('sort_order') or 0, on_sheet=dt_.get('on_sheet') or 0,
                )
                for dt_ in src_data['duty_types']
            ])

            Duty.objects.bulk_create([
                Duty(
                    id=d['id'], date=d['date'], unit_id=d['unit_id'], duty_type_id=d['duty_type_id'],
                    point=d.get('point') or '', time_from=d.get('time_from') or '',
                    time_to=d.get('time_to') or '', vehicle=d.get('vehicle') or '',
                    remarks=d.get('remarks') or '', created=d.get('created') or '',
                    created_by=d.get('created_by') or '',
                )
                for d in src_data['duties']
            ])

            DutyStaff.objects.bulk_create([
                DutyStaff(duty_id=ds['duty_id'], staff_id=ds['staff_id'])
                for ds in src_data['duty_staff']
            ])

            Snapshot.objects.bulk_create([
                Snapshot(
                    month=sn['month'], unit_id=sn['unit_id'], designation_id=sn['designation_id'],
                    sanctioned=sn.get('sanctioned'), posted=sn.get('posted'),
                    on_duty=sn.get('on_duty'), taken_at=sn.get('taken_at') or '',
                )
                for sn in src_data['snapshots']
            ])

            StaffService._sync_pg_sequences()

        # Verify record counts & audit integrity
        checks = [
            ('units', len(src_data['units']), Unit.objects.count()),
            ('designations', len(src_data['designations']), Designation.objects.count()),
            ('sanctioned', len(src_data['sanctioned']), Sanctioned.objects.count()),
            ('staff', len(src_data['staff']), Staff.objects.count()),
            ('history', len(src_data['history']), StaffHistory.objects.count()),
            ('users', len(src_data['users']), AppUser.objects.count()),
            ('audit', len(src_data['audit']), AuditEntry.objects.count()),
            ('unit_areas', len(src_data['unit_areas']), UnitArea.objects.count()),
            ('item_types', len(src_data['item_types']), ItemType.objects.count()),
            ('unit_items', len(src_data['unit_items']), UnitItem.objects.count()),
            ('duty_types', len(src_data['duty_types']), DutyType.objects.count()),
            ('duties', len(src_data['duties']), Duty.objects.count()),
            ('duty_staff', len(src_data['duty_staff']), DutyStaff.objects.count()),
            ('snapshots', len(src_data['snapshots']), Snapshot.objects.count()),
        ]
        mismatches = [c for c in checks if c[1] != c[2]]
        if mismatches:
            raise CommandError(f'Migration verification failed! Count mismatches: {mismatches}')

        svc = StaffService()
        ok, n, bad = svc.verify_audit()
        if not ok:
            raise CommandError(f'Audit hash chain verification failed at entry ID {bad} after {n} rows!')

        self.stdout.write(self.style.SUCCESS(
            f'Migration completed cleanly to {connection.vendor}. '
            f'All {len(checks)} tables verified ({Staff.objects.count()} staff, {Unit.objects.count()} units, {n} audit rows intact).'
        ))

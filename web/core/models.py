from django.db import models
from django.db.models import Q


class Unit(models.Model):
    name = models.CharField(max_length=200, unique=True)
    kind = models.CharField(max_length=50)
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='child_units',
        db_column='parent_id',
    )
    subdivision = models.CharField(max_length=120, blank=True, default='')
    lat = models.FloatField(null=True, blank=True)
    lon = models.FloatField(null=True, blank=True)
    phone = models.CharField(max_length=80, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    source = models.CharField(max_length=255, blank=True, default='')
    name_ur = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        db_table = 'units'

    def __str__(self):
        return self.name


class Designation(models.Model):
    name = models.CharField(max_length=200, unique=True)
    short = models.CharField(max_length=50)
    is_posting = models.IntegerField(default=0)
    sort_order = models.IntegerField(default=0)
    name_ur = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        db_table = 'designations'
        ordering = ['sort_order', 'id']

    def __str__(self):
        return f'{self.name} [{self.short}]'


class Sanctioned(models.Model):
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, db_column='unit_id', related_name='sanctioned_rows')
    designation = models.ForeignKey(Designation, on_delete=models.CASCADE, db_column='designation_id')
    count = models.IntegerField(default=0)

    class Meta:
        db_table = 'sanctioned'
        constraints = [
            models.UniqueConstraint(fields=['unit', 'designation'], name='uq_sanctioned_unit_des'),
            models.CheckConstraint(condition=Q(count__gte=0), name='chk_sanctioned_count_gte_0'),
        ]


class Staff(models.Model):
    name = models.CharField(max_length=200)
    father_name = models.CharField(max_length=200, blank=True, default='')
    designation = models.ForeignKey(Designation, on_delete=models.PROTECT, db_column='designation_id')
    belt_no = models.CharField(max_length=80, blank=True, default='')
    personal_no = models.CharField(max_length=80, blank=True, default='')
    cnic = models.CharField(max_length=30, blank=True, default='')
    phone = models.CharField(max_length=50, blank=True, default='')
    unit = models.ForeignKey(Unit, null=True, blank=True, on_delete=models.SET_NULL, db_column='unit_id', related_name='staff_members')
    posting_date = models.CharField(max_length=20, blank=True, default='')
    status = models.CharField(max_length=50, default='On duty')
    duty = models.CharField(max_length=200, blank=True, default='')
    remarks = models.TextField(blank=True, default='')
    created = models.CharField(max_length=30, blank=True, default='')
    updated = models.CharField(max_length=30, blank=True, default='')
    name_ur = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        db_table = 'staff'
        indexes = [
            models.Index(fields=['unit'], name='ix_staff_unit'),
        ]

    def __str__(self):
        return self.name


class StaffHistory(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, db_column='staff_id', related_name='history_entries')
    at = models.CharField(max_length=30, blank=True, default='')
    event = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'history'


class AppUser(models.Model):
    username = models.CharField(max_length=60, unique=True)
    full_name = models.CharField(max_length=200, blank=True, default='')
    role = models.CharField(max_length=30)
    pw_hash = models.CharField(max_length=255)
    salt = models.CharField(max_length=64)
    iterations = models.IntegerField()
    active = models.IntegerField(default=1)
    must_change = models.IntegerField(default=0)
    failed = models.IntegerField(default=0)
    locked_until = models.CharField(max_length=30, blank=True, default='')
    created = models.CharField(max_length=30, blank=True, default='')
    last_login = models.CharField(max_length=30, blank=True, default='')
    rk_hash = models.CharField(max_length=255, blank=True, default='')
    rk_salt = models.CharField(max_length=64, blank=True, default='')
    rk_created = models.CharField(max_length=30, blank=True, default='')

    class Meta:
        db_table = 'users'

    def __str__(self):
        return self.username


class AuditEntry(models.Model):
    at = models.CharField(max_length=30, blank=True, default='')
    username = models.CharField(max_length=60, blank=True, default='')
    action = models.CharField(max_length=80, blank=True, default='')
    entity = models.CharField(max_length=80, blank=True, default='')
    entity_id = models.IntegerField(null=True, blank=True)
    entity_name = models.CharField(max_length=255, blank=True, default='')
    details = models.TextField(blank=True, default='')
    prev_hash = models.CharField(max_length=128, blank=True, default='')
    hash = models.CharField(max_length=128, blank=True, default='')

    class Meta:
        db_table = 'audit'


class Setting(models.Model):
    key = models.CharField(max_length=120, primary_key=True)
    value = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'settings'


class UnitArea(models.Model):
    unit = models.OneToOneField(Unit, primary_key=True, on_delete=models.CASCADE, db_column='unit_id', related_name='area')
    geojson = models.TextField()
    source = models.CharField(max_length=255, blank=True, default='')
    imported_at = models.CharField(max_length=30, blank=True, default='')
    imported_by = models.CharField(max_length=60, blank=True, default='')

    class Meta:
        db_table = 'unit_areas'


class ItemType(models.Model):
    category = models.CharField(max_length=80)
    name = models.CharField(max_length=200, unique=True)
    short = models.CharField(max_length=50, blank=True, default='')
    name_ur = models.CharField(max_length=255, blank=True, default='')
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = 'item_types'
        ordering = ['sort_order', 'id']


class UnitItem(models.Model):
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, db_column='unit_id')
    item = models.ForeignKey(ItemType, on_delete=models.CASCADE, db_column='item_id')
    sanctioned = models.IntegerField(default=0)
    held = models.IntegerField(default=0)
    unserviceable = models.IntegerField(default=0)
    remarks = models.TextField(blank=True, default='')
    updated = models.CharField(max_length=30, blank=True, default='')

    class Meta:
        db_table = 'unit_items'
        constraints = [
            models.UniqueConstraint(fields=['unit', 'item'], name='uq_unit_items_unit_item'),
            models.CheckConstraint(condition=Q(sanctioned__gte=0), name='chk_ui_sanctioned_gte_0'),
            models.CheckConstraint(condition=Q(held__gte=0), name='chk_ui_held_gte_0'),
            models.CheckConstraint(condition=Q(unserviceable__gte=0), name='chk_ui_unserv_gte_0'),
        ]


class DutyType(models.Model):
    name = models.CharField(max_length=120, unique=True)
    name_ur = models.CharField(max_length=200, blank=True, default='')
    sort_order = models.IntegerField(default=0)
    on_sheet = models.IntegerField(default=0)

    class Meta:
        db_table = 'duty_types'
        ordering = ['sort_order', 'id']


class Duty(models.Model):
    date = models.CharField(max_length=20)
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, db_column='unit_id')
    duty_type = models.ForeignKey(DutyType, on_delete=models.PROTECT, db_column='duty_type_id')
    point = models.CharField(max_length=255, blank=True, default='')
    time_from = models.CharField(max_length=10, blank=True, default='')
    time_to = models.CharField(max_length=10, blank=True, default='')
    vehicle = models.CharField(max_length=120, blank=True, default='')
    remarks = models.TextField(blank=True, default='')
    created = models.CharField(max_length=30, blank=True, default='')
    created_by = models.CharField(max_length=60, blank=True, default='')

    class Meta:
        db_table = 'duties'
        indexes = [
            models.Index(fields=['date', 'unit'], name='ix_duties_date'),
        ]


class DutyStaff(models.Model):
    duty = models.ForeignKey(Duty, on_delete=models.CASCADE, db_column='duty_id', related_name='team_links')
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, db_column='staff_id')

    class Meta:
        db_table = 'duty_staff'
        constraints = [
            models.UniqueConstraint(fields=['duty', 'staff'], name='uq_duty_staff'),
        ]


class Snapshot(models.Model):
    month = models.CharField(max_length=10)
    unit_id = models.IntegerField()
    designation_id = models.IntegerField()
    sanctioned = models.IntegerField(null=True, blank=True)
    posted = models.IntegerField(null=True, blank=True)
    on_duty = models.IntegerField(null=True, blank=True)
    taken_at = models.CharField(max_length=30, blank=True, default='')

    class Meta:
        db_table = 'snapshots'
        constraints = [
            models.UniqueConstraint(fields=['month', 'unit_id', 'designation_id'], name='uq_snapshots_m_u_d'),
        ]


class BackupRecord(models.Model):
    """Cloud-safe compressed JSON backup snapshots stored in PostgreSQL (and downloadable as files)."""
    filename = models.CharField(max_length=180, unique=True)
    reason = models.CharField(max_length=80, default='manual')
    created_at = models.CharField(max_length=30)
    created_by = models.CharField(max_length=60, default='system')
    size_bytes = models.IntegerField(default=0)
    payload_gz = models.BinaryField()

    class Meta:
        db_table = 'backup_records'
        ordering = ['-id']

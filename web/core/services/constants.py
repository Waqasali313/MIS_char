import re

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
NOT_COUNTED = ('Transferred out', 'Retired')
UNIT_KINDS = ['Headquarters', 'Police station', 'Police post', 'Check post', 'Office']
HEADQUARTERS = (
    'DPO Office Charsadda',
    'ڈی پی او آفس چارسدہ',
    34.16129879447559,
    71.79452776515988,
    'Coordinates supplied by the user (12 Dec 2026)',
)
CNIC_RE = re.compile(r'^\d{5}-\d{7}-\d$')

ROLES = {'admin': 'Administrator', 'data_entry': 'Data entry', 'viewer': 'Viewer (read-only)'}
_ALL = {'admin', 'data_entry', 'viewer'}
PERMS = {
    'edit_staff': {'admin', 'data_entry'},
    'delete_staff': {'admin'},
    'edit_sanctioned': {'admin'},
    'edit_units': {'admin'},
    'edit_designations': {'admin'},
    'import_staff': {'admin', 'data_entry'},
    'export_data': {'admin', 'data_entry'},
    'reports': _ALL,
    'backup': {'admin', 'data_entry'},
    'restore': {'admin'},
    'manage_users': {'admin'},
    'view_audit': {'admin'},
    'settings': {'admin'},
    'edit_resources': {'admin', 'data_entry'},
    'edit_roster': {'admin', 'data_entry'},
    'edit_areas': {'admin'},
}
PERM_TEXT = {
    'edit_staff': 'add or change staff records',
    'delete_staff': 'delete staff records',
    'edit_sanctioned': 'change sanctioned strength',
    'edit_units': 'add, change or delete stations / posts',
    'edit_designations': 'change designations',
    'import_staff': 'import staff',
    'export_data': 'export personal data',
    'reports': 'print reports',
    'backup': 'make backups',
    'restore': 'restore a backup',
    'manage_users': 'manage user accounts',
    'view_audit': 'view the change log',
    'settings': 'change settings',
    'edit_resources': 'change vehicles / weapons / equipment',
    'edit_roster': 'change the duty roster',
    'edit_areas': 'import police-station boundaries',
}

PBKDF2_ITERATIONS = 240_000
MAX_FAILED = 5
LOCK_MINUTES = 5

STAFF_LABELS = {
    'name': 'Name',
    'father_name': 'Father name',
    'designation_id': 'Designation',
    'belt_no': 'Belt No.',
    'personal_no': 'Personal No.',
    'cnic': 'CNIC',
    'phone': 'Phone',
    'unit_id': 'Posted at',
    'posting_date': 'Posted since',
    'status': 'Status',
    'duty': 'Duty',
    'remarks': 'Remarks',
    'name_ur': 'Name (Urdu)',
}

STAFF_COLS = [
    'name', 'father_name', 'designation', 'belt_no', 'personal_no',
    'cnic', 'phone', 'unit', 'posting_date', 'status', 'duty', 'remarks',
]

ITEM_CATEGORIES = ['Vehicles', 'Weapons', 'Protective gear', 'Communication', 'Other equipment']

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

DEFAULT_DUTY_TYPES = [
    ('Nakabandi', 'ناکہ بندی', 1),
    ('Patrol / gasht', 'گشت', 1),
    ('Guard duty', 'گارد ڈیوٹی', 0),
    ('Court duty', 'عدالتی ڈیوٹی', 0),
    ('Escort', 'ایسکارٹ', 0),
    ('Picket', 'پکٹ', 0),
    ('Investigation', 'تفتیش', 0),
    ('Moharrir / office duty', 'محرر / دفتری ڈیوٹی', 0),
    ('Reserve', 'ریزرو', 0),
    ('VIP / security duty', 'وی آئی پی / سیکیورٹی ڈیوٹی', 0),
    ('Other duty', 'دیگر ڈیوٹی', 0),
]

DESIGNATION_UR = {
    'SHO (Station House Officer)': 'ایس ایچ او',
    'Inspector': 'انسپکٹر',
    'Sub-Inspector': 'سب انسپکٹر',
    'Assistant Sub-Inspector': 'اسسٹنٹ سب انسپکٹر',
    'Head Constable': 'ہیڈ کانسٹیبل',
    'Constable': 'کانسٹیبل',
    'Lady Constable': 'لیڈی کانسٹیبل',
    'Driver Constable': 'ڈرائیور کانسٹیبل',
    'Computer Operator': 'کمپیوٹر آپریٹر',
    'Moharrir / Clerk': 'محرر / کلرک',
    'Class-IV (Naib Qasid / Sweeper / Cook)': 'کلاس فور (نائب قاصد / خاکروب / باورچی)',
}

TIME_RE = r'^([01]\d|2[0-3]):[0-5]\d$'

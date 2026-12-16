"""Urdu support: translations of screen & report labels, text shaping for PDFs, and Noto Naskh Arabic fonts."""
import os
from pathlib import Path

UR = {
    # menus & navigation
    'File': 'فائل',
    'Settings': 'ترتیبات',
    'Account': 'اکاؤنٹ',
    'Help': 'مدد',
    'Print reports (PDF)…': 'رپورٹس پرنٹ کریں (پی ڈی ایف)…',
    'Reports': 'رپورٹس',
    'Export everything to Excel…': 'سب کچھ ایکسل میں ایکسپورٹ کریں…',
    'Export staff list (CSV)…': 'نفری کی فہرست ایکسپورٹ (CSV)…',
    'Import staff from CSV…': 'CSV سے نفری درآمد کریں…',
    'Download CSV import template…': 'CSV نمونہ ڈاؤن لوڈ کریں…',
    'Back up now': 'ابھی بیک اپ لیں',
    'Back up to a file…': 'فائل میں بیک اپ…',
    'Automatic backup settings…': 'خودکار بیک اپ کی ترتیبات…',
    'Restore from backup…': 'بیک اپ سے بحال کریں…',
    'Exit': 'بند کریں',
    'Designations / ranks…': 'عہدے…',
    'Add police station / post / office…': 'تھانہ / چوکی / دفتر شامل کریں…',
    'Download sanctioned-strength Excel template…': 'منظور شدہ نفری کا ایکسل نمونہ…',
    'Import sanctioned strength from Excel…': 'ایکسل سے منظور شدہ نفری درآمد کریں…',
    'Vehicles / weapons / equipment items…': 'گاڑیاں / اسلحہ / سامان کی اقسام…',
    'Duty types…': 'ڈیوٹی کی اقسام…',
    'Road speeds and route choice…': 'سڑکوں کی رفتار اور راستے کا انتخاب…',
    'Import police station boundaries…': 'تھانوں کی حدود درآمد کریں…',
    'Remove all station boundaries…': 'تمام حدود ختم کریں…',
    'Change my password…': 'پاس ورڈ تبدیل کریں…',
    'Lock now': 'ابھی لاک کریں',
    'Switch user / log out…': 'صارف تبدیل / لاگ آؤٹ…',
    'User accounts…': 'صارف اکاؤنٹس…',
    'User Accounts': 'صارف اکاؤنٹس',
    'Change log (who did what)…': 'تبدیلیوں کا ریکارڈ…',
    'Change Log': 'تبدیلیوں کا ریکارڈ',
    'Language…': 'زبان / Language…',
    'About': 'تعارف',
    # header / tree / tabs
    'DISTRICT POLICE CHARSADDA – STAFF MANAGER': 'ضلعی پولیس چارسدہ – نفری مینیجر',
    'Find staff – name, belt no., CNIC or phone:': 'تلاش – نام، بیلٹ نمبر، شناختی کارڈ یا فون:',
    'Find': 'تلاش',
    'Find Staff': 'نفری تلاش کریں',
    'Police stations & posts': 'تھانہ جات و چوکیاں',
    'type to filter stations / posts': 'تھانہ / چوکی تلاش کرنے کے لیے لکھیں',
    'Include PP/CP under a police station': 'تھانے کے ساتھ اس کی چوکیاں شامل کریں',
    'District map': 'ضلعی نقشہ',
    'District GIS Map': 'ضلعی جی آئی ایس نقشہ',
    'Sanctioned strength': 'منظور شدہ نفری',
    'Sanctioned Strength': 'منظور شدہ نفری',
    'Staff posted': 'تعینات نفری',
    'Staff Management': 'نفری انتظام',
    'District overview': 'ضلعی جائزہ',
    'District Overview': 'ضلعی جائزہ',
    'Station details': 'تھانے کی تفصیل',
    'Resources': 'گاڑیاں و اسلحہ',
    'Duty roster': 'ڈیوٹی روسٹر',
    'Duty Roster': 'ڈیوٹی روسٹر',
    'Dashboard': 'ڈیش بورڈ',
    'Map': 'نقشہ',
    'Sanctioned': 'منظور شدہ',
    'Staff': 'نفری',
    'Overview': 'جائزہ',
    'Details': 'تفصیل',
    'Roster': 'روسٹر',
    # buttons / columns
    'Edit sanctioned strength…': 'منظور شدہ نفری درج کریں…',
    'Print return (PDF)…': 'گوشوارہ پرنٹ کریں…',
    '+ Add staff': '+ نفری شامل کریں',
    'Open / edit': 'کھولیں / تبدیل کریں',
    'Transfer…': 'تبادلہ…',
    'History': 'تاریخچہ',
    'Delete': 'حذف کریں',
    'Export this list (CSV)': 'یہ فہرست ایکسپورٹ کریں',
    'Designation': 'عہدہ',
    'Sanctioned': 'منظور شدہ',
    'Posted': 'تعینات',
    'On duty': 'ڈیوٹی پر',
    'Vacant': 'خالی',
    'Excess': 'زائد',
    'Name': 'نام',
    'Father name': 'ولدیت',
    'Belt No.': 'بیلٹ نمبر',
    'Personal No.': 'پرسنل نمبر',
    'CNIC': 'شناختی کارڈ',
    'Phone': 'فون',
    'Status': 'حیثیت',
    'Duty': 'ڈیوٹی',
    'Posted at': 'تعیناتی',
    'Since': 'تاریخ تعیناتی',
    'Police station': 'تھانہ',
    'Sub-division': 'سب ڈویژن',
    'Item': 'آئٹم',
    'Category': 'قسم',
    'Held': 'موجود',
    'Serviceable': 'قابل استعمال',
    'Unserviceable': 'ناقابل استعمال',
    'Shortage': 'کمی',
    'Surplus': 'زائد',
    'Remarks': 'کیفیت',
    'Point / location': 'مقام / پوائنٹ',
    'Time': 'وقت',
    'Officers': 'اہلکار',
    'Vehicle': 'گاڑی',
    'Date': 'تاریخ',
    'Drive from': 'روانگی',
    'to': 'تا',
    'Go': 'چلیں',
    'Clear': 'صاف کریں',
    'Fit district': 'پورا ضلع',
    '📍 Nearest station': '📍 قریب ترین تھانہ',
    'Today': 'آج',
    '+ Add duty': '+ ڈیوٹی شامل کریں',
    'Copy from previous day': 'گزشتہ روز سے نقل کریں',
    'Edit numbers…': 'تعداد درج کریں…',
    'Refresh': 'تازہ کریں',
    'Save': 'محفوظ کریں',
    'Cancel': 'منسوخ کریں',
    'Close': 'بند کریں',
    'Actions': 'اقدامات',
    'Language': 'زبان',
    'Satellite': 'سیٹلائٹ',
    'Satellite + layers': 'سیٹلائٹ اور نقشہ',
    'Key': 'کلید',
    'Log out': 'لاگ آؤٹ',
    'Find staff (name, belt, CNIC, phone)': 'نام، بیلٹ، شناختی کارڈ یا فون سے تلاش…',
    'DISTRICT AT A GLANCE': 'ضلع کا ایک نظر میں جائزہ',
    'SELECTED UNIT / QUERY': 'منتخب یونٹ / تلاش',
    'Police posts / check posts': 'چوکیاں / چیک پوسٹیں',
    'Post names': 'چوکیوں کے نام',
    'Colour by staffing': 'نفری کے مطابق رنگ',
    'Roads': 'سڑکیں',
    'Station boundaries': 'تھانوں کی حدود',
    'Import boundaries…': 'حدود درآمد کریں…',
    'Compare shortest/fastest': 'مختصر / تیز ترین موازنہ',
    # reports
    'OFFICE OF THE DISTRICT POLICE OFFICER': 'دفتر ڈسٹرکٹ پولیس آفیسر',
    'CHARSADDA': 'چارسدہ',
    'As on': 'بتاریخ',
    'Page': 'صفحہ',
    'of': 'از',
    'TOTAL': 'میزان',
    'DISTRICT TOTAL': 'ضلعی میزان',
    'S#': 'نمبر شمار',
    'SANCTIONED STRENGTH RETURN': 'گوشوارہ منظور شدہ نفری',
    'Strength by rank': 'عہدہ وار نفری',
    'Breakdown by police station and posts': 'تھانہ و چوکی وار تفصیل',
    'Unit': 'یونٹ',
    'Type': 'قسم',
    'DISTRICT VACANCY STATEMENT – SANCTIONED vs POSTED STRENGTH': 'ضلعی گوشوارہ خالی آسامیاں – منظور شدہ بمقابلہ تعینات نفری',
    'District summary by rank': 'ضلع کا عہدہ وار خلاصہ',
    'NOMINAL ROLL OF STAFF': 'نفری کی فہرست',
    'Prepared by (Moharrir)': 'تیار کنندہ (محرر)',
    'Station House Officer': 'ایس ایچ او',
    'Verified by SDPO': 'تصدیق ایس ڈی پی او',
    'Prepared by': 'تیار کنندہ',
    'Verified by': 'تصدیق کنندہ',
    'Checked by': 'پڑتال کنندہ',
    'Prepared by (Establishment Branch)': 'تیار کنندہ (اسٹیبلشمنٹ برانچ)',
    'District Police Officer, Charsadda': 'ڈسٹرکٹ پولیس آفیسر، چارسدہ',
    'RESOURCES STATEMENT – VEHICLES, WEAPONS AND EQUIPMENT': 'گوشوارہ گاڑیاں، اسلحہ و سامان',
    'DAILY DUTY ROSTER': 'روزانہ ڈیوٹی روسٹر',
    'NAKABANDI / PATROL DUTY SHEET': 'ناکہ بندی / گشت ڈیوٹی شیٹ',
    'Vehicles checked': 'چیک شدہ گاڑیاں',
    'Persons checked': 'چیک شدہ افراد',
    'Recoveries / arrests': 'برآمدگی / گرفتاری',
    'Signature of in-charge': 'دستخط انچارج',
    'No duties entered for this date.': 'اس تاریخ کی کوئی ڈیوٹی درج نہیں۔',
    'No staff entered.': 'کوئی نفری درج نہیں۔',
    'staff': 'اہلکار',
    'DISTANCE AND TRAVEL TIME BETWEEN POLICE STATIONS': 'تھانوں کے درمیان فاصلہ اور سفر کا وقت',
    'Police station / post / office': 'تھانہ / چوکی / دفتر',
}


def has_urdu(s):
    return any('\u0600' <= c <= '\u06ff' or '\ufb50' <= c <= '\ufeff' for c in str(s))


class Shaped(str):
    """Marks text that is already shaped for ReportLab so it is never shaped twice."""


def shape(s):
    if isinstance(s, Shaped):
        return s
    s = str(s)
    if not has_urdu(s):
        return s
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError:
        return s
    return Shaped(get_display(arabic_reshaper.reshape(s)))


def T_lang(s, lang='en'):
    """Web UI label in logical Unicode order (browsers handle RTL/Arabic shaping natively)."""
    return UR.get(s, s) if lang == 'ur' else s


def R(s, lang):
    """Report text in the given language, in logical order."""
    return UR.get(s, s) if lang == 'ur' else s


def resource(*parts):
    core_dir = Path(__file__).resolve().parent.parent
    return os.path.join(str(core_dir), *parts)


_fonts_done = False


def register_pdf_fonts():
    global _fonts_done
    if _fonts_done:
        return True
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.fonts import addMapping
    try:
        pdfmetrics.registerFont(TTFont('Urdu', resource('fonts', 'NotoNaskhArabic-Regular.ttf')))
        pdfmetrics.registerFont(TTFont('Urdu-Bold', resource('fonts', 'NotoNaskhArabic-Bold.ttf')))
        addMapping('Urdu', 0, 0, 'Urdu')
        addMapping('Urdu', 1, 0, 'Urdu-Bold')
        addMapping('Urdu', 0, 1, 'Urdu')
        addMapping('Urdu', 1, 1, 'Urdu-Bold')
        _fonts_done = True
    except Exception:
        return False
    return True

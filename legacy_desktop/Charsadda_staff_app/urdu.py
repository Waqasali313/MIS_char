"""Urdu support: translations of the main screen labels, text shaping for display and printing, and the Urdu font.

Urdu letters change shape by position and run right-to-left. For PDFs (reportlab) and for Tk on Linux the text is
shaped here (arabic_reshaper + python-bidi). On Windows, Tk hands the text to Windows, which shapes it itself; if a
PC shows Urdu letters disconnected or reversed, change "Urdu shaping" under Account -> Language.

Font: Noto Naskh Arabic (SIL Open Font License, fonts/OFL.txt).
Names of places and people are never translated automatically - Urdu names are entered by the user.
"""
import os
import sys

_lang = 'en'
_shaping = 'auto'          # 'auto' | 'app' (always shape here) | 'system' (never shape here)

UR = {
    # menus
    'File': 'فائل', 'Settings': 'ترتیبات', 'Account': 'اکاؤنٹ', 'Help': 'مدد',
    'Print reports (PDF)…': 'رپورٹس پرنٹ کریں (پی ڈی ایف)…', 'Export everything to Excel…': 'سب کچھ ایکسل میں ایکسپورٹ کریں…',
    'Export staff list (CSV)…': 'نفری کی فہرست ایکسپورٹ (CSV)…', 'Import staff from CSV…': 'CSV سے نفری درآمد کریں…',
    'Download CSV import template…': 'CSV نمونہ ڈاؤن لوڈ کریں…', 'Back up now': 'ابھی بیک اپ لیں',
    'Back up to a file…': 'فائل میں بیک اپ…', 'Automatic backup settings…': 'خودکار بیک اپ کی ترتیبات…',
    'Restore from backup…': 'بیک اپ سے بحال کریں…', 'Open data folder': 'ڈیٹا فولڈر کھولیں', 'Exit': 'بند کریں',
    'Designations / ranks…': 'عہدے…', 'Add police station / post / office…': 'تھانہ / چوکی / دفتر شامل کریں…',
    'Download sanctioned-strength Excel template…': 'منظور شدہ نفری کا ایکسل نمونہ…',
    'Import sanctioned strength from Excel…': 'ایکسل سے منظور شدہ نفری درآمد کریں…',
    'Vehicles / weapons / equipment items…': 'گاڑیاں / اسلحہ / سامان کی اقسام…', 'Duty types…': 'ڈیوٹی کی اقسام…',
    'Road speeds and route choice…': 'سڑکوں کی رفتار اور راستے کا انتخاب…',
    'Import police station boundaries…': 'تھانوں کی حدود درآمد کریں…', 'Remove all station boundaries…': 'تمام حدود ختم کریں…',
    'Change my password…': 'پاس ورڈ تبدیل کریں…', 'Lock now': 'ابھی لاک کریں', 'Switch user / log out…': 'صارف تبدیل / لاگ آؤٹ…',
    'User accounts…': 'صارف اکاؤنٹس…', 'Change log (who did what)…': 'تبدیلیوں کا ریکارڈ…', 'Language…': 'زبان / Language…',
    'About': 'تعارف',
    # header / tree / tabs
    'DISTRICT POLICE CHARSADDA – STAFF MANAGER': 'ضلعی پولیس چارسدہ – نفری مینیجر',
    'Find staff – name, belt no., CNIC or phone:': 'تلاش – نام، بیلٹ نمبر، شناختی کارڈ یا فون:', 'Find': 'تلاش',
    'Police stations & posts': 'تھانہ جات و چوکیاں', 'type to filter stations / posts': 'تھانہ / چوکی تلاش کرنے کے لیے لکھیں',
    'Include PP/CP under a police station': 'تھانے کے ساتھ اس کی چوکیاں شامل کریں',
    'District map': 'ضلعی نقشہ', 'Sanctioned strength': 'منظور شدہ نفری', 'Staff posted': 'تعینات نفری',
    'District overview': 'ضلعی جائزہ', 'Station details': 'تھانے کی تفصیل', 'Resources': 'گاڑیاں و اسلحہ',
    'Duty roster': 'ڈیوٹی روسٹر', 'Dashboard': 'ڈیش بورڈ', 'Map': 'نقشہ', 'Sanctioned': 'منظور شدہ',
    'Staff': 'نفری', 'Overview': 'جائزہ', 'Details': 'تفصیل', 'Roster': 'روسٹر',
    # buttons / columns
    'Edit sanctioned strength…': 'منظور شدہ نفری درج کریں…', 'Print return (PDF)…': 'گوشوارہ پرنٹ کریں…',
    '+ Add staff': '+ نفری شامل کریں', 'Open / edit': 'کھولیں / تبدیل کریں', 'Transfer…': 'تبادلہ…', 'History': 'تاریخچہ',
    'Delete': 'حذف کریں', 'Export this list (CSV)': 'یہ فہرست ایکسپورٹ کریں',
    'Designation': 'عہدہ', 'Sanctioned': 'منظور شدہ', 'Posted': 'تعینات', 'On duty': 'ڈیوٹی پر', 'Vacant': 'خالی',
    'Excess': 'زائد', 'Name': 'نام', 'Father name': 'ولدیت', 'Belt No.': 'بیلٹ نمبر', 'Status': 'حیثیت',
    'Posted at': 'تعیناتی', 'Since': 'تاریخ تعیناتی', 'Police station': 'تھانہ', 'Sub-division': 'سب ڈویژن',
    'Item': 'آئٹم', 'Category': 'قسم', 'Held': 'موجود', 'Serviceable': 'قابل استعمال', 'Unserviceable': 'ناقابل استعمال',
    'Shortage': 'کمی', 'Surplus': 'زائد', 'Remarks': 'کیفیت', 'Duty': 'ڈیوٹی', 'Point / location': 'مقام / پوائنٹ',
    'Time': 'وقت', 'Officers': 'اہلکار', 'Vehicle': 'گاڑی', 'Date': 'تاریخ',
    'Drive from': 'روانگی', 'to': 'تا', 'Go': 'چلیں', 'Clear': 'صاف کریں', 'Fit district': 'پورا ضلع',
    '📍 Nearest station': '📍 قریب ترین تھانہ',
    # reports
    'OFFICE OF THE DISTRICT POLICE OFFICER': 'دفتر ڈسٹرکٹ پولیس آفیسر', 'CHARSADDA': 'چارسدہ',
    'As on': 'بتاریخ', 'Page': 'صفحہ', 'of': 'از', 'TOTAL': 'میزان', 'DISTRICT TOTAL': 'ضلعی میزان', 'S#': 'نمبر شمار',
    'SANCTIONED STRENGTH RETURN': 'گوشوارہ منظور شدہ نفری', 'Strength by rank': 'عہدہ وار نفری',
    'Breakdown by police station and posts': 'تھانہ و چوکی وار تفصیل', 'Unit': 'یونٹ', 'Type': 'قسم',
    'DISTRICT VACANCY STATEMENT – SANCTIONED vs POSTED STRENGTH': 'ضلعی گوشوارہ خالی آسامیاں – منظور شدہ بمقابلہ تعینات نفری',
    'District summary by rank': 'ضلع کا عہدہ وار خلاصہ', 'NOMINAL ROLL OF STAFF': 'نفری کی فہرست',
    'Prepared by (Moharrir)': 'تیار کنندہ (محرر)', 'Station House Officer': 'ایس ایچ او', 'Verified by SDPO': 'تصدیق ایس ڈی پی او',
    'Prepared by': 'تیار کنندہ', 'Verified by': 'تصدیق کنندہ', 'Checked by': 'پڑتال کنندہ',
    'Prepared by (Establishment Branch)': 'تیار کنندہ (اسٹیبلشمنٹ برانچ)',
    'District Police Officer, Charsadda': 'ڈسٹرکٹ پولیس آفیسر، چارسدہ',
    'RESOURCES STATEMENT – VEHICLES, WEAPONS AND EQUIPMENT': 'گوشوارہ گاڑیاں، اسلحہ و سامان',
    'DAILY DUTY ROSTER': 'روزانہ ڈیوٹی روسٹر', 'NAKABANDI / PATROL DUTY SHEET': 'ناکہ بندی / گشت ڈیوٹی شیٹ',
    'Vehicles checked': 'چیک شدہ گاڑیاں', 'Persons checked': 'چیک شدہ افراد', 'Recoveries / arrests': 'برآمدگی / گرفتاری',
    'Signature of in-charge': 'دستخط انچارج', 'No duties entered for this date.': 'اس تاریخ کی کوئی ڈیوٹی درج نہیں۔',
    'No staff entered.': 'کوئی نفری درج نہیں۔', 'staff': 'اہلکار',
    'DISTANCE AND TRAVEL TIME BETWEEN POLICE STATIONS': 'تھانوں کے درمیان فاصلہ اور سفر کا وقت',
    'Police station / post / office': 'تھانہ / چوکی / دفتر',
    'Satellite': 'سیٹلائٹ', 'Satellite + layers': 'سیٹلائٹ اور نقشہ',
}


def set_language(lang, shaping='auto'):
    global _lang, _shaping
    _lang = 'ur' if lang == 'ur' else 'en'
    _shaping = shaping if shaping in ('auto', 'app', 'system') else 'auto'


def language():
    return _lang


def has_urdu(s):
    return any('؀' <= c <= 'ۿ' or 'ﭐ' <= c <= '﻿' for c in str(s))


class Shaped(str):
    """Marks text that is already shaped, so it is never shaped twice."""


def shape(s):
    """Shaped, visual-order text (for reportlab, and for Tk where the system does not shape)."""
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


def ui(s):
    """Text for a Tk widget."""
    if not has_urdu(s):
        return s
    if _shaping == 'system' or (_shaping == 'auto' and sys.platform == 'win32'):
        return s
    return shape(s)


def T(s):
    """Screen label: Urdu when the user chose Urdu, else English."""
    return ui(UR.get(s, s)) if _lang == 'ur' else s


def R(s, lang):
    """Report text in the given language, in logical order (shape it once, when drawing)."""
    return UR.get(s, s) if lang == 'ur' else s


def resource(*parts):
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


_fonts_done = False


def register_pdf_fonts():
    """Register the Urdu font with reportlab once. Returns True if available."""
    global _fonts_done
    if _fonts_done:
        return True
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    try:
        pdfmetrics.registerFont(TTFont('Urdu', resource('fonts', 'NotoNaskhArabic-Regular.ttf')))
        pdfmetrics.registerFont(TTFont('Urdu-Bold', resource('fonts', 'NotoNaskhArabic-Bold.ttf')))
        from reportlab.lib.fonts import addMapping
        addMapping('Urdu', 0, 0, 'Urdu'); addMapping('Urdu', 1, 0, 'Urdu-Bold')
        addMapping('Urdu', 0, 1, 'Urdu'); addMapping('Urdu', 1, 1, 'Urdu-Bold')
        _fonts_done = True
    except Exception:
        return False
    return True

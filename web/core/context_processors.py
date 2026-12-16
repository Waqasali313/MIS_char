from core.services.constants import PERMS, ROLES
from core.services.urdu import T_lang, UR


class TranslationMap(dict):
    """Allows {{ T.key }} or {{ T|get:'Key' }} style access in templates."""
    def __init__(self, lang):
        super().__init__()
        self.lang = lang

    def __getitem__(self, key):
        return T_lang(key, self.lang)


def app_context(request):
    svc = getattr(request, 'app_service', None)
    user = getattr(request, 'app_user', None)
    lang = getattr(request, 'app_lang', 'en')
    perms = {}
    if user and svc:
        perms = {k: svc.can(k) for k in PERMS}
    last_backup = svc.get_setting('last_backup', 'never') if svc else 'never'
    try:
        lock_minutes = int(svc.get_setting('lock_minutes', '15') or 0) if svc else 15
    except ValueError:
        lock_minutes = 15

    # Build translated labels dictionary for templates
    labels = {k: T_lang(k, lang) for k in UR}

    return {
        'app_user': user,
        'app_role_label': ROLES.get(user['role'], user['role']) if user else '',
        'perms': perms,
        'lang': lang,
        'is_rtl': lang == 'ur',
        'last_backup': last_backup or 'never',
        'lock_minutes': lock_minutes,
        'L': labels,
        'app_version': '3.3 Web',
    }

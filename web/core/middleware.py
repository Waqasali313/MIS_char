import time
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from core.models import AppUser
from core.services.db_service import StaffService, _user_dict

EXEMPT_PREFIXES = ('/static/', '/setup/', '/login/', '/forgot-password/', '/health/')


class AppSessionMiddleware:
    """Enforces bootstrap setup, authenticated sessions, 15-minute idle lock, forced password change, and language."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith('/static/') or path == '/health/':
            return self.get_response(request)

        StaffService.ensure_seeded()

        # First-time setup if no accounts exist
        if AppUser.objects.count() == 0:
            if not path.startswith('/setup/'):
                return redirect('/setup/')
            request.app_user = None
            request.app_service = StaffService(None)
            request.app_lang = 'en'
            return self.get_response(request)

        uid = request.session.get('app_user_id')
        user_obj = AppUser.objects.filter(id=uid, active=1).first() if uid else None
        if user_obj is None and uid is not None:
            request.session.flush()

        request.app_user = _user_dict(user_obj)
        request.app_service = StaffService(request.app_user)
        me = request.app_user['username'] if request.app_user else 'system'
        request.app_lang = request.app_service.get_setting(f'lang:{me}', 'en') or 'en'

        # Allow public auth endpoints when not logged in
        if path.startswith(EXEMPT_PREFIXES):
            return self.get_response(request)

        if request.app_user is None:
            if path.startswith('/api/'):
                return JsonResponse({'error': 'Authentication required.', 'login_url': '/login/'}, status=401)
            return redirect(f'/login/?next={path}')

        # Check forced password change
        if request.app_user.get('must_change') and not path.startswith(('/change-password/', '/logout/')):
            if path.startswith('/api/'):
                return JsonResponse({'error': 'Password change required.', 'redirect': '/change-password/?forced=1'}, status=403)
            return redirect('/change-password/?forced=1')

        # Check idle lock
        if not path.startswith(('/lock/', '/lock-now/', '/logout/', '/switch-user/')):
            try:
                lock_mins = int(request.app_service.get_setting('lock_minutes', '15') or 0)
            except ValueError:
                lock_mins = 15
            now_ts = time.time()
            last_ts = request.session.get('last_activity_ts')
            if request.session.get('locked'):
                if path.startswith('/api/'):
                    return JsonResponse({'error': 'Session locked.', 'locked': True}, status=423)
                return redirect(f'/lock/?next={path}')
            if lock_mins > 0 and last_ts and (now_ts - float(last_ts)) > lock_mins * 60:
                request.session['locked'] = True
                request.app_service.log_lock()
                if path.startswith('/api/'):
                    return JsonResponse({'error': 'Session locked due to inactivity.', 'locked': True}, status=423)
                return redirect(f'/lock/?next={path}')
            request.session['last_activity_ts'] = now_ts

        return self.get_response(request)

import datetime as dt
import time
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.models import AppUser
from core.services.db_service import StaffService


def health_check(request):
    return JsonResponse({'status': 'ok', 'app': 'Charsadda Police Staff Manager', 'version': '3.3 Web'})


@require_http_methods(['GET', 'POST'])
def setup_first_admin(request):
    if AppUser.objects.count() > 0:
        return redirect('/login/')
    error = ''
    username = 'admin'
    full_name = ''
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        full_name = request.POST.get('full_name', '').strip()
        p1 = request.POST.get('password', '')
        p2 = request.POST.get('password2', '')
        if p1 != p2:
            error = 'The two passwords do not match.'
        else:
            try:
                svc = StaffService(None)
                uid = svc.create_user(username, full_name, 'admin', p1)
                key = svc._set_recovery_key(uid, 'created with the first administrator account')
                request.session['pending_recovery_key'] = {'key': key, 'username': username}
                return redirect('/setup/recovery-key/')
            except ValueError as e:
                error = str(e)
    return render(request, 'core/auth_setup.html', {
        'error': error, 'username': username, 'full_name': full_name,
    })


@require_http_methods(['GET', 'POST'])
def setup_recovery_key(request):
    pending = request.session.get('pending_recovery_key')
    if not pending:
        return redirect('/login/')
    error = ''
    if request.method == 'POST':
        if request.POST.get('action') == 'download':
            txt = (
                f'District Police Charsadda – Staff Manager\n'
                f'Administrator recovery key\n\n'
                f'User name: {pending["username"]}\n'
                f'Recovery key: {pending["key"]}\n'
                f'Created: {dt.datetime.now():%Y-%m-%d %H:%M}\n\n'
                f'Use: log-in window -> "Forgot password? (administrator)". The key works once.\n'
                f'Keep this file away from the server/computer that runs the app.\n'
            )
            resp = HttpResponse(txt, content_type='text/plain; charset=utf-8')
            resp['Content-Disposition'] = 'attachment; filename="Charsadda_staff_app_recovery_key.txt"'
            return resp
        if request.POST.get('confirmed') == 'on':
            request.session.pop('pending_recovery_key', None)
            messages.success(request, 'Administrator account created. Please log in.')
            return redirect('/login/')
        error = 'Write down or save the recovery key first, then tick the confirmation box.'
    return render(request, 'core/auth_recovery_key.html', {
        'key': pending['key'],
        'username': pending['username'],
        'error': error,
        'title': 'Administrator recovery key',
        'subtitle': 'First-time setup – save this key before continuing.',
    })


@require_http_methods(['GET', 'POST'])
def login_view(request):
    if AppUser.objects.count() == 0:
        return redirect('/setup/')
    if request.app_user and not request.session.get('locked'):
        return redirect('/')
    error = ''
    username = request.GET.get('username', '')
    next_url = request.GET.get('next') or request.POST.get('next') or '/'
    if not next_url.startswith('/'):
        next_url = '/'
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        svc = StaffService(None)
        try:
            user = svc.authenticate(username, password)
            request.session.cycle_key()
            request.session['app_user_id'] = user['id']
            request.session['locked'] = False
            request.session['last_activity_ts'] = time.time()
            # Trigger daily auto-backup and monthly snapshot on login
            try:
                svc.ensure_daily_auto_backup_and_snapshot()
            except Exception:
                pass
            if user.get('must_change'):
                return redirect('/change-password/?forced=1')
            if user['role'] == 'admin' and not svc.has_recovery_key(user['id']):
                messages.warning(
                    request,
                    'Your administrator account has no recovery key yet. Create one under Account → My recovery key.',
                )
            return redirect(next_url)
        except ValueError as e:
            error = str(e)
    return render(request, 'core/auth_login.html', {
        'error': error, 'username': username, 'next': next_url,
    })


@require_http_methods(['GET', 'POST'])
def forgot_password_view(request):
    error = ''
    username = request.GET.get('username', '')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        key = request.POST.get('key', '').strip()
        p1 = request.POST.get('password', '')
        p2 = request.POST.get('password2', '')
        if p1 != p2:
            error = 'The new passwords do not match.'
        else:
            svc = StaffService(None)
            try:
                new_key = svc.recover_password(username, key, p1)
                request.session['pending_recovery_key'] = {'key': new_key, 'username': username}
                messages.success(request, 'Your new password is set. Save your NEW one-time recovery key below.')
                return redirect('/setup/recovery-key/')
            except ValueError as e:
                error = str(e)
    return render(request, 'core/auth_forgot.html', {'error': error, 'username': username})


@require_http_methods(['GET', 'POST'])
def lock_screen_view(request):
    if not request.app_user:
        return redirect('/login/')
    error = ''
    next_url = request.GET.get('next') or request.POST.get('next') or '/'
    if not next_url.startswith('/'):
        next_url = '/'
    if request.method == 'POST':
        password = request.POST.get('password', '')
        svc = StaffService(None)
        try:
            user = svc.authenticate(request.app_user['username'], password)
            request.session['app_user_id'] = user['id']
            request.session['locked'] = False
            request.session['last_activity_ts'] = time.time()
            return redirect(next_url)
        except ValueError as e:
            error = str(e)
    return render(request, 'core/auth_lock.html', {
        'username': request.app_user['username'],
        'full_name': request.app_user['full_name'],
        'error': error,
        'next': next_url,
    })


@require_http_methods(['POST'])
def lock_now_view(request):
    if request.app_user:
        request.app_service.log_lock()
        request.session['locked'] = True
    return redirect('/lock/')


@require_http_methods(['GET', 'POST'])
def logout_view(request):
    if request.app_user:
        request.app_service.logout()
    request.session.flush()
    return redirect('/login/')


@require_http_methods(['GET', 'POST'])
def change_password_view(request):
    if not request.app_user:
        return redirect('/login/')
    forced = request.GET.get('forced') == '1' or bool(request.app_user.get('must_change'))
    error = ''
    if request.method == 'POST':
        old = request.POST.get('old_password', '')
        p1 = request.POST.get('new_password', '')
        p2 = request.POST.get('new_password2', '')
        if p1 != p2:
            error = 'The new passwords do not match.'
        else:
            try:
                request.app_service.change_password(old, p1)
                messages.success(request, 'Password changed successfully.')
                return redirect('/')
            except ValueError as e:
                error = str(e)
    return render(request, 'core/auth_change_password.html', {'forced': forced, 'error': error})


@require_http_methods(['GET', 'POST'])
def my_recovery_key_view(request):
    if not request.app_user or request.app_user['role'] != 'admin':
        messages.error(request, 'Only an administrator can have a recovery key.')
        return redirect('/')
    svc = request.app_service
    has_key = svc.has_recovery_key(request.app_user['id'])
    error = ''
    new_key = None
    if request.method == 'POST':
        if request.POST.get('action') == 'download' and request.session.get('latest_my_rk'):
            rk = request.session['latest_my_rk']
            txt = (
                f'District Police Charsadda – Staff Manager\n'
                f'Administrator recovery key\n\n'
                f'User name: {request.app_user["username"]}\n'
                f'Recovery key: {rk}\n'
                f'Created: {dt.datetime.now():%Y-%m-%d %H:%M}\n\n'
                f'Use: log-in window -> "Forgot password? (administrator)". The key works once.\n'
            )
            resp = HttpResponse(txt, content_type='text/plain; charset=utf-8')
            resp['Content-Disposition'] = 'attachment; filename="Charsadda_staff_app_recovery_key.txt"'
            return resp
        pw = request.POST.get('password', '')
        try:
            new_key = svc.make_recovery_key(pw)
            request.session['latest_my_rk'] = new_key
            has_key = True
        except (ValueError, PermissionError) as e:
            error = str(e)
    return render(request, 'core/auth_my_recovery_key.html', {
        'has_key': has_key, 'new_key': new_key, 'error': error,
    })


@require_http_methods(['POST'])
def set_language_view(request):
    if not request.app_user:
        return redirect('/login/')
    lang = 'ur' if request.POST.get('lang') == 'ur' else 'en'
    me = request.app_user['username']
    request.app_service._put_setting(f'lang:{me}', lang)
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/'
    if not next_url.startswith('/'):
        next_url = '/'
    return redirect(next_url)

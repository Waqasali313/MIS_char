import datetime as dt
import json
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.decorators import require_perm
from core.models import AuditEntry
from core.services import sat_tiles
from core.services.constants import ROLES
from core.services.routing import CLASS_TEXT, DEFAULT_KMH, get_road_network


# ====================================================================================== User Accounts
@require_perm('manage_users')
def users_view(request):
    svc = request.app_service
    if request.method == 'POST':
        action = request.POST.get('action', '')
        try:
            if action == 'create':
                p1 = request.POST.get('password', '')
                p2 = request.POST.get('password2', '')
                if p1 != p2:
                    raise ValueError('The passwords do not match.')
                svc.create_user(
                    request.POST.get('username', ''),
                    request.POST.get('full_name', ''),
                    request.POST.get('role', 'data_entry'),
                    p1,
                    must_change=True,
                )
                messages.success(request, 'User created. They must choose their own password at first login.')
            elif action == 'update':
                uid = int(request.POST['user_id'])
                svc.update_user(
                    uid,
                    request.POST.get('full_name', ''),
                    request.POST.get('role', ''),
                    request.POST.get('active') == 'on',
                )
                messages.success(request, 'User updated.')
            elif action == 'reset':
                uid = int(request.POST['user_id'])
                p = request.POST.get('password', '')
                svc.reset_password(uid, p)
                messages.success(request, 'Temporary password set. User must choose a new one at next login.')
        except (ValueError, PermissionError) as e:
            messages.error(request, str(e))
        return redirect('/users/')

    users = svc.list_users()
    for u in users:
        u['role_label'] = ROLES.get(u['role'], u['role'])
    return render(request, 'core/users.html', {
        'active_nav': 'users',
        'users': users,
        'roles': ROLES,
    })


# ====================================================================================== Change Log (Audit)
@require_perm('view_audit')
def audit_view(request):
    svc = request.app_service
    text = request.GET.get('q', '').strip()
    username = request.GET.get('user', '').strip()
    date_from = request.GET.get('from', (dt.date.today() - dt.timedelta(days=30)).isoformat()).strip()
    date_to = request.GET.get('to', dt.date.today().isoformat()).strip()
    rows = svc.audit_rows(text=text, username=username, date_from=date_from, date_to=date_to)

    if request.GET.get('export') == 'csv':
        data = svc.export_audit_csv_bytes(rows)
        fname = f'change_log_{dt.date.today().isoformat()}.csv'
        resp = HttpResponse(data, content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="{fname}"'
        return resp

    verify_result = None
    if request.method == 'POST' and request.POST.get('action') == 'verify':
        ok, n, bad = svc.verify_audit()
        verify_result = {'ok': ok, 'count': n, 'bad_id': bad}

    distinct_users = sorted(set(AuditEntry.objects.values_list('username', flat=True)))
    return render(request, 'core/audit.html', {
        'active_nav': 'audit',
        'rows': rows,
        'q': text,
        'sel_user': username,
        'date_from': date_from,
        'date_to': date_to,
        'distinct_users': distinct_users,
        'verify_result': verify_result,
    })


# ====================================================================================== Settings (Admin)
@require_perm('settings')
@require_http_methods(['GET', 'POST'])
def settings_view(request):
    svc = request.app_service
    if request.method == 'POST':
        section = request.POST.get('section', '')
        try:
            if section == 'speeds':
                if request.POST.get('restore_defaults') == '1':
                    sp = dict(DEFAULT_KMH)
                else:
                    sp = {}
                    for k in DEFAULT_KMH:
                        x = float(request.POST.get(f'speed_{k}', DEFAULT_KMH[k]))
                        if not 3 <= x <= 140:
                            raise ValueError(f'{CLASS_TEXT[k]}: enter a speed between 3 and 140 km/h.')
                        sp[k] = x
                metric = 'min' if request.POST.get('route_metric') == 'min' else 'km'
                svc.set_setting('road_speeds', json.dumps(sp))
                svc.set_setting('route_metric', metric)
                get_road_network(speeds=sp)
                messages.success(request, 'Road speeds and route preference saved.')

            elif section == 'satellite':
                kind = request.POST.get('sat_kind', 'esri')
                if kind == 'esri':
                    val = ''
                else:
                    url = request.POST.get('sat_url', '').strip()
                    if not all(tok in url for tok in ('{z}', '{x}', '{y}')):
                        raise ValueError('The tile address must contain {z}, {x} and {y}.')
                    z = int(request.POST.get('sat_max_zoom', 18))
                    if not 10 <= z <= 21:
                        raise ValueError('Most detailed zoom level: a number from 10 to 21.')
                    att = request.POST.get('sat_attribution', '').strip() or 'Imagery: own source'
                    val = json.dumps({'url': url, 'max_zoom': z, 'name': 'Custom imagery', 'attribution': att})
                svc.set_setting('sat_source', val)
                messages.success(request, 'Satellite imagery source updated.')

            elif section == 'backup_cfg':
                keep = int(request.POST.get('backup_keep', 30))
                lock = int(request.POST.get('lock_minutes', 15))
                if keep < 3 or lock < 0:
                    raise ValueError('Copies to keep must be at least 3; idle minutes 0 or more.')
                svc.set_setting('backup_keep', keep)
                svc.set_setting('lock_minutes', lock)
                messages.success(request, 'Backup & idle-lock settings saved.')

            elif section == 'designations':
                action = request.POST.get('des_action', '')
                if action == 'add':
                    n = request.POST.get('name', '').strip()
                    s = request.POST.get('short', '').strip() or n[:6]
                    svc.add_designation(n, s)
                    messages.success(request, f'Designation "{n}" added.')
                elif action == 'up':
                    svc.move_designation(int(request.POST['id']), -1)
                elif action == 'down':
                    svc.move_designation(int(request.POST['id']), 1)
                elif action == 'urdu':
                    svc.set_urdu_name('designations', int(request.POST['id']), request.POST.get('name_ur', ''))
                    messages.success(request, 'Designation Urdu name updated.')
                elif action == 'delete':
                    svc.delete_designation(int(request.POST['id']))
                    messages.success(request, 'Designation deleted.')

        except (ValueError, PermissionError) as e:
            messages.error(request, str(e))
        return redirect('/settings/')

    try:
        cur_speeds = json.loads(svc.get_setting('road_speeds') or '{}')
    except ValueError:
        cur_speeds = {}
    speed_rows = [
        {'key': k, 'label': CLASS_TEXT[k], 'default': d, 'value': cur_speeds.get(k, d)}
        for k, d in DEFAULT_KMH.items()
    ]
    try:
        sat_raw = json.loads(svc.get_setting('sat_source') or '{}')
    except ValueError:
        sat_raw = {}
    sat_src = sat_tiles.load_source(svc)

    return render(request, 'core/settings.html', {
        'active_nav': 'settings',
        'speed_rows': speed_rows,
        'route_metric': svc.get_setting('route_metric') or 'km',
        'sat_is_custom': bool(sat_raw.get('url')),
        'sat_raw': sat_raw,
        'sat_active': sat_src,
        'backup_keep': svc.get_setting('backup_keep', '30') or '30',
        'lock_minutes': svc.get_setting('lock_minutes', '15') or '15',
        'last_backup': svc.get_setting('last_backup', 'never') or 'never',
        'backups': svc.list_backups(),
        'designations': svc.designations(),
    })


@require_perm('backup')
@require_http_methods(['POST'])
def backup_now_view(request):
    name, _ = request.app_service.auto_backup('manual')
    messages.success(request, f'Backup snapshot saved: {name}')
    return redirect(request.META.get('HTTP_REFERER') or '/settings/')


@require_perm('backup')
def backup_download_view(request):
    bid = request.GET.get('id')
    if bid and bid.isdigit():
        fname, raw = request.app_service.get_backup_bytes(int(bid))
    else:
        fname, raw = request.app_service.manual_backup_bytes()
    resp = HttpResponse(raw, content_type='application/gzip')
    resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@require_perm('restore')
@require_http_methods(['POST'])
def restore_backup_view(request):
    svc = request.app_service
    bid = request.POST.get('backup_id')
    f = request.FILES.get('file')
    try:
        if bid and bid.isdigit():
            fname, raw = svc.get_backup_bytes(int(bid))
            safety = svc.restore_from_bytes(raw, source_name=fname)
        elif f:
            safety = svc.restore_from_bytes(f.read(), source_name=f.name)
        else:
            raise ValueError('Choose a backup snapshot or upload a backup file (.json.gz, .json, or .db).')
        messages.success(request, f'Backup restored cleanly. Previous data saved first as: {safety}')
    except Exception as e:
        messages.error(request, f'Restore failed: {e}')
    return redirect('/settings/')

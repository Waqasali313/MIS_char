import datetime as dt
import json
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.decorators import require_perm
from core.services import reports
from core.services.constants import ITEM_CATEGORIES
from core.services.routing import get_road_network
from core.views.helpers import build_unit_tree, resolve_scope


# ====================================================================================== Resources
def resources_view(request):
    svc = request.app_service
    scope = request.GET.get('scope', 'ALL')
    include_posts = request.GET.get('include_posts', '1') != '0'
    cat = request.GET.get('cat', '')
    units, by_id, ordered_groups = build_unit_tree(svc)
    ids, scope_title, scope_sub, sel_unit = resolve_scope(svc, scope, include_posts=include_posts)

    rows = svc.resources(ids, cat or None)
    single_unit = sel_unit is not None and (not include_posts or len(ids or []) == 1)
    for r in rows:
        r['remarks'] = svc.get_unit_item(sel_unit['id'], r['item_id'])['remarks'] if single_unit else ''

    totals = {
        'sanctioned': sum(r['sanctioned'] for r in rows),
        'held': sum(r['held'] for r in rows),
        'serviceable': sum(r['serviceable'] for r in rows),
        'unserviceable': sum(r['unserviceable'] for r in rows),
        'shortage': sum(r['shortage'] for r in rows),
        'surplus': sum(r['surplus'] for r in rows),
    }

    edit_items = []
    if sel_unit:
        for it in svc.item_types(cat or None):
            cur = svc.get_unit_item(sel_unit['id'], it['id'])
            edit_items.append({
                'id': it['id'], 'category': it['category'], 'name': it['name'],
                'sanctioned': cur['sanctioned'], 'held': cur['held'],
                'unserviceable': cur['unserviceable'], 'remarks': cur['remarks'],
            })

    return render(request, 'core/resources.html', {
        'active_nav': 'resources',
        'scope': scope,
        'include_posts': include_posts,
        'cat': cat,
        'categories': ITEM_CATEGORIES,
        'ordered_groups': ordered_groups,
        'scope_title': scope_title,
        'scope_sub': scope_sub,
        'sel_unit': sel_unit,
        'has_children': bool(ids and len(ids) > 1),
        'rows': rows,
        'totals': totals,
        'edit_items': edit_items,
        'all_item_types': svc.item_types(),
    })


@require_perm('edit_resources')
@require_http_methods(['POST'])
def resources_save_view(request):
    svc = request.app_service
    try:
        uid = int(request.POST['unit_id'])
    except (KeyError, ValueError):
        messages.error(request, 'Select one police station, post or office first.')
        return redirect('/resources/')
    scope = request.POST.get('scope', str(uid))
    include_posts = request.POST.get('include_posts', '1')
    cat = request.POST.get('cat', '')

    items = svc.item_types(cat or None)
    try:
        for it in items:
            iid = it['id']
            if f'held_{iid}' in request.POST:
                svc.set_unit_item(
                    uid, iid,
                    request.POST.get(f'sanctioned_{iid}', 0),
                    request.POST.get(f'held_{iid}', 0),
                    request.POST.get(f'unserviceable_{iid}', 0),
                    request.POST.get(f'remarks_{iid}', ''),
                )
        messages.success(request, 'Resource numbers saved.')
    except (ValueError, PermissionError) as e:
        messages.error(request, f'{it["name"]}: {e}')
    return redirect(f'/resources/?scope={scope}&include_posts={include_posts}&cat={cat}')


@require_perm('edit_resources')
@require_http_methods(['POST'])
def item_types_manage_view(request):
    svc = request.app_service
    action = request.POST.get('action', '')
    next_url = request.POST.get('next') or '/resources/'
    try:
        if action == 'add':
            svc.add_item_type(
                request.POST.get('category', ''),
                request.POST.get('name', ''),
                request.POST.get('short', ''),
                request.POST.get('name_ur', ''),
            )
            messages.success(request, 'Resource item added.')
        elif action == 'urdu':
            svc.set_urdu_name('item_types', int(request.POST['id']), request.POST.get('name_ur', ''))
            messages.success(request, 'Urdu name updated.')
        elif action == 'delete':
            svc.delete_item_type(int(request.POST['id']))
            messages.success(request, 'Resource item deleted.')
    except (ValueError, PermissionError) as e:
        messages.error(request, str(e))
    return redirect(next_url)


# ====================================================================================== Duty Roster
def roster_view(request):
    svc = request.app_service
    scope = request.GET.get('scope', 'ALL')
    include_posts = request.GET.get('include_posts', '1') != '0'
    date_str = request.GET.get('date') or dt.date.today().isoformat()
    try:
        d_obj = dt.date.fromisoformat(date_str)
    except ValueError:
        d_obj = dt.date.today()
        date_str = d_obj.isoformat()
        messages.error(request, 'Date must be YYYY-MM-DD.')

    units, by_id, ordered_groups = build_unit_tree(svc)
    ids, scope_title, scope_sub, sel_unit = resolve_scope(svc, scope, include_posts=include_posts)

    duties = svc.duties(date_str, ids) if sel_unit else []
    for du in duties:
        du['team_text'] = ', '.join(
            f'{m["dshort"]} {m["name"]}' + (f' ({m["belt_no"]})' if m['belt_no'] else '')
            for m in du['team']
        )

    staff_candidates = []
    free_staff = []
    used_ids = {m['id'] for du in duties for m in du['team']}
    on_duty_count = 0
    if sel_unit:
        all_unit_staff = svc.staff_list(ids)
        on_duty_list = [s for s in all_unit_staff if s['status'] == 'On duty']
        on_duty_count = len(on_duty_list)
        free_staff = [s for s in on_duty_list if s['id'] not in used_ids]
        staff_candidates = sorted(all_unit_staff, key=lambda s: (s['status'] != 'On duty', s['dorder'], s['name']))

    return render(request, 'core/roster.html', {
        'active_nav': 'roster',
        'scope': scope,
        'include_posts': include_posts,
        'date': date_str,
        'prev_date': (d_obj - dt.timedelta(days=1)).isoformat(),
        'next_date': (d_obj + dt.timedelta(days=1)).isoformat(),
        'today_date': dt.date.today().isoformat(),
        'day_name': d_obj.strftime('%A'),
        'day_pretty': d_obj.strftime('%A %d %B %Y'),
        'ordered_groups': ordered_groups,
        'scope_title': scope_title,
        'scope_sub': scope_sub,
        'sel_unit': sel_unit,
        'unit_choices': [by_id[i] for i in ids] if ids else [],
        'duties': duties,
        'duty_types': svc.duty_types(),
        'staff_candidates': staff_candidates,
        'deployed_count': len(used_ids),
        'on_duty_count': on_duty_count,
        'free_staff': free_staff,
    })


@require_perm('edit_roster', api=True)
@require_http_methods(['POST'])
def api_duty_save(request):
    svc = request.app_service
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST.dict()

    duty_id = data.get('id')
    duty_id = int(duty_id) if duty_id not in (None, '', 'null') else None
    fields = {
        'date': (data.get('date') or '').strip(),
        'unit_id': int(data['unit_id']) if data.get('unit_id') else None,
        'duty_type_id': int(data['duty_type_id']) if data.get('duty_type_id') else None,
        'point': (data.get('point') or '').strip(),
        'time_from': (data.get('time_from') or '').strip(),
        'time_to': (data.get('time_to') or '').strip(),
        'vehicle': (data.get('vehicle') or '').strip(),
        'remarks': (data.get('remarks') or '').strip(),
        'staff_ids': [int(x) for x in (data.get('staff_ids') or [])],
    }
    try:
        svc._check_duty(fields)
    except ValueError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)

    warns = svc.duty_warnings(fields, duty_id)
    if warns and not data.get('confirm_warnings'):
        return JsonResponse({'ok': False, 'needs_confirm': True, 'warnings': warns}, status=200)

    try:
        new_id = svc.save_duty(duty_id, **fields)
    except (ValueError, PermissionError) as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    return JsonResponse({'ok': True, 'id': new_id})


@require_perm('edit_roster', api=True)
@require_http_methods(['POST'])
def api_duty_delete(request, duty_id):
    request.app_service.delete_duty(duty_id)
    return JsonResponse({'ok': True})


@require_perm('edit_roster')
@require_http_methods(['POST'])
def roster_copy_prev_view(request):
    svc = request.app_service
    date_str = request.POST.get('date', '')
    scope = request.POST.get('scope', '')
    include_posts = request.POST.get('include_posts', '1')
    try:
        uid = int(request.POST['unit_id'])
        d = dt.date.fromisoformat(date_str)
    except (KeyError, ValueError):
        messages.error(request, 'Select a unit and valid date first.')
        return redirect(f'/roster/?scope={scope}&date={date_str}')
    prev = (d - dt.timedelta(days=1)).isoformat()
    try:
        n, dropped = svc.copy_duties(prev, date_str, uid)
        msg = f'{n} duties copied from {prev}.'
        if dropped:
            msg += f' Left out (no longer on duty here): {", ".join(dropped)}'
        messages.success(request, msg)
    except ValueError as e:
        messages.warning(request, str(e))
    return redirect(f'/roster/?scope={scope}&include_posts={include_posts}&date={date_str}')


@require_perm('edit_roster')
@require_http_methods(['POST'])
def duty_types_manage_view(request):
    svc = request.app_service
    action = request.POST.get('action', '')
    next_url = request.POST.get('next') or '/roster/'
    try:
        if action == 'add':
            svc.add_duty_type(
                request.POST.get('name', ''),
                request.POST.get('name_ur', ''),
                request.POST.get('on_sheet') == 'on',
            )
            messages.success(request, 'Duty type added.')
        elif action == 'urdu':
            svc.set_urdu_name('duty_types', int(request.POST['id']), request.POST.get('name_ur', ''))
            messages.success(request, 'Urdu name updated.')
        elif action == 'delete':
            svc.delete_duty_type(int(request.POST['id']))
            messages.success(request, 'Duty type deleted.')
    except (ValueError, PermissionError) as e:
        messages.error(request, str(e))
    return redirect(next_url)


# ====================================================================================== Reports Center
def reports_view(request):
    svc = request.app_service
    units = svc.units()
    sorted_units = sorted(units, key=lambda u: (not u['name'].startswith('PS '), u['name']))
    subdivisions = sorted({u['subdivision'] for u in units if u['subdivision']})
    scopes = (
        [{'value': 'ALL', 'label': 'District Charsadda'}]
        + [{'value': f'sd:{sd}', 'label': f'{sd} sub-division'} for sd in subdivisions]
        + [{'value': str(u['id']), 'label': u['name']} for u in sorted_units]
    )
    return render(request, 'core/reports.html', {
        'active_nav': 'reports',
        'units': sorted_units,
        'scopes': scopes,
        'today': dt.date.today().isoformat(),
        'default_kind': request.GET.get('kind', 'station'),
        'default_unit': request.GET.get('unit', ''),
        'default_date': request.GET.get('date', dt.date.today().isoformat()),
    })


def _resolve_report_scope(svc, scope_val):
    units = svc.units()
    by_id = {u['id']: u for u in units}
    if not scope_val or scope_val == 'ALL' or scope_val == 'District Charsadda':
        return None, 'District Charsadda'
    if scope_val.startswith('sd:'):
        sd = scope_val[3:]
        top = [u['id'] for u in units if u['parent_id'] is None and u['subdivision'] == sd]
        ids = top + [c for t in top for c in svc.children(t)]
        return ids, f'{sd} sub-division'
    uid = int(scope_val)
    return [uid] + svc.children(uid), by_id[uid]['name']


@require_perm('reports')
def generate_report_view(request):
    svc = request.app_service
    kind = request.GET.get('kind', 'station')
    lang = 'ur' if request.GET.get('lang') == 'ur' else 'en'
    personal = request.GET.get('personal') == '1'
    include_posts = request.GET.get('posts', '1') != '0'
    include_out = request.GET.get('out') == '1'
    date_str = (request.GET.get('date') or dt.date.today().isoformat()).strip()
    dist_fmt = request.GET.get('dist_fmt', 'pdf')
    download = request.GET.get('download') == '1'

    if personal and not svc.can('export_data'):
        messages.error(request, 'Viewer accounts cannot generate reports containing CNIC or phone numbers.')
        return redirect('/reports/')

    units = svc.units()
    by_id = {u['id']: u for u in units}

    try:
        if kind in ('roster', 'naka'):
            dt.date.fromisoformat(date_str)
    except ValueError:
        messages.error(request, 'Date must be YYYY-MM-DD.')
        return redirect('/reports/')

    try:
        if kind == 'station':
            uid = int(request.GET['unit_id'])
            u = by_id[uid]
            raw_name = f'Strength_return_{u["name"]}'
            safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in raw_name).strip('_')
            fname = f'{safe}{"_Urdu" if lang == "ur" else ""}_{dt.date.today().isoformat()}.pdf'
            data = reports.station_return_bytes(svc, uid, include_posts=include_posts, personal=personal, lang=lang, filename=fname)

        elif kind == 'district':
            fname = f'District_vacancy_statement{"_Urdu" if lang == "ur" else ""}_{dt.date.today().isoformat()}.pdf'
            data = reports.district_statement_bytes(svc, lang=lang, filename=fname)

        elif kind == 'roll':
            ids, label = _resolve_report_scope(svc, request.GET.get('scope', 'ALL'))
            safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in f'Nominal_roll_{label}').strip('_')
            fname = f'{safe}{"_Urdu" if lang == "ur" else ""}_{dt.date.today().isoformat()}.pdf'
            data = reports.staff_list_bytes(svc, ids, label, personal=personal, include_out=include_out, lang=lang, filename=fname)

        elif kind == 'resources':
            ids, label = _resolve_report_scope(svc, request.GET.get('scope', 'ALL'))
            safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in f'Resources_{label}').strip('_')
            fname = f'{safe}{"_Urdu" if lang == "ur" else ""}_{dt.date.today().isoformat()}.pdf'
            data = reports.resources_statement_bytes(svc, ids, label, lang=lang, filename=fname)

        elif kind == 'roster':
            uid = int(request.GET['unit_id'])
            u = by_id[uid]
            uids = [uid] + (svc.children(uid) if include_posts else [])
            safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in f'Duty_roster_{u["name"]}_{date_str}').strip('_')
            fname = f'{safe}{"_Urdu" if lang == "ur" else ""}.pdf'
            data = reports.duty_roster_bytes(svc, date_str, uids, u['name'], lang=lang, filename=fname)

        elif kind == 'naka':
            uid = int(request.GET['unit_id'])
            u = by_id[uid]
            uids = [uid] + (svc.children(uid) if include_posts else [])
            safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in f'Nakabandi_sheet_{u["name"]}_{date_str}').strip('_')
            fname = f'{safe}{"_Urdu" if lang == "ur" else ""}.pdf'
            data = reports.nakabandi_sheet_bytes(svc, date_str, uids, u['name'], lang=lang, filename=fname)

        elif kind == 'distance':
            try:
                speeds = json.loads(svc.get_setting('road_speeds') or '{}')
            except (ValueError, TypeError):
                speeds = {}
            net = get_road_network(speeds=speeds)
            metric = 'min' if svc.get_setting('route_metric') == 'min' else 'km'
            if dist_fmt == 'xlsx':
                fname = f'Distance_chart_{dt.date.today().isoformat()}.xlsx'
                data = reports.distance_excel_bytes(svc, net, [u['id'] for u in sorted(units, key=lambda x: x['name'])], metric=metric, filename=fname)
                resp = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                resp['Content-Disposition'] = f'attachment; filename="{fname}"'
                return resp
            ps = sorted((u for u in units if u['kind'] == 'Police station'), key=lambda u: u['name'])
            fname = f'Distance_chart{"_Urdu" if lang == "ur" else ""}_{dt.date.today().isoformat()}.pdf'
            data = reports.distance_chart_bytes(svc, net, [u['id'] for u in ps], metric=metric, lang=lang, filename=fname)
        else:
            messages.error(request, 'Unknown report type.')
            return redirect('/reports/')
    except (KeyError, ValueError, PermissionError) as e:
        messages.error(request, str(e))
        return redirect('/reports/')

    resp = HttpResponse(data, content_type='application/pdf')
    disp = 'attachment' if download else 'inline'
    resp['Content-Disposition'] = f'{disp}; filename="{fname}"'
    return resp

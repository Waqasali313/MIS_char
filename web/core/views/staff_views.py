import datetime as dt
import json
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.decorators import require_perm
from core.services import sanction_io
from core.services.constants import STAFF_COLS, STATUSES, UNIT_KINDS
from core.views.helpers import build_unit_tree, resolve_scope


def sanctioned_view(request):
    svc = request.app_service
    scope = request.GET.get('scope', 'ALL')
    include_posts = request.GET.get('include_posts', '1') != '0'
    units, by_id, ordered_groups = build_unit_tree(svc)
    ids, scope_title, scope_sub, sel_unit = resolve_scope(svc, scope, include_posts=include_posts)

    rows = svc.strength(ids)
    totals = {
        'sanctioned': sum(r['sanctioned'] for r in rows),
        'posted': sum(r['posted'] for r in rows),
        'on_duty': sum(r['on_duty'] for r in rows),
        'vacant': sum(r['vacant'] for r in rows),
        'excess': sum(r['excess'] for r in rows),
    }
    editable = sel_unit is not None
    cur_map = svc.sanctioned_map(sel_unit['id']) if editable else {}
    own_posted = {r['designation_id']: r['posted'] for r in svc.strength([sel_unit['id']])} if editable else {}
    edit_rows = []
    if editable:
        for r in rows:
            edit_rows.append({
                'designation_id': r['designation_id'],
                'designation': r['designation'],
                'short': r['short'],
                'sanctioned': cur_map.get((sel_unit['id'], r['designation_id']), 0),
                'posted': own_posted.get(r['designation_id'], 0),
            })

    return render(request, 'core/sanctioned.html', {
        'active_nav': 'sanctioned',
        'scope': scope,
        'include_posts': include_posts,
        'ordered_groups': ordered_groups,
        'scope_title': scope_title,
        'scope_sub': scope_sub,
        'sel_unit': sel_unit,
        'editable': editable,
        'has_children': bool(ids and len(ids) > 1),
        'rows': rows,
        'totals': totals,
        'edit_rows': edit_rows,
    })


@require_perm('edit_sanctioned')
@require_http_methods(['POST'])
def sanctioned_save_view(request):
    svc = request.app_service
    try:
        uid = int(request.POST['unit_id'])
    except (KeyError, ValueError):
        messages.error(request, 'Select a single police station, post or office first.')
        return redirect('/sanctioned/')
    scope = request.POST.get('scope', str(uid))
    include_posts = request.POST.get('include_posts', '1')

    des = svc.designations()
    try:
        vals = {}
        for d in des:
            raw = request.POST.get(f'count_{d["id"]}')
            if raw is not None:
                v = int(raw or 0)
                if v < 0 or v > 999:
                    raise ValueError
                vals[d['id']] = v
    except ValueError:
        messages.error(request, 'Enter whole numbers (0–999).')
        return redirect(f'/sanctioned/?scope={scope}&include_posts={include_posts}')

    for did, val in vals.items():
        svc.set_sanctioned(uid, did, val)
    messages.success(request, 'Sanctioned strength updated.')
    return redirect(f'/sanctioned/?scope={scope}&include_posts={include_posts}')


@require_perm('edit_sanctioned')
def sanctioned_template_download(request):
    fname = f'Sanctioned_strength_template_{dt.date.today().isoformat()}.xlsx'
    data, _ = sanction_io.template_bytes(request.app_service, filename=fname)
    resp = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@require_perm('edit_sanctioned')
@require_http_methods(['GET', 'POST'])
def sanctioned_import_view(request):
    svc = request.app_service
    preview = None
    filename = ''
    if request.method == 'POST':
        action = request.POST.get('action', 'preview')
        if action == 'apply':
            pending = request.session.get('pending_sanction_import')
            if not pending:
                messages.error(request, 'No import preview found. Upload the file again.')
                return redirect('/sanctioned/import/')
            try:
                n, backup_name = sanction_io.apply_changes(svc, pending['result'], pending['filename'])
                request.session.pop('pending_sanction_import', None)
                messages.success(
                    request,
                    f'{n} sanctioned numbers saved. A safety backup was created first: {backup_name}.',
                )
                return redirect('/sanctioned/')
            except (ValueError, PermissionError) as e:
                messages.error(request, str(e))
                return redirect('/sanctioned/import/')

        f = request.FILES.get('file')
        if not f:
            messages.error(request, 'Please select an Excel (.xlsx) or CSV file.')
        else:
            filename = f.name
            try:
                preview = sanction_io.read_sanction_bytes(svc, f.read(), filename)
                for c in preview['changes']:
                    c['diff'] = c['new'] - c['old']
                request.session['pending_sanction_import'] = {'filename': filename, 'result': preview}
            except Exception as e:
                messages.error(request, f'Could not read the file: {e}')

    return render(request, 'core/sanctioned_import.html', {
        'active_nav': 'sanctioned',
        'preview': preview,
        'filename': filename,
    })


def staff_list_view(request):
    svc = request.app_service
    scope = request.GET.get('scope', 'ALL')
    include_posts = request.GET.get('include_posts', '1') != '0'
    show_out = request.GET.get('show_out', '0') == '1'
    units, by_id, ordered_groups = build_unit_tree(svc)
    ids, scope_title, scope_sub, sel_unit = resolve_scope(svc, scope, include_posts=include_posts)

    rows = svc.staff_list(ids, include_out=show_out)
    des = svc.designations()
    return render(request, 'core/staff_list.html', {
        'active_nav': 'staff',
        'scope': scope,
        'include_posts': include_posts,
        'show_out': show_out,
        'ordered_groups': ordered_groups,
        'scope_title': scope_title,
        'scope_sub': scope_sub,
        'sel_unit': sel_unit,
        'rows': rows,
        'designations': des,
        'all_units': sorted(units, key=lambda u: u['name']),
        'statuses': STATUSES,
        'today': dt.date.today().isoformat(),
    })


@require_perm('edit_staff', api=True)
@require_http_methods(['POST'])
def api_staff_save(request):
    svc = request.app_service
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST.dict()

    sid = data.get('id')
    sid = int(sid) if sid not in (None, '', 'null') else None
    fields = {
        'name': (data.get('name') or '').strip(),
        'name_ur': (data.get('name_ur') or '').strip(),
        'father_name': (data.get('father_name') or '').strip(),
        'designation_id': int(data['designation_id']) if data.get('designation_id') else None,
        'belt_no': (data.get('belt_no') or '').strip(),
        'personal_no': (data.get('personal_no') or '').strip(),
        'cnic': (data.get('cnic') or '').strip(),
        'phone': (data.get('phone') or '').strip(),
        'unit_id': int(data['unit_id']) if data.get('unit_id') else None,
        'posting_date': (data.get('posting_date') or '').strip(),
        'status': (data.get('status') or 'On duty').strip(),
        'duty': (data.get('duty') or '').strip(),
        'remarks': (data.get('remarks') or '').strip(),
    }
    errs, warns = svc.validate_staff(sid, fields)
    if errs:
        return JsonResponse({'ok': False, 'errors': errs, 'warnings': warns}, status=400)
    if warns and not data.get('confirm_warnings'):
        return JsonResponse({'ok': False, 'needs_confirm': True, 'warnings': warns}, status=200)
    if not fields['unit_id'] and not data.get('confirm_no_unit'):
        return JsonResponse({'ok': False, 'needs_no_unit_confirm': True, 'warnings': ['No unit is selected. Save without a posting?']}, status=200)
    new_id = svc.save_staff(sid, **fields)
    return JsonResponse({'ok': True, 'id': new_id, 'message': f'Saved {fields["name"]} (record {new_id}).'})


def api_staff_detail(request, sid):
    rec = request.app_service.staff_one(sid)
    if not rec:
        return JsonResponse({'error': 'Staff record not found.'}, status=404)
    return JsonResponse({'staff': rec, 'history': request.app_service.history(sid)})


@require_perm('edit_staff', api=True)
@require_http_methods(['POST'])
def api_staff_transfer(request, sid):
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST.dict()
    try:
        new_unit = int(data['unit_id'])
        date = (data.get('posting_date') or '').strip()
        request.app_service.transfer(sid, new_unit, date)
        return JsonResponse({'ok': True})
    except (KeyError, ValueError) as e:
        return JsonResponse({'error': str(e)}, status=400)


@require_perm('delete_staff', api=True)
@require_http_methods(['POST'])
def api_staff_delete(request, sid):
    request.app_service.delete_staff(sid)
    return JsonResponse({'ok': True})


def find_staff_view(request):
    svc = request.app_service
    text = request.GET.get('q', '').strip()
    des_id = request.GET.get('designation', '')
    status = request.GET.get('status', '')
    unit_id = request.GET.get('unit', '')

    did = int(des_id) if des_id.isdigit() else None
    uid = int(unit_id) if unit_id.isdigit() else None

    searched = any([text, did, status, uid])
    rows = svc.find(text=text, designation_id=did, status=status or None, unit_id=uid) if searched else []
    units = svc.units()
    return render(request, 'core/find_staff.html', {
        'active_nav': 'find',
        'q': text,
        'sel_des': did,
        'sel_status': status,
        'sel_unit': uid,
        'searched': searched,
        'rows': rows,
        'designations': svc.designations(),
        'statuses': STATUSES,
        'all_units': sorted(units, key=lambda u: u['name']),
    })


@require_perm('export_data')
def export_staff_csv_view(request):
    svc = request.app_service
    scope = request.GET.get('scope', '')
    include_posts = request.GET.get('include_posts', '1') != '0'
    show_out = request.GET.get('show_out', '1') == '1'
    q = request.GET.get('q', '').strip()
    des_id = request.GET.get('designation', '')
    status = request.GET.get('status', '')
    unit_id = request.GET.get('unit', '')

    if scope:
        ids, _, _, _ = resolve_scope(svc, scope, include_posts=include_posts)
        rows = svc.staff_list(ids, include_out=show_out, mask_personal=False)
    elif any([q, des_id, status, unit_id]):
        rows = svc.find(
            text=q,
            designation_id=int(des_id) if des_id.isdigit() else None,
            status=status or None,
            unit_id=int(unit_id) if unit_id.isdigit() else None,
            mask_personal=False,
        )
    else:
        rows = svc.staff_list(include_out=True, mask_personal=False)

    fname = f'Charsadda_staff_{dt.date.today().isoformat()}.csv'
    data = svc.export_staff_csv_bytes(rows, filename=fname)
    resp = HttpResponse(data, content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@require_perm('export_data')
def export_excel_view(request):
    fname = f'Charsadda_police_strength_{dt.date.today().isoformat()}.xlsx'
    data = request.app_service.export_excel_bytes(filename=fname)
    resp = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@require_perm('import_staff')
def staff_csv_template_view(request):
    content = (
        ','.join(STAFF_COLS) + '\n'
        + 'Example Name,Father Name,ASI,1234,P-5678,17301-1234567-1,03001234567,PS Tangi,2026-01-15,On duty,Moharrir,\n'
    ).encode('utf-8-sig')
    resp = HttpResponse(content, content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = 'attachment; filename="staff_import_template.csv"'
    return resp


@require_perm('import_staff')
@require_http_methods(['POST'])
def staff_csv_import_view(request):
    f = request.FILES.get('file')
    if not f:
        messages.error(request, 'Please select a CSV file to import.')
        return redirect(request.META.get('HTTP_REFERER') or '/staff/')
    try:
        added, errs = request.app_service.import_staff_csv_bytes(f.read(), filename=f.name)
        msg = f'{added} staff imported.'
        if errs:
            msg += f' ({len(errs)} rows skipped: ' + '; '.join(errs[:5]) + ('…' if len(errs) > 5 else '') + ')'
        messages.success(request, msg) if added else messages.warning(request, msg)
    except Exception as e:
        messages.error(request, f'CSV import failed: {e}')
    return redirect(request.META.get('HTTP_REFERER') or '/staff/')


def unit_details_view(request):
    svc = request.app_service
    scope = request.GET.get('scope', 'ALL')
    units, by_id, ordered_groups = build_unit_tree(svc)
    _, scope_title, scope_sub, sel_unit = resolve_scope(svc, scope, include_posts=True)

    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        if action == 'add':
            if not svc.can('edit_units'):
                messages.error(request, 'Only an administrator can add stations / posts / offices.')
                return redirect(f'/units/?scope={scope}')
            p_raw = request.POST.get('parent_id', '')
            try:
                new_id = svc.save_unit(
                    None,
                    name=request.POST.get('name', ''),
                    name_ur=request.POST.get('name_ur', ''),
                    kind=request.POST.get('kind', 'Office'),
                    parent_id=int(p_raw) if p_raw.isdigit() else None,
                    subdivision=request.POST.get('subdivision', ''),
                    lat=request.POST.get('lat', ''),
                    lon=request.POST.get('lon', ''),
                    phone=request.POST.get('phone', ''),
                    notes=request.POST.get('notes', ''),
                )
                messages.success(request, 'Unit added to register.')
                return redirect(f'/units/?scope={new_id}')
            except (ValueError, PermissionError) as e:
                messages.error(request, str(e))
                return redirect(f'/units/?scope={scope}')

        elif action == 'save' and sel_unit:
            if not svc.can('edit_units'):
                messages.error(request, 'Only an administrator can edit unit details.')
                return redirect(f'/units/?scope={sel_unit["id"]}')
            p_raw = request.POST.get('parent_id', '')
            try:
                svc.save_unit(
                    sel_unit['id'],
                    name=request.POST.get('name', ''),
                    name_ur=request.POST.get('name_ur', ''),
                    kind=request.POST.get('kind', sel_unit['kind']),
                    parent_id=int(p_raw) if p_raw.isdigit() else None,
                    subdivision=request.POST.get('subdivision', ''),
                    lat=request.POST.get('lat', ''),
                    lon=request.POST.get('lon', ''),
                    phone=request.POST.get('phone', ''),
                    notes=request.POST.get('notes', ''),
                )
                messages.success(request, 'Station details saved.')
            except (ValueError, PermissionError) as e:
                messages.error(request, str(e))
            return redirect(f'/units/?scope={sel_unit["id"]}')

        elif action == 'delete' and sel_unit:
            if not svc.can('edit_units'):
                messages.error(request, 'Only an administrator can delete units.')
                return redirect(f'/units/?scope={sel_unit["id"]}')
            try:
                svc.delete_unit(sel_unit['id'])
                messages.success(request, f'Deleted {sel_unit["name"]}.')
                return redirect('/units/')
            except (ValueError, PermissionError) as e:
                messages.error(request, str(e))
                return redirect(f'/units/?scope={sel_unit["id"]}')

    ps_list = sorted((u for u in units if u['kind'] == 'Police station'), key=lambda u: u['name'])
    subdivisions = sorted({u['subdivision'] for u in units if u['subdivision']})
    return render(request, 'core/unit_details.html', {
        'active_nav': 'units',
        'scope': scope,
        'ordered_groups': ordered_groups,
        'scope_title': scope_title,
        'scope_sub': scope_sub,
        'sel_unit': sel_unit,
        'unit_kinds': UNIT_KINDS,
        'ps_list': ps_list,
        'subdivisions': subdivisions,
    })

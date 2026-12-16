import json
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from core.decorators import require_perm
from core.services import areas, map_data, sat_tiles
from core.services.constants import NOT_COUNTED
from core.services.routing import fmt_minutes, get_road_network
from core.views.helpers import build_unit_tree


def _load_net_for_db(svc):
    try:
        speeds = json.loads(svc.get_setting('road_speeds') or '{}')
    except (ValueError, TypeError):
        speeds = {}
    return get_road_network(speeds=speeds)


def _route_metric(svc, override=None):
    if override in ('km', 'min'):
        return override
    return 'min' if svc.get_setting('route_metric') == 'min' else 'km'


def _unit_stats_map(svc, units):
    """Compute sanctioned, posted, on_duty, vacant, status, and rank breakdown for every unit."""
    des_list = svc.designations()
    from core.models import Sanctioned, Staff
    from django.db.models import Count, Sum

    s_by_ud = {(r['unit_id'], r['designation_id']): r['total'] or 0
               for r in Sanctioned.objects.values('unit_id', 'designation_id').annotate(total=Sum('count'))}
    p_by_ud = {(r['unit_id'], r['designation_id']): r['cnt']
               for r in Staff.objects.exclude(status__in=NOT_COUNTED).values('unit_id', 'designation_id').annotate(cnt=Count('id'))}
    o_by_ud = {(r['unit_id'], r['designation_id']): r['cnt']
               for r in Staff.objects.filter(status='On duty').values('unit_id', 'designation_id').annotate(cnt=Count('id'))}

    children_map = {}
    for u in units:
        if u['parent_id']:
            children_map.setdefault(u['parent_id'], []).append(u['id'])

    out = {}
    for u in units:
        uid = u['id']
        kids = children_map.get(uid, [])
        ids = [uid] + (kids if u['kind'] == 'Police station' else [])
        ranks = []
        tot_s = tot_p = tot_od = tot_v = 0
        for d in des_list:
            did = d['id']
            s = sum(s_by_ud.get((x, did), 0) for x in ids)
            p = sum(p_by_ud.get((x, did), 0) for x in ids)
            od = sum(o_by_ud.get((x, did), 0) for x in ids)
            v = max(0, s - p)
            ex = max(0, p - s)
            tot_s += s
            tot_p += p
            tot_od += od
            tot_v += v
            if s or p:
                ranks.append({
                    'short': d['short'], 'designation': d['name'],
                    'sanctioned': s, 'posted': p, 'on_duty': od, 'vacant': v, 'excess': ex,
                })
        if not tot_s:
            status = 'none'
        elif tot_v == 0:
            status = 'full'
        elif tot_v / tot_s <= 0.25:
            status = 'some'
        else:
            status = 'many'
        out[uid] = {
            'sanctioned': tot_s,
            'posted': tot_p,
            'on_duty': tot_od,
            'vacant': tot_v,
            'status': status,
            'child_count': len(kids),
            'ranks': ranks,
        }
    return out


def map_view(request):
    svc = request.app_service
    units, by_id, ordered_groups = build_unit_tree(svc)
    me = request.app_user['username'] if request.app_user else ''
    saved_base = svc.get_setting(f'map_base:{me}', 'map')
    if saved_base not in ('map', 'sat', 'hybrid'):
        saved_base = 'map'
    sat_src = sat_tiles.load_source(svc)
    sel_uid = request.GET.get('unit', '')
    return render(request, 'core/map.html', {
        'active_nav': 'map',
        'ordered_groups': ordered_groups,
        'saved_base': saved_base,
        'sat_source_json': json.dumps(sat_src),
        'route_metric': _route_metric(svc),
        'sel_uid': sel_uid,
        'ps_units': sorted((u for u in units if u['kind'] == 'Police station'), key=lambda u: u['name']),
    })


def api_map_state(request):
    svc = request.app_service
    units = svc.units()
    by_id = {u['id']: u for u in units}
    stats_map = _unit_stats_map(svc, units)

    unit_features = []
    for u in units:
        if u['lat'] is None or u['lon'] is None:
            continue
        par = by_id.get(u['parent_id'])
        st = stats_map[u['id']]
        unit_features.append({
            'id': u['id'],
            'name': u['name'],
            'name_ur': u['name_ur'],
            'kind': u['kind'],
            'parent_id': u['parent_id'],
            'parent_name': par['name'] if par else '',
            'subdivision': u['subdivision'],
            'lat': u['lat'],
            'lon': u['lon'],
            'sanctioned': st['sanctioned'],
            'posted': st['posted'],
            'on_duty': st['on_duty'],
            'vacant': st['vacant'],
            'status': st['status'],
            'child_count': st['child_count'],
            'ranks': st['ranks'],
        })

    dist_st = svc.strength()
    dist_s = sum(r['sanctioned'] for r in dist_st)
    dist_p = sum(r['posted'] for r in dist_st)
    dist_od = sum(r['on_duty'] for r in dist_st)
    dist_v = sum(r['vacant'] for r in dist_st)
    top_gaps = [
        {'short': r['short'], 'vacant': r['vacant']}
        for r in sorted((r for r in dist_st if r['vacant']), key=lambda r: -r['vacant'])[:3]
    ]
    glance = {
        'n_ps': sum(u['kind'] == 'Police station' for u in units),
        'n_pp': sum(u['kind'] in ('Police post', 'Check post') for u in units),
        'sanctioned': dist_s,
        'posted': dist_p,
        'on_duty': dist_od,
        'vacant': dist_v,
        'top_gaps': top_gaps,
    }

    area_rows = svc.areas()
    area_list = [
        {
            'unit_id': a['unit_id'],
            'name': a['name'],
            'source': a['source'],
            'imported_at': a['imported_at'],
            'imported_by': a['imported_by'],
            'geojson': json.loads(a['geojson']),
        }
        for a in area_rows
    ]

    sat_src = sat_tiles.load_source(svc)
    return JsonResponse({
        'units': unit_features,
        'glance': glance,
        'layers': map_data.LAYERS,
        'areas': area_list,
        'sat_source': sat_src,
        'route_metric': _route_metric(svc),
    })


def api_map_roads(request):
    """Return OpenStreetMap road polylines filtered by zoom level and optional bbox."""
    svc = request.app_service
    net = _load_net_for_db(svc)
    try:
        zoom = float(request.GET.get('z', '11'))
    except ValueError:
        zoom = 11.0
    bbox_raw = request.GET.get('bbox', '')
    bbox = None
    if bbox_raw:
        try:
            w, s, e, n = [float(x) for x in bbox_raw.split(',')]
            bbox = (w, s, e, n)
        except ValueError:
            bbox = None

    # Match desktop map_view.py ROAD_STYLE zmin thresholds mapped to Leaflet zoom levels
    # District fit in Leaflet is ~z=11. Each +1 Leaflet zoom doubles scale.
    if zoom < 12:
        allowed = {'motorway', 'trunk', 'primary', 'secondary'}
    elif zoom < 13:
        allowed = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary'}
    elif zoom < 14:
        allowed = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'track'}
    else:
        allowed = set(net.classes)

    by_class = {}
    for _, _, cls, _, pts, _ in net.edges:
        if cls not in allowed:
            continue
        if bbox:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) < bbox[0] or min(xs) > bbox[2] or max(ys) < bbox[1] or min(ys) > bbox[3]:
                continue
        by_class.setdefault(cls, []).append([[round(p[1], 5), round(p[0], 5)] for p in pts])

    return JsonResponse({
        'source': net.source,
        'release': net.release,
        'roads': by_class,
    })


@require_http_methods(['POST'])
def api_map_base(request):
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST
    base = data.get('base', 'map')
    if base not in ('map', 'sat', 'hybrid'):
        return JsonResponse({'error': 'Invalid base map choice.'}, status=400)
    me = request.app_user['username'] if request.app_user else ''
    request.app_service._put_setting(f'map_base:{me}', base)
    return JsonResponse({'ok': True, 'base': base})


def _resolve_endpoint(svc, val):
    """Accept 'pin:lat,lon' or a numeric unit_id."""
    if not val:
        return None
    if val.startswith('pin:'):
        parts = val[4:].split(',')
        lat, lon = float(parts[0]), float(parts[1])
        return (lon, lat), 'Map point'
    u = svc.unit(int(val))
    if not u or u['lat'] is None or u['lon'] is None:
        return None
    return (u['lon'], u['lat']), u['name']


def api_map_route(request):
    svc = request.app_service
    from_val = request.GET.get('from', '')
    to_val = request.GET.get('to', '')
    metric = _route_metric(svc, request.GET.get('metric'))
    compare = request.GET.get('compare') == '1'
    try:
        a = _resolve_endpoint(svc, from_val)
        b = _resolve_endpoint(svc, to_val)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Invalid start or destination coordinates.'}, status=400)
    if not a or not b:
        return JsonResponse({'error': 'Choose a starting station and a destination with coordinates.'}, status=400)
    if a[0] == b[0]:
        return JsonResponse({'error': 'Start and destination are the same – choose a different destination.'}, status=400)

    net = _load_net_for_db(svc)
    r = net.route(a[0], b[0], metric)
    resp = {
        'from_name': a[1],
        'to_name': b[1],
        'metric': metric,
        'points': [[p[1], p[0]] for p in r['points']],  # Leaflet uses [lat, lon]
        'total_km': round(r['total_km'], 2),
        'minutes': round(r['minutes'], 1),
        'minutes_text': fmt_minutes(r['minutes']),
        'straight_km': round(r['straight_km'], 2),
        'road_km': round(r['road_km'], 2),
        'access_km': round(r['access_km'], 2),
        'on_roads': r['on_roads'],
        'via': [n if n != n.lower() else n.title() for n in r['via'][:3]],
        'classes_km': {k: round(v, 2) for k, v in r['classes_km'].items()},
    }
    if compare:
        other_m = 'min' if metric == 'km' else 'km'
        r2 = net.route(a[0], b[0], other_m)
        resp['comparison'] = {
            'metric': other_m,
            'points': [[p[1], p[0]] for p in r2['points']],
            'total_km': round(r2['total_km'], 2),
            'minutes': round(r2['minutes'], 1),
            'minutes_text': fmt_minutes(r2['minutes']),
            'via': [n if n != n.lower() else n.title() for n in r2['via'][:3]],
        }
    return JsonResponse(resp)


def api_map_nearest(request):
    svc = request.app_service
    try:
        lat = float(request.GET['lat'])
        lon = float(request.GET['lon'])
    except (KeyError, ValueError):
        return JsonResponse({'error': 'Valid lat and lon are required.'}, status=400)

    show_posts = request.GET.get('show_posts', '1') != '0'
    metric = _route_metric(svc, request.GET.get('metric'))
    net = _load_net_for_db(svc)
    units = svc.units()
    by_id = {u['id']: u for u in units}
    ps = {u['id']: (u['lon'], u['lat']) for u in units if u['kind'] == 'Police station' and u['lat'] is not None}
    posts = {u['id']: (u['lon'], u['lat']) for u in units if u['kind'] in ('Police post', 'Check post') and u['lat'] is not None}

    p = (lon, lat)
    res_ps = net.nearest_places(p, ps, 5, metric='km')
    res_pp = net.nearest_places(p, posts, 3, metric='km') if (posts and show_posts) else []
    snap_km = net.nearest(p)['dist_km']

    area_list = areas.load(svc.areas())
    inside_uid = areas.unit_at(area_list, p)

    def fmt_list(lst):
        return [
            {
                'unit_id': r['key'],
                'name': by_id[r['key']]['name'],
                'kind': by_id[r['key']]['kind'],
                'km': round(r['km'], 2),
                'minutes': round(r['minutes'], 1),
                'minutes_text': fmt_minutes(r['minutes']),
                'straight_km': round(r['straight_km'], 2),
                'points': [[pt[1], pt[0]] for pt in r['route']['points']],
                'via': [n if n != n.lower() else n.title() for n in r['route']['via'][:3]],
            }
            for r in lst
        ]

    return JsonResponse({
        'lat': lat,
        'lon': lon,
        'snap_km': round(snap_km, 2),
        'inside_unit': {'id': inside_uid, 'name': by_id[inside_uid]['name']} if inside_uid and inside_uid in by_id else None,
        'police_stations': fmt_list(res_ps),
        'posts': fmt_list(res_pp),
    })


@require_perm('edit_areas', api=True)
@require_http_methods(['POST'])
def api_boundaries_preview(request):
    files = request.FILES.getlist('files')
    if not files:
        return JsonResponse({'error': 'Please choose one or more boundary files.'}, status=400)
    file_map = {f.name: f.read() for f in files}
    try:
        feats = areas.read_uploaded_files(file_map)
    except Exception as e:
        return JsonResponse({'error': f'Could not read the file: {e}'}, status=400)

    ps = sorted((u for u in request.app_service.units() if u['kind'] == 'Police station'), key=lambda u: u['name'])
    guess = areas.match_units(feats, ps)
    preview_items = []
    session_feats = []
    for i, (ft, gid) in enumerate(zip(feats, guess)):
        preview_items.append({
            'index': i,
            'file_name': ft['name'] or f'(area {i + 1}, no name)',
            'matched_unit_id': gid,
        })
        session_feats.append({'name': ft['name'], 'rings': ft['rings']})

    filename_label = ', '.join(f.name for f in files[:2])
    request.session['pending_boundaries'] = {'filename': filename_label, 'features': session_feats}
    return JsonResponse({
        'filename': filename_label,
        'items': preview_items,
        'police_stations': [{'id': u['id'], 'name': u['name']} for u in ps],
    })


@require_perm('edit_areas', api=True)
@require_http_methods(['POST'])
def api_boundaries_save(request):
    pending = request.session.get('pending_boundaries')
    if not pending:
        return JsonResponse({'error': 'No boundary preview found. Please upload the file again.'}, status=400)
    try:
        body = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

    source = (body.get('source') or '').strip()
    if not source:
        return JsonResponse({'error': 'Please record the source / authority of these boundaries.'}, status=400)
    assignments_list = body.get('assignments') or []
    feats = pending['features']
    chosen = {}
    for item in assignments_list:
        idx = int(item['index'])
        uid = item.get('unit_id')
        if not uid:
            continue
        uid = int(uid)
        ft = feats[idx]
        if uid in chosen:
            chosen[uid] = areas.to_geojson(areas._rings_from_geojson(chosen[uid]) + ft['rings'])
        else:
            chosen[uid] = areas.to_geojson(ft['rings'])

    if not chosen:
        return JsonResponse({'error': 'No area is linked to a police station.'}, status=400)

    request.app_service.save_areas(chosen, f'{source} ({pending["filename"]})')
    request.session.pop('pending_boundaries', None)
    return JsonResponse({'ok': True, 'count': len(chosen)})


@require_perm('edit_areas', api=True)
@require_http_methods(['POST'])
def api_boundaries_delete(request):
    n = len(request.app_service.areas())
    if not n:
        return JsonResponse({'ok': True, 'deleted': 0, 'message': 'No station boundaries have been imported.'})
    request.app_service.delete_areas()
    return JsonResponse({'ok': True, 'deleted': n})

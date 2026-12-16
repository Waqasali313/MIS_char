import json
from django.shortcuts import render

from core.views.helpers import build_unit_tree, resolve_scope


def dashboard_view(request):
    svc = request.app_service
    svc.ensure_daily_auto_backup_and_snapshot()
    scope = request.GET.get('scope', 'ALL')
    include_posts = request.GET.get('include_posts', '1') != '0'

    units, by_id, ordered_groups = build_unit_tree(svc)
    ids, scope_title, scope_sub, sel_unit = resolve_scope(svc, scope, include_posts=include_posts)

    st = svc.strength(ids)
    sanctioned_total = sum(r['sanctioned'] for r in st)
    posted_total = sum(r['posted'] for r in st)
    vacant_total = sum(r['vacant'] for r in st)
    on_duty_total = sum(r['on_duty'] for r in st)
    vacant_pct = round(vacant_total / sanctioned_total * 100) if sanctioned_total else 0

    trend = svc.trend(ids)
    months = svc.snapshot_months()
    prev = trend[-2] if len(trend) >= 2 else None
    change_val = (posted_total - prev[2]) if prev else None
    change_sub = f'posted strength vs {prev[0]}' if prev else 'needs two months of figures'
    snap_msg = (
        f'Monthly figures saved automatically • first month {months[0]} • last saved {svc.get_setting("last_snapshot")}'
        if months else 'Monthly figures are saved automatically from today'
    )

    # Police station vacancy bars (filtered by scope if subdivision/PS selected)
    ps_rows = []
    for u in units:
        if u['parent_id'] is None and u['kind'] == 'Police station':
            uids = [u['id']] + svc.children(u['id'])
            if ids is not None and u['id'] not in ids:
                continue
            stt = svc.strength(uids)
            ps_rows.append({
                'name': u['name'].replace('PS ', ''),
                'vacant': sum(r['vacant'] for r in stt),
                'sanctioned': sum(r['sanctioned'] for r in stt),
                'posted': sum(r['posted'] for r in stt),
            })
    ps_rows.sort(key=lambda x: (-x['vacant'], x['name']))

    rank_rows = sorted(
        (
            {'short': r['short'], 'vacant': r['vacant'], 'sanctioned': r['sanctioned'], 'posted': r['posted']}
            for r in st if r['sanctioned'] or r['posted']
        ),
        key=lambda x: -x['vacant'],
    )

    trend_table = [
        {'month': m, 'sanctioned': ss, 'posted': pp, 'vacant': max(0, (ss or 0) - (pp or 0))}
        for m, ss, pp, _ in reversed(trend)
    ]

    return render(request, 'core/dashboard.html', {
        'active_nav': 'dashboard',
        'scope': scope,
        'include_posts': include_posts,
        'ordered_groups': ordered_groups,
        'scope_title': scope_title,
        'scope_sub': scope_sub,
        'sel_unit': sel_unit,
        'sanctioned_total': sanctioned_total,
        'posted_total': posted_total,
        'vacant_total': vacant_total,
        'on_duty_total': on_duty_total,
        'vacant_pct': vacant_pct,
        'change_val': change_val,
        'change_sub': change_sub,
        'snap_msg': snap_msg,
        'trend_json': json.dumps([{'month': m, 'sanctioned': ss, 'posted': pp, 'on_duty': od} for m, ss, pp, od in trend]),
        'ps_bars_json': json.dumps(ps_rows),
        'rank_bars_json': json.dumps(rank_rows),
        'trend_table': trend_table,
    })


def district_overview_view(request):
    svc = request.app_service
    des = svc.designations()
    matrix = svc.vacancy_matrix()
    tot_s = [0] * len(des)
    tot_p = [0] * len(des)
    rows = []
    for m in matrix:
        cells = []
        for j, r in enumerate(m['strength']):
            tot_s[j] += r['sanctioned']
            tot_p[j] += r['posted']
            cells.append({
                'text': f'{r["posted"]}/{r["sanctioned"]}' if (r['sanctioned'] or r['posted']) else '–',
                'vacant': r['vacant'] > 0,
            })
        rows.append({
            'unit_id': m['unit_id'],
            'unit': m['unit'],
            'subdivision': m['subdivision'],
            'cells': cells,
            'sanctioned': m['sanctioned'],
            'posted': m['posted'],
            'vacant': m['vacant'],
        })
    totals = {
        'cells': [f'{p}/{s}' for p, s in zip(tot_p, tot_s)],
        'sanctioned': sum(tot_s),
        'posted': sum(tot_p),
        'vacant': sum(max(0, s - p) for s, p in zip(tot_s, tot_p)),
    }
    return render(request, 'core/overview.html', {
        'active_nav': 'overview',
        'designations': des,
        'rows': rows,
        'totals': totals,
    })

from core.services.constants import NOT_COUNTED


def group_of_unit(u):
    if u['kind'] == 'Headquarters':
        return 'Headquarters'
    return u['subdivision'] or ('Offices' if u['kind'] == 'Office' else 'Sub-division not stated')


def build_unit_tree(svc):
    units = svc.units()
    by_id = {u['id']: u for u in units}
    top = [u for u in units if u['parent_id'] is None]
    groups = {}
    for u in top:
        groups.setdefault(group_of_unit(u), []).append(u)

    ordered_groups = []
    for sd in sorted(groups, key=lambda s: (s != 'Headquarters', s in ('Offices', 'Sub-division not stated'), s)):
        label = f'{sd} sub-division' if sd not in ('Headquarters', 'Offices', 'Sub-division not stated') else sd
        members = []
        for u in sorted(groups[sd], key=lambda x: x['name']):
            kids = sorted((c for c in units if c['parent_id'] == u['id']), key=lambda x: x['name'])
            members.append({'unit': u, 'children': kids})
        ordered_groups.append({'key': f'sd:{sd}', 'sd': sd, 'label': label, 'members': members})
    return units, by_id, ordered_groups


def resolve_scope(svc, scope_param, include_posts=True):
    """Resolve scope ('ALL', 'sd:<name>', or '<unit_id>') -> (unit_ids_or_None, scope_title, scope_sub, selected_unit_dict_or_None)."""
    units, by_id, _ = build_unit_tree(svc)
    scope = (scope_param or 'ALL').strip()

    if scope == 'ALL' or not scope:
        return None, 'District Charsadda – all police stations, posts and offices', f'{len(units)} units in the register', None

    if scope.startswith('sd:'):
        sd = scope[3:]
        top = [u['id'] for u in units if u['parent_id'] is None and group_of_unit(u) == sd]
        ids = list(top)
        for t in top:
            ids.extend(svc.children(t))
        return ids, f'{sd} sub-division', f'{len(ids)} units (police stations with their posts)', None

    try:
        uid = int(scope)
    except ValueError:
        return None, 'District Charsadda – all police stations, posts and offices', f'{len(units)} units in the register', None

    u = by_id.get(uid)
    if not u:
        return None, 'District Charsadda – all police stations, posts and offices', f'{len(units)} units in the register', None

    kids = svc.children(uid)
    ids = [uid] + (kids if include_posts else [])
    par = by_id.get(u['parent_id'])
    sub_parts = [
        u['kind'],
        f'Sub-division: {u["subdivision"]}' if u['subdivision'] else '',
        f'Under {par["name"]}' if par else '',
        (f'{len(kids)} PP/CP ' + ('included' if include_posts else 'not included')) if kids else '',
        f'{u["lat"]:.5f}, {u["lon"]:.5f}' if u['lat'] is not None else 'no coordinates',
    ]
    return ids, u['name'], ' • '.join(x for x in sub_parts if x), u

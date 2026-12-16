"""Official police-station boundaries: reading GeoJSON / KML / KMZ / shapefile (.shp or zipped), matching each
area to a police station by name, and point-in-area lookup. Pure Python, no extra libraries.
"""
import io
import json
import math
import os
import re
import struct
import zipfile
import xml.etree.ElementTree as ET

NAME_KEYS = ('ps', 'ps_name', 'police_station', 'policestation', 'station', 'thana', 'name', 'ps_names', 'pname', 'title')


def utm_to_ll(e, n, zone, north=True):
    """Inverse UTM (WGS84) - accurate to well under 1 m."""
    a = 6378137.0
    f = 1 / 298.257223563
    k0 = 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    x = e - 500000.0
    y = n if north else n - 10000000.0
    m = y / k0
    mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = (
        mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
        + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
        + (151 * e1 ** 3 / 96) * math.sin(6 * mu)
        + (1097 * e1 ** 4 / 512) * math.sin(8 * mu)
    )
    c1 = ep2 * math.cos(p1) ** 2
    t1 = math.tan(p1) ** 2
    n1 = a / math.sqrt(1 - e2 * math.sin(p1) ** 2)
    r1 = a * (1 - e2) / (1 - e2 * math.sin(p1) ** 2) ** 1.5
    d = x / (n1 * k0)
    lat = p1 - (n1 * math.tan(p1) / r1) * (
        d ** 2 / 2
        - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720
    )
    lon = (
        d - (1 + 2 * t1 + c1) * d ** 3 / 6
        + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120
    ) / math.cos(p1)
    return math.degrees(lon) + (zone - 1) * 6 - 180 + 3, math.degrees(lat)


def _detect_crs(prj_text, sample):
    t = (prj_text or '').upper()
    m = re.search(r'UTM[_ ]ZONE[_ ](\d+)([NS]?)', t)
    if m:
        z = int(m.group(1))
        north = m.group(2) != 'S'
        return lambda x, y: utm_to_ll(x, y, z, north)
    if sample and all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in sample):
        return lambda x, y: (x, y)
    if sample and all(100000 < x < 900000 and 3_000_000 < y < 4_500_000 for x, y in sample):
        for z in (42, 43):
            lon, lat = utm_to_ll(*sample[0], z)
            if 71.0 < lon < 72.5 and 33.5 < lat < 34.8:
                return lambda x, y, z=z: utm_to_ll(x, y, z)
    raise ValueError(
        'The coordinate system of this file is not recognised. Save it as WGS84 (longitude / latitude) '
        'or UTM zone 42N / 43N and try again.'
    )


def _norm(s):
    s = (s or '').lower()
    s = re.sub(r'\b(police\s*station|p\.?s\.?|thana|area|boundary|jurisdiction)\b', ' ', s)
    return re.sub(r'[^a-z0-9]', '', s)


def _rings_from_geojson(g):
    if not g:
        return []
    if g['type'] == 'Polygon':
        return [list(map(tuple, r)) for r in g['coordinates'][:1]]
    if g['type'] == 'MultiPolygon':
        return [list(map(tuple, p[0])) for p in g['coordinates']]
    return []


def read_geojson(text):
    d = json.loads(text)
    feats = d['features'] if d.get('type') == 'FeatureCollection' else [d] if d.get('type') == 'Feature' else []
    out = [(f.get('properties') or {}, _rings_from_geojson(f.get('geometry'))) for f in feats]
    crs = json.dumps(d.get('crs') or '')
    return out, crs


def read_kml(data):
    root = ET.fromstring(data)
    ns = ''
    if root.tag.startswith('{'):
        ns = root.tag.split('}')[0] + '}'
    out = []
    for pm in root.iter(ns + 'Placemark'):
        props = {}
        nm = pm.find(ns + 'name')
        if nm is not None and nm.text:
            props['name'] = nm.text.strip()
        for sd in pm.iter(ns + 'SimpleData'):
            props[sd.get('name', '')] = (sd.text or '').strip()
        for d in pm.iter(ns + 'Data'):
            v = d.find(ns + 'value')
            props[d.get('name', '')] = (v.text or '').strip() if v is not None else ''
        rings = []
        for poly in pm.iter(ns + 'Polygon'):
            ob = poly.find(f'{ns}outerBoundaryIs/{ns}LinearRing/{ns}coordinates')
            if ob is not None and ob.text:
                pts = [tuple(map(float, c.split(',')[:2])) for c in ob.text.split()]
                rings.append(pts)
        if rings:
            out.append((props, rings))
    return out, 'WGS84'


def _signed_area(r):
    return sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1)) / 2


def read_shapefile(shp, dbf, prj=''):
    feats = []
    pos = 100
    while pos + 8 <= len(shp):
        _, length = struct.unpack('>2i', shp[pos:pos + 8])
        pos += 8
        rec = shp[pos:pos + length * 2]
        pos += length * 2
        st = struct.unpack('<i', rec[:4])[0]
        if st == 0:
            feats.append([])
            continue
        if st not in (5, 15, 25):
            raise ValueError('The shapefile does not contain polygons (areas).')
        nparts, npts = struct.unpack('<2i', rec[36:44])
        parts = list(struct.unpack(f'<{nparts}i', rec[44:44 + 4 * nparts])) + [npts]
        o = 44 + 4 * nparts
        xy = struct.unpack(f'<{2 * npts}d', rec[o:o + 16 * npts])
        pts = list(zip(xy[0::2], xy[1::2]))
        rings = [pts[parts[i]:parts[i + 1]] for i in range(nparts)]
        outer = [r for r in rings if _signed_area(r) < 0] or rings
        feats.append(outer)
    nrec, hlen, rlen = struct.unpack('<xxxxIHH', dbf[:12])
    fields = []
    p = 32
    while dbf[p] != 0x0D:
        name = dbf[p:p + 11].split(b'\0')[0].decode('latin-1')
        flen = dbf[p + 16]
        fields.append((name, flen))
        p += 32
    props = []
    for i in range(nrec):
        r = dbf[hlen + i * rlen: hlen + (i + 1) * rlen]
        o = 1
        d = {}
        for name, flen in fields:
            raw = r[o:o + flen]
            o += flen
            try:
                d[name] = raw.decode('utf-8').strip()
            except UnicodeDecodeError:
                d[name] = raw.decode('latin-1').strip()
        props.append(d)
    return list(zip(props, feats)), prj


def _finalize_features(feats, prj):
    feats = [(p, r) for p, r in feats if r]
    if not feats:
        raise ValueError('No areas (polygons) were found in the file.')
    sample = [feats[0][1][0][0], feats[-1][1][0][-1]]
    to_ll = _detect_crs(prj, sample)
    out = []
    for props, rings in feats:
        ll = [[tuple(round(v, 6) for v in to_ll(x, y)) for x, y in r] for r in rings]
        out.append(dict(props=props, rings=ll, name=_feature_name(props)))
    lons = [p[0] for f in out for r in f['rings'] for p in r]
    lats = [p[1] for f in out for r in f['rings'] for p in r]
    if not (70.8 < min(lons) and max(lons) < 72.7 and 33.6 < min(lats) and max(lats) < 34.9):
        raise ValueError(
            'The areas in this file are not in the Charsadda area (after coordinate conversion). '
            'Check that the right file and coordinate system were used.'
        )
    return out


def read_uploaded_files(file_map):
    """Read boundary file(s) from {filename: bytes} uploaded from browser."""
    low = {k.lower(): (k, v) for k, v in file_map.items()}
    if not low:
        raise ValueError('No boundary file uploaded.')
    shp_entry = next((v for k, v in low.items() if k.endswith('.shp')), None)
    if shp_entry:
        shp_name, shp_bytes = shp_entry
        base = shp_name[:-4].lower()
        dbf_bytes = next((v[1] for k, v in low.items() if k == base + '.dbf' or k.endswith('.dbf')), None)
        if dbf_bytes is None:
            raise ValueError('When uploading a .shp file, please also select its .dbf file (or upload a .zip containing .shp, .dbf, .prj).')
        prj_bytes = next((v[1] for k, v in low.items() if k == base + '.prj' or k.endswith('.prj')), b'')
        feats, prj = read_shapefile(shp_bytes, dbf_bytes, prj_bytes.decode('latin-1'))
        return _finalize_features(feats, prj)

    name, data = next(iter(file_map.items()))
    ext = os.path.splitext(name)[1].lower()
    prj = ''
    if ext in ('.geojson', '.json'):
        feats, prj = read_geojson(data.decode('utf-8-sig'))
    elif ext == '.kml':
        feats, prj = read_kml(data)
    elif ext == '.kmz':
        z = zipfile.ZipFile(io.BytesIO(data))
        kml = next(n for n in z.namelist() if n.lower().endswith('.kml'))
        feats, prj = read_kml(z.read(kml))
    elif ext == '.zip':
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        shp = next((n for n in names if n.lower().endswith('.shp')), None)
        if shp:
            base = shp[:-4]
            get = lambda e: next((z.read(n) for n in names if n.lower() == (base + e).lower()), None)
            if get('.dbf') is None:
                raise ValueError('The zip file has a .shp but no .dbf file.')
            feats, prj = read_shapefile(z.read(shp), get('.dbf'), (get('.prj') or b'').decode('latin-1'))
        else:
            g = next((n for n in names if n.lower().endswith(('.geojson', '.json', '.kml'))), None)
            if not g:
                raise ValueError('The zip file contains no shapefile, GeoJSON or KML.')
            feats, prj = read_kml(z.read(g)) if g.lower().endswith('.kml') else read_geojson(z.read(g).decode('utf-8-sig'))
    else:
        raise ValueError('Use a GeoJSON (.geojson/.json), KML/KMZ, shapefile (.shp + .dbf) or zipped shapefile (.zip).')
    return _finalize_features(feats, prj)


def read_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == '.shp':
        base = path[:-4]
        files = {os.path.basename(path): open(path, 'rb').read()}
        for e in ('.dbf', '.prj'):
            for cand in (base + e, base + e.upper()):
                if os.path.exists(cand):
                    files[os.path.basename(cand)] = open(cand, 'rb').read()
                    break
        return read_uploaded_files(files)
    with open(path, 'rb') as fh:
        return read_uploaded_files({os.path.basename(path): fh.read()})


def _feature_name(props):
    low = {k.lower(): v for k, v in props.items()}
    for k in NAME_KEYS:
        if low.get(k):
            return str(low[k])
    return next((str(v) for v in props.values() if isinstance(v, str) and v.strip()), '')


def match_units(features, units):
    by = {_norm(u['name']): u['id'] for u in units}
    out = []
    for f in features:
        n = _norm(f['name'])
        uid = by.get(n)
        if uid is None and n:
            cands = [i for k, i in by.items() if k and (k in n or n in k)]
            uid = cands[0] if len(cands) == 1 else None
        out.append(uid)
    return out


def to_geojson(rings):
    return {'type': 'MultiPolygon', 'coordinates': [[[list(p) for p in r]] for r in rings]}


def load(area_rows):
    out = []
    for r in area_rows:
        g = json.loads(r['geojson'])
        rings = _rings_from_geojson(g)
        if not rings:
            continue
        big = max(rings, key=lambda q: abs(_signed_area(q)))
        out.append(dict(
            unit_id=r['unit_id'],
            rings=rings,
            label_pt=_centroid(big),
            source=r['source'],
            bbox=(
                min(p[0] for q in rings for p in q),
                min(p[1] for q in rings for p in q),
                max(p[0] for q in rings for p in q),
                max(p[1] for q in rings for p in q),
            ),
        ))
    return out


def _centroid(r):
    a = _signed_area(r)
    if abs(a) < 1e-12:
        return r[0]
    cx = sum((r[i][0] + r[i + 1][0]) * (r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1]) for i in range(len(r) - 1)) / (6 * a)
    cy = sum((r[i][1] + r[i + 1][1]) * (r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1]) for i in range(len(r) - 1)) / (6 * a)
    return cx, cy


def point_in_ring(p, r):
    x, y = p
    inside = False
    for i in range(len(r)):
        (x1, y1), (x2, y2) = r[i - 1], r[i]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def unit_at(area_list, p):
    for a in area_list or []:
        x0, y0, x1, y1 = a['bbox']
        if x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and any(point_in_ring(p, r) for r in a['rings']):
            return a['unit_id']
    return None

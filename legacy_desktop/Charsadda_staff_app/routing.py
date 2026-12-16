"""Road routing, travel time and nearest-station search (pure Python, no dependencies).

Road network: roads_data.py - Overture Maps transportation theme, derived from OpenStreetMap
((c) OpenStreetMap contributors, ODbL 1.0). Each road piece runs between two junctions, so the network
topology comes from the source data (no guessing where roads meet). Footways, paths and railways are left out.

A place that is not on a road (a police station building, a clicked incident spot) is joined to the nearest
point on the main connected road network by a short straight 'access' leg, which is counted in the distance
and driven at ACCESS_KMH. Motorway pieces are never used for that join, so a route only enters the
M-1 at its interchanges, as in reality.

Limits: one-way streets and turn restrictions are not modelled; travel time uses an assumed average speed per
road class (editable in the app), not live traffic.
"""
import base64
import heapq
import json
import math
import zlib

DEFAULT_KMH = {'motorway': 100, 'trunk': 60, 'primary': 50, 'secondary': 40, 'tertiary': 35, 'unclassified': 30,
               'residential': 20, 'living_street': 15, 'service': 15, 'track': 15, 'unknown': 20}
CLASS_TEXT = {'motorway': 'Motorway', 'trunk': 'National highway / trunk road', 'primary': 'Primary road',
              'secondary': 'Secondary road', 'tertiary': 'Tertiary road', 'unclassified': 'Minor road',
              'residential': 'Village / town street', 'living_street': 'Living street', 'service': 'Service road',
              'track': 'Track (kacha road)', 'unknown': 'Other road'}
ACCESS_KMH = 15
MAJOR = ('motorway', 'trunk', 'primary', 'secondary', 'tertiary')
CELL = 0.01      # spatial index cell, degrees (~1 km)


def km(a, b):
    """Distance in km between two (lon, lat) points (equirectangular - accurate to <0.1 % at this scale)."""
    lat = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0] - b[0]) * 111.32 * math.cos(lat), (a[1] - b[1]) * 110.95)


def path_km(pts):
    return sum(km(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


_KX = 111.32 * math.cos(math.radians(34.2))


def _project(p, a, b):
    """Closest point to p on segment ab: (point, t, distance_km)."""
    px, py = p[0] * _KX, p[1] * 110.95; ax, ay = a[0] * _KX, a[1] * 110.95; bx, by = b[0] * _KX, b[1] * 110.95
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    qx, qy = ax + t * dx, ay + t * dy
    return (qx / _KX, qy / 110.95), t, math.hypot(px - qx, py - qy)


def fmt_minutes(m):
    m = int(round(m))
    return f'{m} min' if m < 60 else f'{m // 60} h {m % 60:02d} min'


class RoadNetwork:
    def __init__(self, speeds=None):
        import roads_data
        d = json.loads(zlib.decompress(base64.b85decode(''.join(roads_data.BLOB))))
        self.release = d['release']; self.source = d['source']
        self.classes = d['classes']; self.names = d['names']
        self.nodes = [(x / 1e5, y / 1e5) for x, y in d['nodes']]
        self.edges = []                  # (n0, n1, class, name_index, coords list, length_km)
        self.adj = [[] for _ in self.nodes]
        for n0, n1, c, ni, link, mid in d['edges']:
            pts = [self.nodes[n0]] + [(mid[i] / 1e5, mid[i + 1] / 1e5) for i in range(0, len(mid), 2)] + [self.nodes[n1]]
            L = path_km(pts)
            e = len(self.edges)
            self.edges.append((n0, n1, self.classes[c], ni, pts, L))
            self.adj[n0].append((n1, e)); self.adj[n1].append((n0, e))
        self.set_speeds(speeds)
        self._main_component()
        self._index()

    # ------------------------------------------------------------------ set-up
    def set_speeds(self, speeds=None):
        self.kmh = dict(DEFAULT_KMH)
        for k, v in (speeds or {}).items():
            try:
                if k in self.kmh and float(v) > 0:
                    self.kmh[k] = float(v)
            except (TypeError, ValueError):
                pass
        self.minutes = [L / self.kmh[c] * 60 for (_, _, c, _, _, L) in self.edges]

    def _main_component(self):
        comp = [-1] * len(self.nodes); sizes = []
        for s in range(len(self.nodes)):
            if comp[s] >= 0:
                continue
            k = len(sizes); comp[s] = k; stack = [s]; n = 0
            while stack:
                v = stack.pop(); n += 1
                for w, _ in self.adj[v]:
                    if comp[w] < 0:
                        comp[w] = k; stack.append(w)
            sizes.append(n)
        main = max(range(len(sizes)), key=sizes.__getitem__)
        self.in_main = [c == main for c in comp]
        self.main_share = sizes[main] / len(self.nodes)

    def _index(self):
        """Grid of (edge, segment index) for fast nearest-road search; motorways and stray pieces excluded."""
        self.grid = {}
        for e, (n0, n1, c, _, pts, _) in enumerate(self.edges):
            if c == 'motorway' or not self.in_main[n0]:
                continue
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                for gx in range(int(min(a[0], b[0]) // CELL), int(max(a[0], b[0]) // CELL) + 1):
                    for gy in range(int(min(a[1], b[1]) // CELL), int(max(a[1], b[1]) // CELL) + 1):
                        self.grid.setdefault((gx, gy), []).append((e, i))

    # ------------------------------------------------------------------ queries
    def nearest(self, p):
        """Nearest point on the drivable network: dict(point, dist_km, edge, seg, along_km, edge_km)."""
        gx, gy = int(p[0] // CELL), int(p[1] // CELL)
        best = None
        for ring in range(0, 40):
            cand = [(gx + dx, gy + dy) for dx in range(-ring, ring + 1) for dy in range(-ring, ring + 1)
                    if max(abs(dx), abs(dy)) == ring]
            for cell in cand:
                for e, i in self.grid.get(cell, ()):
                    pts = self.edges[e][4]
                    q, t, dist = _project(p, pts[i], pts[i + 1])
                    if best is None or dist < best[0]:
                        best = (dist, q, e, i, t)
            if best and best[0] < ring * CELL * 92:       # nothing in further rings can be closer
                break
        dist, q, e, i, t = best
        pts = self.edges[e][4]
        along = path_km(pts[:i + 1]) + km(pts[i], q)
        return dict(point=q, dist_km=dist, edge=e, seg=i, along_km=along, edge_km=self.edges[e][5])

    def _w(self, e, metric):
        return self.edges[e][5] if metric == 'km' else self.minutes[e]

    def _part(self, e, frac_km, metric):
        """Cost of driving frac_km along edge e."""
        L = self.edges[e][5]
        return frac_km if metric == 'km' else (frac_km / self.kmh[self.edges[e][2]] * 60 if L else 0)

    def _sources(self, snap, metric):
        e = snap['edge']; n0, n1 = self.edges[e][0], self.edges[e][1]
        return {n0: self._part(e, snap['along_km'], metric), n1: self._part(e, snap['edge_km'] - snap['along_km'], metric)}

    def _dijkstra(self, src, metric, targets=None):
        dist = dict(src); prev = {}
        pq = [(d, n) for n, d in src.items()]; heapq.heapify(pq)
        left = set(targets) if targets else None
        while pq:
            d, n = heapq.heappop(pq)
            if d > dist.get(n, math.inf):
                continue
            if left is not None:
                left.discard(n)
                if not left:
                    break
            for m, e in self.adj[n]:
                nd = d + self._w(e, metric)
                if nd < dist.get(m, math.inf):
                    dist[m] = nd; prev[m] = (n, e); heapq.heappush(pq, (nd, m))
        return dist, prev

    def _path_points(self, prev, start_node, end_node, s_snap):
        """Polyline and edge list from the start snap to end_node."""
        seq = []; n = end_node
        while n in prev:
            p, e = prev[n]; seq.append((p, n, e)); n = p
        seq.reverse()
        pts = []; used = []
        for a, b, e in seq:
            ep = self.edges[e][4]
            pts += ep if self.edges[e][0] == a else ep[::-1]
            used.append(e)
        return pts, used, n

    def _snap_piece(self, snap, to_node):
        """Points along the snapped edge from the snap point to one of its end nodes."""
        e = snap['edge']; pts = self.edges[e][4]; i = snap['seg']
        if to_node == self.edges[e][0]:
            return [snap['point']] + pts[:i + 1][::-1]
        return [snap['point']] + pts[i + 1:]

    def route(self, start, end, metric='km'):
        """Route between two (lon, lat) points. metric 'km' = shortest, 'min' = fastest.
        Returns dict(points, total_km, minutes, straight_km, road_km, access_km, on_roads, via, classes_km)."""
        straight = km(start, end)
        s, t = self.nearest(start), self.nearest(end)
        cand = []
        if s['edge'] == t['edge']:                       # both on the same road piece: drive along it
            e = s['edge']; pts = self.edges[e][4]
            a, b = (s, t) if s['along_km'] <= t['along_km'] else (t, s)
            seq = [a['point']] + pts[a['seg'] + 1:b['seg'] + 1] + [b['point']]
            if a is t:
                seq = seq[::-1]
            cand.append([(seq, e)])
        dst = self._sources(t, metric)
        dist, prev = self._dijkstra(self._sources(s, metric), metric, targets=dst.keys())
        best = min(((dist.get(n, math.inf) + c, n) for n, c in dst.items()), default=(math.inf, None))
        if best[1] is not None and best[0] < math.inf:
            seq = []; n = best[1]
            while n in prev:
                p, e = prev[n]; seq.append((p, e)); n = p
            seq.reverse()
            pieces = [(self._snap_piece(s, n), s['edge'])]
            for a, e in seq:
                ep = self.edges[e][4]
                pieces.append((ep if self.edges[e][0] == a else ep[::-1], e))
            pieces.append((self._snap_piece(t, best[1])[::-1], t['edge']))
            cand.append(pieces)
        if not cand:
            return dict(points=[start, end], total_km=straight, minutes=straight / ACCESS_KMH * 60, straight_km=straight,
                        road_km=0.0, access_km=straight, on_roads=False, via=[], classes_km={})
        results = [self._result(start, end, pc, s['dist_km'], t['dist_km'], straight) for pc in cand]
        return min(results, key=lambda r: r['total_km'] if metric == 'km' else r['minutes'])

    def _result(self, start, end, pieces, a1, a2, straight):
        pts = [start]; classes = {}; via = []
        minutes = (a1 + a2) / ACCESS_KMH * 60
        road = 0.0
        for seq, e in pieces:
            L = path_km(seq)
            if L <= 0:
                continue
            c = self.edges[e][2]
            classes[c] = classes.get(c, 0.0) + L; minutes += L / self.kmh[c] * 60; road += L
            nm = self.names[self.edges[e][3]]
            if nm:
                if via and via[-1][0] == nm:
                    via[-1][1] += L
                else:
                    via.append([nm, L])
            pts += seq
        pts.append(end)
        clean = [pts[0]]
        for p in pts[1:]:
            if km(p, clean[-1]) > 1e-5:
                clean.append(p)
        if len(clean) == 1:
            clean.append(end)
        main = []
        for nm, L in via:
            if L >= 1.0 and nm not in main:
                main.append(nm)
        return dict(points=clean, total_km=path_km(clean), minutes=minutes, straight_km=straight, road_km=road,
                    access_km=a1 + a2, on_roads=True, via=main, classes_km=classes)

    def from_point(self, p, metric='km'):
        """Single-source search from p. Returns a function cost_to(point) -> (cost, snap distance) for any place."""
        s = self.nearest(p)
        dist, _ = self._dijkstra(self._sources(s, metric), metric)

        def cost_to(q):
            t = self.nearest(q)
            c = min(dist.get(n, math.inf) + v for n, v in self._sources(t, metric).items())
            acc = s['dist_km'] + t['dist_km']
            return c + (acc if metric == 'km' else acc / ACCESS_KMH * 60), t
        return cost_to

    def nearest_places(self, p, places, n=5):
        """places: {key: (lon, lat)}. Returns up to n of dict(key, km, minutes, straight_km) sorted by road km."""
        f_km = self.from_point(p, 'km')
        out = []
        for k, q in places.items():
            out.append((f_km(q)[0], k, q))
        out.sort()
        res = []
        for d, k, q in out[:n]:
            r = self.route(p, q, 'km')
            res.append(dict(key=k, km=r['total_km'], minutes=r['minutes'], straight_km=r['straight_km'], route=r))
        return res

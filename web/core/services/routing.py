"""Road routing, travel time and nearest-station search (pure Python, no external dependencies)."""
import base64
import heapq
import json
import math
import threading
import zlib

DEFAULT_KMH = {
    'motorway': 100, 'trunk': 60, 'primary': 50, 'secondary': 40, 'tertiary': 35,
    'unclassified': 30, 'residential': 20, 'living_street': 15, 'service': 15,
    'track': 15, 'unknown': 20,
}
CLASS_TEXT = {
    'motorway': 'Motorway',
    'trunk': 'National highway / trunk road',
    'primary': 'Primary road',
    'secondary': 'Secondary road',
    'tertiary': 'Tertiary road',
    'unclassified': 'Minor road',
    'residential': 'Village / town street',
    'living_street': 'Living street',
    'service': 'Service road',
    'track': 'Track (kacha road)',
    'unknown': 'Other road',
}
ACCESS_KMH = 15
MAJOR = ('motorway', 'trunk', 'primary', 'secondary', 'tertiary')
CELL = 0.01


def km(a, b):
    """Distance in km between two (lon, lat) points."""
    lat = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0] - b[0]) * 111.32 * math.cos(lat), (a[1] - b[1]) * 110.95)


def path_km(pts):
    return sum(km(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


_KX = 111.32 * math.cos(math.radians(34.2))


def _project(p, a, b):
    """Closest point to p on segment ab: (point, t, distance_km)."""
    px, py = p[0] * _KX, p[1] * 110.95
    ax, ay = a[0] * _KX, a[1] * 110.95
    bx, by = b[0] * _KX, b[1] * 110.95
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
        from core.services import roads_data
        d = json.loads(zlib.decompress(base64.b85decode(''.join(roads_data.BLOB))))
        self.release = d['release']
        self.source = d['source']
        self.classes = d['classes']
        self.names = d['names']
        self.nodes = [(x / 1e5, y / 1e5) for x, y in d['nodes']]
        self.edges = []
        self.adj = [[] for _ in self.nodes]
        for n0, n1, c, ni, link, mid in d['edges']:
            pts = [self.nodes[n0]] + [(mid[i] / 1e5, mid[i + 1] / 1e5) for i in range(0, len(mid), 2)] + [self.nodes[n1]]
            L = path_km(pts)
            e = len(self.edges)
            self.edges.append((n0, n1, self.classes[c], ni, pts, L))
            self.adj[n0].append((n1, e))
            self.adj[n1].append((n0, e))
        self._lock = threading.Lock()
        self.set_speeds(speeds)
        self._main_component()
        self._index()

    def set_speeds(self, speeds=None):
        with self._lock:
            self.kmh = dict(DEFAULT_KMH)
            for k, v in (speeds or {}).items():
                try:
                    if k in self.kmh and float(v) > 0:
                        self.kmh[k] = float(v)
                except (TypeError, ValueError):
                    pass
            self.minutes = [L / self.kmh[c] * 60 for (_, _, c, _, _, L) in self.edges]

    def _main_component(self):
        comp = [-1] * len(self.nodes)
        sizes = []
        for s in range(len(self.nodes)):
            if comp[s] >= 0:
                continue
            k = len(sizes)
            comp[s] = k
            stack = [s]
            n = 0
            while stack:
                v = stack.pop()
                n += 1
                for w, _ in self.adj[v]:
                    if comp[w] < 0:
                        comp[w] = k
                        stack.append(w)
            sizes.append(n)
        main = max(range(len(sizes)), key=sizes.__getitem__)
        self.in_main = [c == main for c in comp]
        self.main_share = sizes[main] / len(self.nodes)

    def _index(self):
        self.grid = {}
        for e, (n0, n1, c, _, pts, _) in enumerate(self.edges):
            if c == 'motorway' or not self.in_main[n0]:
                continue
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                for gx in range(int(min(a[0], b[0]) // CELL), int(max(a[0], b[0]) // CELL) + 1):
                    for gy in range(int(min(a[1], b[1]) // CELL), int(max(a[1], b[1]) // CELL) + 1):
                        self.grid.setdefault((gx, gy), []).append((e, i))

    def nearest(self, p):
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
            if best and best[0] < ring * CELL * 92:
                break
        dist, q, e, i, t = best
        pts = self.edges[e][4]
        along = path_km(pts[:i + 1]) + km(pts[i], q)
        return dict(point=q, dist_km=dist, edge=e, seg=i, along_km=along, edge_km=self.edges[e][5])

    def _w(self, e, metric, minutes_arr):
        return self.edges[e][5] if metric == 'km' else minutes_arr[e]

    def _part(self, e, frac_km, metric, kmh_map):
        L = self.edges[e][5]
        return frac_km if metric == 'km' else (frac_km / kmh_map[self.edges[e][2]] * 60 if L else 0)

    def _sources(self, snap, metric, kmh_map):
        e = snap['edge']
        n0, n1 = self.edges[e][0], self.edges[e][1]
        return {
            n0: self._part(e, snap['along_km'], metric, kmh_map),
            n1: self._part(e, snap['edge_km'] - snap['along_km'], metric, kmh_map),
        }

    def _dijkstra(self, src, metric, minutes_arr, targets=None):
        dist = dict(src)
        prev = {}
        pq = [(d, n) for n, d in src.items()]
        heapq.heapify(pq)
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
                nd = d + self._w(e, metric, minutes_arr)
                if nd < dist.get(m, math.inf):
                    dist[m] = nd
                    prev[m] = (n, e)
                    heapq.heappush(pq, (nd, m))
        return dist, prev

    def _snap_piece(self, snap, to_node):
        e = snap['edge']
        pts = self.edges[e][4]
        i = snap['seg']
        if to_node == self.edges[e][0]:
            return [snap['point']] + pts[:i + 1][::-1]
        return [snap['point']] + pts[i + 1:]

    def route(self, start, end, metric='km'):
        with self._lock:
            kmh_map = dict(self.kmh)
            minutes_arr = list(self.minutes)
        straight = km(start, end)
        s, t = self.nearest(start), self.nearest(end)
        cand = []
        if s['edge'] == t['edge']:
            e = s['edge']
            pts = self.edges[e][4]
            a, b = (s, t) if s['along_km'] <= t['along_km'] else (t, s)
            seq = [a['point']] + pts[a['seg'] + 1:b['seg'] + 1] + [b['point']]
            if a is t:
                seq = seq[::-1]
            cand.append([(seq, e)])
        dst = self._sources(t, metric, kmh_map)
        dist, prev = self._dijkstra(self._sources(s, metric, kmh_map), metric, minutes_arr, targets=dst.keys())
        best = min(((dist.get(n, math.inf) + c, n) for n, c in dst.items()), default=(math.inf, None))
        if best[1] is not None and best[0] < math.inf:
            seq = []
            n = best[1]
            while n in prev:
                p, e = prev[n]
                seq.append((p, e))
                n = p
            seq.reverse()
            pieces = [(self._snap_piece(s, n), s['edge'])]
            for a, e in seq:
                ep = self.edges[e][4]
                pieces.append((ep if self.edges[e][0] == a else ep[::-1], e))
            pieces.append((self._snap_piece(t, best[1])[::-1], t['edge']))
            cand.append(pieces)
        if not cand:
            return dict(
                points=[start, end], total_km=straight, minutes=straight / ACCESS_KMH * 60,
                straight_km=straight, road_km=0.0, access_km=straight, on_roads=False, via=[], classes_km={},
            )
        results = [self._result(start, end, pc, s['dist_km'], t['dist_km'], straight, kmh_map) for pc in cand]
        return min(results, key=lambda r: r['total_km'] if metric == 'km' else r['minutes'])

    def _result(self, start, end, pieces, a1, a2, straight, kmh_map):
        pts = [start]
        classes = {}
        via = []
        minutes = (a1 + a2) / ACCESS_KMH * 60
        road = 0.0
        for seq, e in pieces:
            L = path_km(seq)
            if L <= 0:
                continue
            c = self.edges[e][2]
            classes[c] = classes.get(c, 0.0) + L
            minutes += L / kmh_map[c] * 60
            road += L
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
        return dict(
            points=clean, total_km=path_km(clean), minutes=minutes, straight_km=straight,
            road_km=road, access_km=a1 + a2, on_roads=True, via=main, classes_km=classes,
        )

    def from_point(self, p, metric='km'):
        with self._lock:
            kmh_map = dict(self.kmh)
            minutes_arr = list(self.minutes)
        s = self.nearest(p)
        dist, _ = self._dijkstra(self._sources(s, metric, kmh_map), metric, minutes_arr)

        def cost_to(q):
            t = self.nearest(q)
            c = min(dist.get(n, math.inf) + v for n, v in self._sources(t, metric, kmh_map).items())
            acc = s['dist_km'] + t['dist_km']
            return c + (acc if metric == 'km' else acc / ACCESS_KMH * 60), t
        return cost_to

    def nearest_places(self, p, places, n=5, metric='km'):
        f_cost = self.from_point(p, metric)
        out = []
        for k, q in places.items():
            out.append((f_cost(q)[0], k, q))
        out.sort()
        res = []
        for d, k, q in out[:n]:
            r = self.route(p, q, metric)
            res.append(dict(key=k, km=r['total_km'], minutes=r['minutes'], straight_km=r['straight_km'], route=r))
        return res

    def distance_matrix_fast(self, places, metric='km'):
        """Fast all-pairs (total_km, minutes) using N single-source Dijkstras instead of N*(N-1)/2."""
        with self._lock:
            kmh_map = dict(self.kmh)
            minutes_arr = list(self.minutes)
        n = len(places)
        snaps = [self.nearest(pt) for _, pt in places]
        dsts = [self._sources(sn, metric, kmh_map) for sn in snaps]
        out = {}
        for i in range(n):
            if i == n - 1:
                break
            targets = set()
            for j in range(i + 1, n):
                targets.update(dsts[j].keys())
            dist, prev = self._dijkstra(self._sources(snaps[i], metric, kmh_map), metric, minutes_arr, targets=targets)
            for j in range(i + 1, n):
                s, t = snaps[i], snaps[j]
                pa, pb = places[i][1], places[j][1]
                straight = km(pa, pb)
                cand = []
                if s['edge'] == t['edge']:
                    e = s['edge']
                    pts = self.edges[e][4]
                    a, b = (s, t) if s['along_km'] <= t['along_km'] else (t, s)
                    seq = [a['point']] + pts[a['seg'] + 1:b['seg'] + 1] + [b['point']]
                    if a is t:
                        seq = seq[::-1]
                    cand.append([(seq, e)])
                best = min(((dist.get(node, math.inf) + c, node) for node, c in dsts[j].items()), default=(math.inf, None))
                if best[1] is not None and best[0] < math.inf:
                    seq = []
                    cur = best[1]
                    while cur in prev:
                        p_node, e = prev[cur]
                        seq.append((p_node, e))
                        cur = p_node
                    seq.reverse()
                    pieces = [(self._snap_piece(s, cur), s['edge'])]
                    for a_node, e in seq:
                        ep = self.edges[e][4]
                        pieces.append((ep if self.edges[e][0] == a_node else ep[::-1], e))
                    pieces.append((self._snap_piece(t, best[1])[::-1], t['edge']))
                    cand.append(pieces)
                if not cand:
                    out[(i, j)] = dict(total_km=straight, minutes=straight / ACCESS_KMH * 60)
                else:
                    results = [self._result(pa, pb, pc, s['dist_km'], t['dist_km'], straight, kmh_map) for pc in cand]
                    chosen = min(results, key=lambda r: r['total_km'] if metric == 'km' else r['minutes'])
                    out[(i, j)] = dict(total_km=chosen['total_km'], minutes=chosen['minutes'])
        return out


_NET_LOCK = threading.Lock()
_NET_INSTANCE = None


def get_road_network(speeds=None):
    """Thread-safe singleton RoadNetwork with live speed updates."""
    global _NET_INSTANCE
    with _NET_LOCK:
        if _NET_INSTANCE is None:
            _NET_INSTANCE = RoadNetwork(speeds=speeds)
        elif speeds is not None:
            _NET_INSTANCE.set_speeds(speeds)
    return _NET_INSTANCE

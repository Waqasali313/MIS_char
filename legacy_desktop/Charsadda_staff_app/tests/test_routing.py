import itertools, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from routing import RoadNetwork, km, path_km, DEFAULT_KMH, fmt_minutes
from staff_db import POLICE_STATIONS, POSTS

PTS = {n: (lo, la) for n, _, la, lo in POLICE_STATIONS}
PTS.update({n: (lo, la) for _, n, la, lo in POSTS})


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net = RoadNetwork()

    def test_km(self):
        self.assertAlmostEqual(km((71.7, 34.1), (71.7, 34.2)), 11.095, places=2)

    def test_every_pair_routes_on_roads(self):
        worst = 0
        for a, b in itertools.combinations(PTS, 2):
            r = self.net.route(PTS[a], PTS[b])
            self.assertTrue(r['on_roads'], f'{a} - {b}')
            self.assertEqual(r['points'][0], PTS[a]); self.assertEqual(r['points'][-1], PTS[b])
            self.assertGreaterEqual(r['total_km'] + 1e-6, r['straight_km'])
            self.assertAlmostEqual(path_km(r['points']), r['total_km'], delta=0.05)
            self.assertGreater(r['minutes'], 0)
            worst = max(worst, r['total_km'] / max(r['straight_km'], 0.3))
        self.assertLess(worst, 3.5)

    def test_access_legs_short(self):
        for n, p in PTS.items():
            self.assertLess(self.net.nearest(p)['dist_km'], 0.5, n)

    def test_symmetric(self):
        for a, b in [('PS Tangi', 'PS Nisatta'), ('PS Prang', 'PS Shabqadar'), ('PS Umarzai', 'PS Tarnab')]:
            f, r = self.net.route(PTS[a], PTS[b]), self.net.route(PTS[b], PTS[a])
            self.assertAlmostEqual(f['total_km'], r['total_km'], delta=0.3)

    def test_known_route(self):
        r = self.net.route(PTS['PS Tangi'], PTS['PS Nisatta'])
        self.assertAlmostEqual(r['total_km'], 27.6, delta=1.0)

    def test_fastest_not_slower_than_shortest(self):
        a, b = PTS['PS Tangi'], PTS['PS Tarnab']
        s, f = self.net.route(a, b, 'km'), self.net.route(a, b, 'min')
        self.assertLessEqual(f['minutes'], s['minutes'] + 1e-6)
        self.assertLessEqual(s['total_km'], f['total_km'] + 1e-6)

    def test_speeds_change_time(self):
        net = RoadNetwork()
        a, b = PTS['PS Tangi'], PTS['PS Nisatta']
        t1 = net.route(a, b)['minutes']
        net.set_speeds({k: v / 2 for k, v in DEFAULT_KMH.items()})
        t2 = net.route(a, b)['minutes']
        self.assertGreater(t2, t1 * 1.5)

    def test_nearest_places(self):
        places = {n: p for n, p in PTS.items() if n.startswith('PS ')}
        res = self.net.nearest_places(PTS['PS Tangi'], places, 3)
        self.assertEqual(res[0]['key'], 'PS Tangi'); self.assertLess(res[0]['km'], 0.6)
        self.assertEqual(len(res), 3)
        self.assertTrue(all(res[i]['km'] <= res[i + 1]['km'] for i in range(2)))

    def test_fmt(self):
        self.assertEqual(fmt_minutes(75), '1 h 15 min'); self.assertEqual(fmt_minutes(64), '1 h 04 min')


if __name__ == '__main__':
    unittest.main()

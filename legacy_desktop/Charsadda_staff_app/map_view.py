"""Interactive district map for the home page (pure Tkinter canvas – vector, sharp at every zoom level).

Base layers come from map_data.py (georeferenced from the DPO draft map); roads come from roads_data.py
(OpenStreetMap via Overture Maps). Police stations, posts and any office with coordinates are drawn from the
database, so units added in the app appear automatically. Official police-station boundaries are drawn only
when they have been imported from a file (Settings menu) - they are never estimated.
Base map can be the drawn layers ("Map"), satellite imagery ("Satellite") or both ("Satellite + layers"); see sat_tiles.py.
Mouse wheel = zoom, drag = pan, hover = staffing figures, click = select, double-click = open the station.
"""
import bisect
import json
import math
import os
import time
import tkinter as tk
from tkinter import messagebox, ttk

from map_data import LAYERS
from routing import CLASS_TEXT, RoadNetwork, fmt_minutes, km as geo_km
import areas
import sat_tiles
try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

DRIVE_SECONDS = 5.0
ROUTE_COL = '#ff6a00'

LAT0 = 34.22
KX = math.cos(math.radians(LAT0))
KM_PER_DEG = 110.95
BG = '#e9eef0'
TEHSIL_FILL = {'Tangi Tehsil': '#e3e8d2', 'Shabqadar Tehsil': '#f3dfc6', 'Charsadda Tehsil': '#f5edd6'}
BLUE = '#1f3a93'
HQ_COL = '#7b1f2e'          # district headquarters star
STATUS_COL = {'full': '#1b7f3b', 'some': '#e0a100', 'many': '#c0392b', 'none': '#8a94a6'}
STATUS_TXT = {'full': 'No vacancy', 'some': 'Vacancy up to 25%', 'many': 'Vacancy above 25%', 'none': 'Sanction not entered'}
# road style per class: (casing colour, colour, width at district view, minimum zoom to show)
ROAD_STYLE = {'motorway': ('white', '#a8382d', 3.0, 0), 'trunk': ('white', '#d9622b', 2.6, 0),
              'primary': ('white', '#e08a3c', 2.2, 0), 'secondary': (None, '#c9a227', 1.6, 0),
              'tertiary': (None, '#9a9a93', 1.2, 1.6), 'unclassified': (None, '#b3b3ab', 1.0, 3.0),
              'track': (None, '#b8a98c', 1.0, 3.0), 'residential': (None, '#c4c4bc', 0.8, 5.0),
              'living_street': (None, '#c4c4bc', 0.8, 5.0), 'service': (None, '#cfcfc8', 0.7, 7.0),
              'unknown': (None, '#c4c4bc', 0.8, 5.0)}
ROAD_ORDER = ['service', 'living_street', 'residential', 'unknown', 'track', 'unclassified', 'tertiary', 'secondary',
              'primary', 'trunk', 'motorway']
AREA_COLS = ['#8dd3c7', '#ffffb3', '#bebada', '#fb8072', '#80b1d3', '#fdb462', '#b3de69', '#fccde5', '#d9d9d9',
             '#bc80bd', '#ccebc5', '#ffed6f', '#9ecae1', '#fdd0a2', '#c7e9c0', '#dadaeb']
BASE_CHOICES = [('map', 'Map'), ('sat', 'Satellite'), ('hybrid', 'Satellite + layers')]
PIN = '__pin__'
PIN_LABEL = '📍 Point on map'
NEIGHBOURS = [('MALAKAND', 71.70, 34.47), ('MOHMAND', 71.47, 34.32), ('MARDAN', 71.93, 34.30),
              ('PESHAWAR', 71.58, 34.07), ('NOWSHERA', 71.93, 34.06)]


def proj(lon, lat):
    return (lon - 71.7) * KX, -(lat - LAT0)


class DistrictMap(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.scale = 1.0; self.ox = self.oy = 0.0; self.fitted = False
        self.drag = None; self.selected = None; self.hover = None
        self.show_posts = tk.BooleanVar(value=True); self.post_names = tk.BooleanVar(value=False)
        self.by_status = tk.BooleanVar(value=True); self.show_roads = tk.BooleanVar(value=True)
        self.show_areas = tk.BooleanVar(value=False)
        self.pin = None; self.pin_mode = False; self.nearest_res = None; self.area_list = []
        self.base = tk.StringVar(value=self._saved_base())
        self.sat = None; self._ph = {}; self._sat_need = set(); self._poll_job = None

        bar = ttk.Frame(self); bar.pack(fill='x', pady=(0, 6))
        for t, c in [('＋', lambda: self.zoom(1.4)), ('－', lambda: self.zoom(1 / 1.4)), ('Fit district', self.fit)]:
            ttk.Button(bar, text=t, command=c, width=12 if len(t) > 2 else 3).pack(side='left', padx=(0, 4))
        for t, v in [('Police posts / check posts', self.show_posts), ('Post names', self.post_names),
                     ('Colour by staffing', self.by_status), ('Roads', self.show_roads)]:
            ttk.Checkbutton(bar, text=t, variable=v, command=self.redraw).pack(side='left', padx=(10, 0))
        ttk.Checkbutton(bar, text='Station boundaries', variable=self.show_areas, command=self._toggle_areas).pack(side='left', padx=(10, 0))
        self.coord = ttk.Label(bar, text='', style='Muted.TLabel'); self.coord.pack(side='right')

        # route / drive bar
        rb = ttk.Frame(self); rb.pack(fill='x', pady=(0, 6))
        ttk.Label(rb, text='🚓  ' + __import__('urdu').T('Drive from'), font=(app.base_font[0], 10, 'bold')).pack(side='left')
        self.r_from = tk.StringVar(); self.r_to = tk.StringVar()
        self.from_cb = ttk.Combobox(rb, textvariable=self.r_from, state='readonly', width=20, height=25)
        self.from_cb.pack(side='left', padx=(6, 4))
        ttk.Button(rb, text='⇄', width=3, command=self.swap_route).pack(side='left')
        ttk.Label(rb, text='to').pack(side='left', padx=(4, 0))
        self.to_cb = ttk.Combobox(rb, textvariable=self.r_to, state='readonly', width=20, height=25)
        self.to_cb.pack(side='left', padx=(6, 6))
        self.go_btn = ttk.Button(rb, text='▶  Go', style='Accent.TButton', command=self.start_drive)
        self.go_btn.pack(side='left')
        ttk.Button(rb, text='Clear', command=self.clear_route).pack(side='left', padx=(4, 0))
        ttk.Button(rb, text='📍 Nearest station', command=self.start_pin_mode).pack(side='left', padx=(14, 0))
        self.route_lbl = ttk.Label(self, text='Pick two stations (or right-click a station on the map).', style='Muted.TLabel')
        self.route_lbl.pack(fill='x', pady=(0, 6))
        self.net = RoadNetwork(speeds=self._speeds())
        self._prep_roads()
        try:
            self.area_list = areas.load(app.db)
        except Exception:
            self.area_list = []
        self.route = None; self.anim = None; self.anim_job = None; self.frac = 0.0; self.last_drive_seconds = None
        self._fill_route_choices()

        body = ttk.Frame(self); body.pack(fill='both', expand=True)
        self.cv = tk.Canvas(body, bg=BG, highlightthickness=1, highlightbackground='#b9c1c9', cursor='fleur')
        self.cv.pack(side='left', fill='both', expand=True)
        sw = ttk.Frame(self.cv, padding=2)                      # base-map switch, floating on the map (top right)
        for val, txt in BASE_CHOICES:
            ttk.Radiobutton(sw, text=__import__('urdu').T(txt), value=val, variable=self.base, style='Toolbutton',
                            command=self.set_base).pack(side='left')
        sw.place(relx=1.0, x=-58, y=10, anchor='ne')
        side = ttk.Frame(body, width=300, padding=(12, 0, 0, 0)); side.pack(side='right', fill='y'); side.pack_propagate(False)
        self._side(side)

        cv = self.cv
        cv.bind('<Configure>', self._on_resize)
        cv.bind('<ButtonPress-1>', self._press); cv.bind('<B1-Motion>', self._motion_drag)
        cv.bind('<ButtonRelease-1>', self._release); cv.bind('<Double-Button-1>', self._double)
        cv.bind('<Motion>', self._motion)
        cv.bind('<Button-3>', self._context); cv.bind('<Button-2>', self._context)  # right-click (Mac: Button-2)
        cv.bind('<MouseWheel>', lambda e: self.zoom(1.25 if e.delta > 0 else 0.8, e.x, e.y))
        cv.bind('<Button-4>', lambda e: self.zoom(1.25, e.x, e.y)); cv.bind('<Button-5>', lambda e: self.zoom(0.8, e.x, e.y))

        xs, ys = zip(*[proj(*c) for c in LAYERS['district_boundary'][0]['coords']])
        self.bounds = (min(xs), min(ys), max(xs), max(ys))

    # ------------------------------------------------------------------ side panel
    def _side(self, s):
        ttk.Label(s, text='DISTRICT AT A GLANCE', style='Head.TLabel').pack(anchor='w')
        self.glance = tk.Text(s, height=8, width=34, relief='flat', bg=self.app.cget('bg'), font=self.app.base_font,
                              wrap='word', cursor='arrow')
        self.glance.pack(fill='x', pady=(4, 8))
        self.glance.tag_configure('b', font=(self.app.base_font[0], 10, 'bold'))
        self.glance.tag_configure('red', foreground='#c0392b', font=(self.app.base_font[0], 10, 'bold'))
        ttk.Separator(s).pack(fill='x', pady=6)
        ttk.Label(s, text='SELECTED UNIT', style='Head.TLabel').pack(anchor='w')
        self.open_btn = ttk.Button(s, text='Open this station  →', style='Accent.TButton', command=self.open_selected, state='disabled')
        self.open_btn.pack(anchor='w', pady=(4, 0))
        ttk.Label(s, text='Wheel = zoom  •  drag = move  •  hover = figures\nclick = select  •  double-click = open',
                  style='Muted.TLabel', justify='left').pack(side='bottom', anchor='w', pady=(6, 0))
        self.info = tk.Text(s, height=10, width=34, relief='flat', bg=self.app.cget('bg'), font=self.app.base_font,
                            wrap='word', cursor='arrow')
        isb = ttk.Scrollbar(s, command=self.info.yview); self.info.configure(yscrollcommand=isb.set)
        isb.pack(side='right', fill='y', pady=(6, 0)); self.info.pack(fill='both', expand=True, pady=(6, 0))
        mono = ('Consolas', 10) if self.app.base_font[0] == 'Segoe UI' else ('DejaVu Sans Mono', 9)
        self.info.tag_configure('mono', font=mono)
        self.info.tag_configure('monored', font=mono, foreground='#c0392b')
        self.info.tag_configure('h', font=(self.app.base_font[0], 11, 'bold'), foreground=BLUE)
        self.info.tag_configure('m', foreground='#5d6463')
        self.info.tag_configure('red', foreground='#c0392b')
        self.info.tag_configure('b', font=(self.app.base_font[0], 10, 'bold'))
        self.info.tag_configure('link', foreground=BLUE, underline=True)
        self.info.tag_bind('link', '<Enter>', lambda e: self.info.configure(cursor='hand2'))
        self.info.tag_bind('link', '<Leave>', lambda e: self.info.configure(cursor='arrow'))
        self._set_info(None)

    def _set_text(self, w, parts):
        w.configure(state='normal'); w.delete('1.0', 'end')
        for txt, tag in parts:
            w.insert('end', txt, tag if isinstance(tag, tuple) else (tag,) if tag else ())
        w.configure(state='disabled')

    # ------------------------------------------------------------------ route & drive
    def _route_units(self):
        us = [u for u in getattr(self.app, 'units', {}).values() if u['lat'] is not None]
        return sorted(us, key=lambda u: (u['kind'] != 'Headquarters', u['kind'] != 'Police station', u['kind'] == 'Office', u['name']))

    def _fill_route_choices(self):
        names = ([PIN_LABEL] if self.pin else []) + [u['name'] for u in self._route_units()]
        self.from_cb['values'] = names; self.to_cb['values'] = names
        for v in (self.r_from, self.r_to):
            if v.get() and v.get() not in names:
                v.set('')

    def swap_route(self):
        a, b = self.r_from.get(), self.r_to.get()
        self.r_from.set(b); self.r_to.set(a)

    def clear_route(self):
        self._stop_anim()
        self.route = None; self.frac = 0.0
        self.pin = None; self.nearest_res = None; self._fill_route_choices()
        if self.selected is None:
            self._set_info(None)
        self.route_lbl.configure(text='Pick two stations (or right-click a station on the map).', style='Muted.TLabel')
        self.redraw()

    def _stop_anim(self):
        if self.anim_job:
            self.after_cancel(self.anim_job); self.anim_job = None
        self.anim = None

    def _place_of(self, label):
        """(lon, lat, name) for a route choice: a unit name or the map point."""
        if label == PIN_LABEL and self.pin:
            return self.pin[0], self.pin[1], 'Map point'
        uid = self.app.unit_names.get(label)
        if not uid:
            return None
        u = self.app.units[uid]
        return u['lon'], u['lat'], u['name']

    def start_drive(self):
        a, b = self._place_of(self.r_from.get()), self._place_of(self.r_to.get())
        if not a or not b:
            messagebox.showinfo('Drive', 'Choose a starting station and a destination.', parent=self); return
        if a == b:
            messagebox.showinfo('Drive', 'Start and destination are the same – choose a different destination.', parent=self); return
        self.drive((a[0], a[1]), (b[0], b[1]), a[2], b[2])

    def drive(self, pa, pb, name_a, name_b):
        r = self.net.route(pa, pb, self.metric())
        pts = r['points']
        cum = [0.0]
        for p, q in zip(pts, pts[1:]):
            cum.append(cum[-1] + self._km(p, q))
        r.update(cum=cum, from_name=name_a, to_name=name_b)
        self._stop_anim()
        self.route = r; self.frac = 0.0
        self._fit_route()
        self.anim = dict(t0=time.perf_counter())
        self.route_lbl.configure(text=f'Driving {name_a} → {name_b} …', style='TLabel')
        self._tick()

    # ------------------------------------------------------------------ settings: speeds, route preference
    def _speeds(self):
        try:
            return json.loads(self.app.db.get_setting('road_speeds') or '{}')
        except (ValueError, TypeError):
            return {}

    def metric(self):
        return 'min' if self.app.db.get_setting('route_metric') == 'min' else 'km'

    def reload_speeds(self):
        self.net.set_speeds(self._speeds())
        if self.route and not self.anim:
            r = self.route
            a, b = r['points'][0], r['points'][-1]
            self.drive(a, b, r['from_name'], r['to_name'])

    # ------------------------------------------------------------------ nearest station to a clicked spot
    def start_pin_mode(self):
        self.pin_mode = True; self.cv.configure(cursor='crosshair')
        self.route_lbl.configure(text='Click the spot on the map (e.g. the incident location). Esc = cancel.', style='Route.TLabel')
        self.cv.focus_set(); self.cv.bind('<Escape>', lambda e: self._end_pin_mode(cancel=True))

    def _end_pin_mode(self, cancel=False):
        self.pin_mode = False; self.cv.configure(cursor='fleur')
        if cancel:
            self.route_lbl.configure(text='Pick two stations (or right-click a station on the map).', style='Muted.TLabel')

    def set_pin(self, lon, lat):
        self._stop_anim(); self.route = None
        self.pin = (lon, lat); self._fill_route_choices(); self.r_from.set(PIN_LABEL)
        self.show_nearest()

    def show_nearest(self):
        if not self.pin:
            return
        self.cv.configure(cursor='watch'); self.update_idletasks()
        try:
            us = self._route_units()
            ps = {u['id']: (u['lon'], u['lat']) for u in us if u['kind'] == 'Police station'}
            posts = {u['id']: (u['lon'], u['lat']) for u in us if u['kind'] in ('Police post', 'Check post')}
            res_ps = self.net.nearest_places(self.pin, ps, 5)
            res_pp = self.net.nearest_places(self.pin, posts, 3) if posts and self.show_posts.get() else []
        finally:
            self.cv.configure(cursor='fleur')
        self.nearest_res = (res_ps, res_pp)
        inside = areas.unit_at(self.area_list, self.pin)
        snap = self.net.nearest(self.pin)['dist_km']
        parts = [('Nearest by road from the map point\n', 'h'),
                 (f'{self.pin[1]:.5f} N, {self.pin[0]:.5f} E\n', 'm')]
        if inside:
            parts.append((f'Inside the boundary of {self.app.units[inside]["name"]} (imported boundary)\n', 'b'))
        if snap > 0.3:
            parts.append((f'Nearest road is {snap:.1f} km from the point (counted as a straight leg).\n', 'red'))
        parts.append(('\nPolice stations\n', 'b'))
        for i, r in enumerate(res_ps, 1):
            parts.append((f'{i}. {self.app.units[r["key"]]["name"]}\n', ('link', f'go{r["key"]}')))
            parts.append((f'    {r["km"]:.1f} km  •  about {fmt_minutes(r["minutes"])}\n', 'm'))
        if res_pp:
            parts.append(('\nPolice / check posts\n', 'b'))
            for i, r in enumerate(res_pp, 1):
                parts.append((f'{i}. {self.app.units[r["key"]]["name"]}\n', ('link', f'go{r["key"]}')))
                parts.append((f'    {r["km"]:.1f} km  •  about {fmt_minutes(r["minutes"])}\n', 'm'))
        parts.append(('\nClick a name to drive from that station to the point.', 'm'))
        self.open_btn.configure(state='disabled')
        self._set_text(self.info, parts)
        for r in res_ps + res_pp:
            self.info.tag_bind(f'go{r["key"]}', '<Button-1>', lambda e, k=r['key']: self._drive_to_pin(k))
        if res_ps:
            best = self.app.units[res_ps[0]['key']]
            self.route_lbl.configure(text=f'Nearest police station: {best["name"]} – {res_ps[0]["km"]:.1f} km by road, about '
                                          f'{fmt_minutes(res_ps[0]["minutes"])}', style='Route.TLabel')
        self.redraw()

    def _drive_to_pin(self, uid):
        u = self.app.units[uid]
        self.r_from.set(u['name']); self.r_to.set(PIN_LABEL)
        self.drive((u['lon'], u['lat']), self.pin, u['name'], 'Map point')

    @staticmethod
    def _km(p, q):
        lat = math.radians((p[1] + q[1]) / 2)
        return math.hypot((p[0] - q[0]) * 111.32 * math.cos(lat), (p[1] - q[1]) * KM_PER_DEG)

    def _fit_route(self):
        """Zoom so the whole route is visible (never further out than the whole district)."""
        w, h = max(self.cv.winfo_width(), 50), max(self.cv.winfo_height(), 50)
        xs, ys = zip(*[proj(*p) for p in self.route['points']])
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        span_x, span_y = max(x1 - x0, 0.02), max(y1 - y0, 0.02)
        sc = 0.7 * min(w / span_x, h / span_y)
        sc = max(self._fit_scale(), min(sc, self._fit_scale() * 8))
        self.scale = sc
        self.ox = w / 2 - (x0 + x1) / 2 * sc; self.oy = h / 2 - (y0 + y1) / 2 * sc
        self.fitted = False; self.redraw()

    def _tick(self):
        if not self.anim:
            return
        el = time.perf_counter() - self.anim['t0']
        f = min(1.0, el / DRIVE_SECONDS)
        self.frac = f * f * (3 - 2 * f)          # smooth start and stop; reaches the end at exactly 5 s
        self._draw_dynamic()
        r = self.route
        if f < 1.0:
            self.route_lbl.configure(text=f'Driving {r["from_name"]} → {r["to_name"]}   {self.frac * r["total_km"]:.1f} / '
                                          f'{r["total_km"]:.1f} km')
            self.anim_job = self.after(15, self._tick)
        else:
            self.last_drive_seconds = el
            self.anim_job = None; self.anim = None
            self.route_lbl.configure(text=self.route_summary(), style='Route.TLabel')
            self._draw_dynamic()

    def route_summary(self):
        r = self.route
        if r['on_roads']:
            via = ', '.join(n if n != n.lower() else n.title() for n in r['via'][:3])
            return (f'{r["from_name"]} → {r["to_name"]}:  {r["total_km"]:.1f} km by road  •  about {fmt_minutes(r["minutes"])}'
                    + (f'  •  via {via}' if via else '') + f'   (straight line {r["straight_km"]:.1f} km)')
        return (f'{r["from_name"]} → {r["to_name"]}:  {r["straight_km"]:.1f} km straight line – '
                f'no road connection found in the road data')

    def _pos_at(self, frac):
        r = self.route; d = frac * r['total_km']; cum = r['cum']; pts = r['points']
        i = max(0, min(len(pts) - 2, bisect.bisect_right(cum, d) - 1))
        seg = cum[i + 1] - cum[i]
        t = 0.0 if seg <= 0 else (d - cum[i]) / seg
        p, q = pts[i], pts[i + 1]
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t), i, q

    def _draw_route_static(self):
        r = self.route; cv = self.cv; f = self.app.base_font[0]
        pts = [v for p in r['points'] for v in self.w2s(*p)]
        dash = () if r['on_roads'] else (8, 6)
        cv.create_line(*pts, fill='white', width=9, capstyle='round', joinstyle='round', tags='route')
        cv.create_line(*pts, fill='#ffc9a3', width=5, capstyle='round', joinstyle='round', dash=dash, tags='route')

    def _draw_dynamic(self):
        cv = self.cv; cv.delete('dyn')
        r = self.route
        if not r:
            return
        f = self.app.base_font[0]
        pos, i, nxt = self._pos_at(self.frac)
        trail = [v for p in r['points'][:i + 1] + [pos] for v in self.w2s(*p)]
        if len(trail) >= 4:
            cv.create_line(*trail, fill=ROUTE_COL, width=5, capstyle='round', joinstyle='round',
                           dash=() if r['on_roads'] else (8, 6), tags='dyn')
        for p, label, col in ((r['points'][0], 'A', '#1b7f3b'), (r['points'][-1], 'B', '#c0392b')):
            px, py = self.w2s(*p)
            cv.create_oval(px - 10, py - 10, px + 10, py + 10, fill=col, outline='white', width=2, tags='dyn')
            cv.create_text(px, py, text=label, fill='white', font=(f, 9, 'bold'), tags='dyn')
        x, y = self.w2s(*pos)
        if self.frac < 1.0:
            ax, ay = self.w2s(*nxt)
            if abs(ax - x) + abs(ay - y) < 0.5:   # at a vertex – look further ahead
                ax, ay = self.w2s(*r['points'][min(i + 2, len(r['points']) - 1)])
            self.heading = math.atan2(ay - y, ax - x)
        self._draw_car(x, y, getattr(self, 'heading', 0.0))
        done = self.frac * r['total_km']
        txt = f'{done:.1f} km' if self.frac < 1.0 else f'{r["total_km"]:.1f} km'
        self._label(x, y - 26, txt, fill='#1e2b2a', font=(f, 10, 'bold'), anchor='s', tags=('dyn',))
        if self.frac >= 1.0:
            bx, by = self.w2s(*r['points'][-1])
            msg = (f'{r["total_km"]:.1f} km by road  •  {fmt_minutes(r["minutes"])}' if r['on_roads'] else f'{r["straight_km"]:.1f} km straight line')
            t = cv.create_text(bx, by + 20, text=f'Arrived  •  {msg}', anchor='n', font=(f, 10, 'bold'), fill='white', tags='dyn')
            bb = cv.bbox(t)
            box = cv.create_rectangle(bb[0] - 8, bb[1] - 4, bb[2] + 8, bb[3] + 4, fill='#1f3a93', outline='white', width=2, tags='dyn')
            cv.tag_lower(box, t)

    def _draw_car(self, x, y, ang):
        """Top view of a police car, 30 px long, pointing along ang (radians, screen coords)."""
        k = 1.35
        ca, sa = math.cos(ang) * k, math.sin(ang) * k
        rot = lambda pts: [v for px, py in pts for v in (x + px * ca - py * sa, y + px * sa + py * ca)]
        cv = self.cv; tg = ('dyn', 'car')
        cv.create_oval(x - 17, y - 17, x + 17, y + 17, fill='', outline='', tags=tg)
        for wx in (-9, 8):                                   # wheels
            for wy in (-7.5, 7.5):
                cv.create_polygon(*rot([(wx - 3.5, wy - 2), (wx + 3.5, wy - 2), (wx + 3.5, wy + 2), (wx - 3.5, wy + 2)]),
                                  fill='#111', tags=tg)
        body = [(-15, -6), (12, -6), (15, -4), (15, 4), (12, 6), (-15, 6)]
        cv.create_polygon(*rot(body), fill='white', outline='#1f3a93', width=2, tags=tg)
        cv.create_polygon(*rot([(-15, -6), (12, -6), (12, -3.5), (-15, -3.5)]), fill='#1f3a93', tags=tg)   # side stripes
        cv.create_polygon(*rot([(-15, 3.5), (12, 3.5), (12, 6), (-15, 6)]), fill='#1f3a93', tags=tg)
        cv.create_polygon(*rot([(4, -4.5), (9, -4), (9, 4), (4, 4.5)]), fill='#2b3a4a', tags=tg)        # windscreen
        cv.create_polygon(*rot([(-12, -4), (-9, -4.5), (-9, 4.5), (-12, 4)]), fill='#2b3a4a', tags=tg)  # rear window
        on = int(time.perf_counter() * 6) % 2 == 0 and self.frac < 1.0                                  # flashing light bar
        cv.create_polygon(*rot([(-3, -4.5), (0, -4.5), (0, 0), (-3, 0)]), fill='#e02424' if on else '#7a1515', tags=tg)
        cv.create_polygon(*rot([(-3, 0), (0, 0), (0, 4.5), (-3, 4.5)]), fill='#1f6fff' if not on else '#123a80', tags=tg)

    def _context(self, e):
        uid = self._uid_at(e.x, e.y)
        if not uid:
            lon, lat = self.s2w(e.x, e.y)
            m = tk.Menu(self, tearoff=0)
            m.add_command(label='Nearest police stations from here', command=lambda: self.set_pin(lon, lat))
            def drive_here():
                self.set_pin(lon, lat); self.r_to.set(PIN_LABEL); self.r_from.set(frm); self.start_drive()
            frm = self.r_from.get() if self.r_from.get() != PIN_LABEL else ''
            m.add_command(label=f'Drive here from {frm or "…"}', command=drive_here, state='normal' if frm else 'disabled')
            m.add_command(label=f'Copy coordinates  {lat:.5f}, {lon:.5f}',
                          command=lambda: (self.clipboard_clear(), self.clipboard_append(f'{lat:.5f}, {lon:.5f}')))
            m.tk_popup(e.x_root, e.y_root)
            return
        name = self.app.units[uid]['name']
        m = tk.Menu(self, tearoff=0)
        m.add_command(label=f'Start from {name}', command=lambda: self.r_from.set(name))
        def go_here():
            self.r_to.set(name)
            if self.r_from.get():
                self.start_drive()
        m.add_command(label=f'Drive here from {self.r_from.get() or "…"}', command=go_here,
                      state='normal' if self.r_from.get() and self.r_from.get() != name else 'disabled')
        m.add_command(label=f'Set as destination', command=lambda: self.r_to.set(name))
        m.add_separator(); m.add_command(label='Open this station', command=lambda: (self.select(uid), self.open_selected()))
        m.tk_popup(e.x_root, e.y_root)

    def update_glance(self):
        st = self.app.db.strength()
        s = sum(r['sanctioned'] for r in st); p = sum(r['posted'] for r in st)
        od = sum(r['on_duty'] for r in st); v = sum(r['vacant'] for r in st)
        us = self.app.units.values()
        n_ps = sum(u['kind'] == 'Police station' for u in us); n_pp = sum(u['kind'] in ('Police post', 'Check post') for u in us)
        parts = [(f'{n_ps}', 'b'), (' police stations   ', ''), (f'{n_pp}', 'b'), (' PP / CP\n', ''),
                 ('Sanctioned strength:  ', ''), (f'{s}\n', 'b'), ('Staff posted:  ', ''), (f'{p}\n', 'b'),
                 ('On duty now:  ', ''), (f'{od}\n', 'b'), ('Vacant posts:  ', ''), (f'{v}\n', 'red' if v else 'b')]
        top = sorted((r for r in st if r['vacant']), key=lambda r: -r['vacant'])[:3]
        if top:
            parts += [('Largest gaps: ', ''), (', '.join(f'{r["short"]} {r["vacant"]}' for r in top) + '\n', 'red')]
        if not s:
            parts += [('Sanctioned numbers not entered yet.', '')]
        self._set_text(self.glance, parts)
        if hasattr(self, 'from_cb'):
            self._fill_route_choices()

    def _unit_stats(self, uid, with_posts):
        ids = [uid] + (self.app.db.children(uid) if with_posts else [])
        st = self.app.db.strength(ids)
        return st, sum(r['sanctioned'] for r in st), sum(r['posted'] for r in st), sum(r['vacant'] for r in st)

    def _set_info(self, uid):
        self.open_btn.configure(state='normal' if uid else 'disabled')
        if not uid:
            self._set_text(self.info, [('Click a police station or post on the map.\n\n'
                                        'Right-click anywhere (or use "📍 Nearest station to a spot") to find the '
                                        'closest police stations by road.', 'm')]); return
        u = self.app.units[uid]
        is_ps = u['kind'] == 'Police station'
        st, s, p, v = self._unit_stats(uid, is_ps)
        par = self.app.units.get(u['parent_id'])
        parts = [(u['name'] + '\n', 'h'),
                 (f'{u["kind"]}' + (f' under {par["name"]}' if par else '') + (f'\nSub-division: {u["subdivision"]}' if u['subdivision'] else '')
                  + (f'\n{u["lat"]:.5f}, {u["lon"]:.5f}' if u['lat'] is not None else '') + '\n\n', 'm')]
        if is_ps and self.app.db.children(uid):
            parts.append((f'Figures include its {len(self.app.db.children(uid))} PP/CP.\n', 'm'))
        parts += [(f'Sanctioned {s}   Posted {p}   Vacant {v}\n\n', 'red' if v else ''), ('Rank      posted / sanct.\n', 'm')]
        for r in st:
            if r['sanctioned'] or r['posted']:
                parts.append((f'{r["short"]:<9}{r["posted"]:>3} /{r["sanctioned"]:>3}' + (f'  vacant {r["vacant"]}' if r['vacant'] else '')
                              + (f'  excess {r["excess"]}' if r['excess'] else '') + '\n', 'monored' if r['vacant'] else 'mono'))
        if not s and not p:
            parts.append(('No sanctioned strength or staff entered yet.', 'm'))
        self._set_text(self.info, parts)

    # ------------------------------------------------------------------ geometry
    def w2s(self, lon, lat):
        x, y = proj(lon, lat)
        return x * self.scale + self.ox, y * self.scale + self.oy

    def s2w(self, sx, sy):
        x = (sx - self.ox) / self.scale; y = (sy - self.oy) / self.scale
        return x / KX + 71.7, -y + LAT0

    def fit(self):
        w, h = max(self.cv.winfo_width(), 50), max(self.cv.winfo_height(), 50)
        x0, y0, x1, y1 = self.bounds
        self.scale = 0.92 * min(w / (x1 - x0), h / (y1 - y0))
        self.ox = w / 2 - (x0 + x1) / 2 * self.scale; self.oy = h / 2 - (y0 + y1) / 2 * self.scale
        self.fitted = True; self.redraw()

    def zoom(self, f, cx=None, cy=None):
        cx = self.cv.winfo_width() / 2 if cx is None else cx; cy = self.cv.winfo_height() / 2 if cy is None else cy
        x0, y0, x1, y1 = self.bounds
        fit_scale = min(self.cv.winfo_width() / (x1 - x0), self.cv.winfo_height() / (y1 - y0))
        new = max(fit_scale * 0.5, min(fit_scale * 40, self.scale * f))
        f = new / self.scale
        self.ox = cx - (cx - self.ox) * f; self.oy = cy - (cy - self.oy) * f
        self.scale = new; self.fitted = False; self.redraw()

    def _on_resize(self, _):
        if self.fitted or self.scale == 1.0:
            self.fit()
        else:
            self.redraw()

    # ------------------------------------------------------------------ drawing
    def _line(self, coords, **kw):
        pts = [v for c in coords for v in self.w2s(*c)]
        if len(pts) >= 4:
            self.cv.create_line(*pts, **kw)

    def _label(self, x, y, text, fill='#1e2b2a', font=None, anchor='w', halo='white', tags=()):
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            self.cv.create_text(x + dx, y + dy, text=text, fill=halo, font=font, anchor=anchor, tags=tags)
        self.cv.create_text(x, y, text=text, fill=fill, font=font, anchor=anchor, tags=tags)

    def _place(self, x, y, r, text, fill, font, tags=(), force=False):
        """Put a label right, left, above or below a point, avoiding labels already placed; skip if no room."""
        best = None
        for lx, ly, anc in ((x + r + 3, y, 'w'), (x - r - 3, y, 'e'), (x, y - r - 3, 's'), (x, y + r + 5, 'n'),
                            (x + r + 2, y - r - 2, 'sw'), (x + r + 2, y + r + 2, 'nw'), (x - r - 2, y - r - 2, 'se'), (x - r - 2, y + r + 2, 'ne')):
            probe = self.cv.create_text(lx, ly, text=text, font=font, anchor=anc)
            bb = self.cv.bbox(probe); self.cv.delete(probe)
            ov = sum(max(0, min(bb[2], b[2]) - max(bb[0], b[0])) * max(0, min(bb[3], b[3]) - max(bb[1], b[1])) for b in self.placed)
            if best is None or ov < best[0]:
                best = (ov, lx, ly, anc, bb)
            if ov == 0:
                break
        if best[0] == 0 or force:
            _, lx, ly, anc, bb = best
            self.placed.append(bb); self._label(lx, ly, text, fill=fill, font=font, anchor=anc, tags=tags); return True
        return False

    def _status(self, uid, with_posts):
        _, s, p, v = self._unit_stats(uid, with_posts)
        if not s:
            return 'none'
        return 'full' if v == 0 else 'some' if v / s <= 0.25 else 'many'

    def redraw(self):
        cv = self.cv; cv.delete('all'); self.placed = []
        f = self.app.base_font[0]
        z = self.scale / max(1e-9, self._fit_scale())
        mode = self.mode()
        layers = mode != 'sat'                       # drawn layers on top (Map, Satellite + layers)
        if mode == 'map':
            cv.configure(bg=BG)
            for t in LAYERS['tehsil']:
                pts = [v for c in t['coords'] for v in self.w2s(*c)]
                cv.create_polygon(*pts, fill=TEHSIL_FILL.get(t['name'], '#eee'), outline='')
            for t in LAYERS['watercourse']:
                self._line(t['coords'], fill='#86bcd0', width=1)
        else:
            cv.configure(bg='#30363b')
            self._draw_satellite()
        if layers:
            for t in LAYERS['river']:
                self._line(t['coords'], fill='#2a7dab' if mode == 'map' else '#6cc3f0',
                           width=(2 if t['name'] == 'Jindi River' else 3) - (mode != 'map'), smooth=True)
        if self.show_areas.get() and self.area_list:
            self._draw_areas(z)
        if self.show_roads.get() and layers:
            self._draw_roads(z)
        if layers:
            for t in LAYERS['tehsil_boundary']:
                self._line(t['coords'], fill='#7c7f60' if mode == 'map' else 'white', width=1.5, dash=(6, 4))
        for t in LAYERS['district_boundary']:
            if mode == 'map':
                self._line(t['coords'], fill='#8c2232', width=3)
            else:                                     # yellow with dark edge: visible on any photo
                self._line(t['coords'], fill='#1e1e1e', width=5)
                self._line(t['coords'], fill='#ffd400', width=2.5)
        if mode == 'map':
            for nm, lo, la in NEIGHBOURS:
                x, y = self.w2s(lo, la)
                cv.create_text(x, y, text=nm, fill='#9aa2a8', font=(f, 13, 'bold'))
        towns = []
        if layers:
            dark = mode != 'map'
            for t in LAYERS['tehsil']:
                xs = [c[0] for c in t['coords']]; ys = [c[1] for c in t['coords']]
                off = {'Tangi Tehsil': (0.0, 0.05), 'Shabqadar Tehsil': (-0.02, -0.03), 'Charsadda Tehsil': (0.06, 0.0)}.get(t['name'], (0, 0))
                x, y = self.w2s(sum(xs) / len(xs) + off[0], sum(ys) / len(ys) + off[1])
                self._label(x, y, t['name'].upper(), fill='white' if dark else '#6f7457',
                            halo='#222' if dark else 'white', font=(f, 12 if z < 2 else 15, 'bold'), anchor='center')
            for t in LAYERS['river']:
                c = t['coords'][int(len(t['coords']) * 0.42)]
                x, y = self.w2s(*c)
                self._label(x + 6, y, t['name'], fill='#1d6a93', font=(f, 9, 'italic'))
            for kind, r, fs, wt in [('settlement', 2.5, 9, 'normal'), ('tehsil_hq', 4.5, 11, 'bold'), ('district_hq', 6, 12, 'bold')]:
                for t in LAYERS[kind]:
                    x, y = self.w2s(*t['coords'])
                    cv.create_oval(x - r, y - r, x + r, y + r, fill='#8c2232' if kind == 'district_hq' else '#1e2b2a', outline='white')
                    towns.append((x, y, r, t['name'], (f, fs, wt)))
        if self.route:
            self._draw_route_static()       # under the station symbols; the car is drawn on top later

        # police units from the database
        show_post_names = self.post_names.get() or z >= 2.5
        units = sorted(self.app.units.values(), key=lambda u: (u['kind'] == 'Headquarters', u['kind'] == 'Police station'))
        labels_ps, labels_post, labels_hq = [], [], []
        for u in units:
            if u['lat'] is None:
                continue
            is_post = u['kind'] in ('Police post', 'Check post')
            if is_post and not self.show_posts.get():
                continue
            x, y = self.w2s(u['lon'], u['lat'])
            tag = ('unit', f'u{u["id"]}')
            col = STATUS_COL[self._status(u['id'], u['kind'] == 'Police station')] if self.by_status.get() else BLUE
            if u['id'] == self.selected:
                cv.create_oval(x - 15, y - 15, x + 15, y + 15, outline='#ff6a00', width=3)
            if u['kind'] == 'Headquarters':             # district headquarters: own star symbol, no staffing colour
                r = 11 if z < 2 else 13
                cv.create_polygon(*self._star(x, y, r), fill=HQ_COL, outline='white', width=1.5, tags=tag)
                labels_hq.append((x, y, r, u['name'], tag))
            elif is_post:
                r = 4.5 if z < 2 else 6
                hollow = u['kind'] == 'Check post'
                cv.create_polygon(*self._shield(x, y, r), fill='white' if hollow else col, outline=col if hollow else 'white',
                                  width=2 if hollow else 1, tags=tag)
                if show_post_names:
                    labels_post.append((x, y, r, u['name'], tag))
            else:
                r = 8 if u['kind'] == 'Police station' else 6
                cv.create_polygon(*self._shield(x, y, r), fill=col, outline='white', width=1.5, tags=tag)
                labels_ps.append((x, y, r, u['name'], tag))
        # register marker footprints so labels do not cover symbols
        for it in cv.find_withtag('unit'):
            self.placed.append(cv.bbox(it))
        for x, y, r, nm, tag in labels_hq:
            self._place(x, y, r, nm, HQ_COL, (f, 10 if z < 2 else 11, 'bold'), tag, force=True)
        for x, y, r, nm, tag in labels_ps:
            self._place(x, y, r, nm, BLUE, (f, 9 if z < 2 else 10, 'bold'), tag, force=True)
        for x, y, r, nm, font in towns:
            self._place(x, y, r, nm, '#1e2b2a', font, force=font[1] >= 11)
        for x, y, r, nm, tag in labels_post:
            self._place(x, y, r, nm, BLUE, (f, 8), tag)
        if self.pin:
            px, py = self.w2s(*self.pin)
            cv.create_polygon(px, py, px - 7, py - 15, px + 7, py - 15, fill='#c0392b', outline='white', width=1.5, tags='pin')
            cv.create_oval(px - 10, py - 32, px + 10, py - 12, fill='#c0392b', outline='white', width=2, tags='pin')
            cv.create_oval(px - 4, py - 26, px + 4, py - 18, fill='white', outline='', tags='pin')
        if self.route:
            self._draw_dynamic()
        self._furniture()

    def _prep_roads(self):
        """Project every road piece once; keep its bounding box for fast culling."""
        self.road_items = {c: [] for c in ROAD_ORDER}
        for (_, _, c, _, pts, _) in self.net.edges:
            xy = [v for p in pts for v in proj(*p)]
            xs, ys = xy[0::2], xy[1::2]
            self.road_items.setdefault(c, []).append((min(xs), min(ys), max(xs), max(ys), xy))

    def _draw_roads(self, z):
        cv = self.cv; sc = self.scale; ox, oy = self.ox, self.oy
        w, h = cv.winfo_width(), cv.winfo_height()
        vx0, vy0 = (-ox) / sc, (-oy) / sc; vx1, vy1 = (w - ox) / sc, (h - oy) / sc
        grow = min(2.0, 1 + 0.12 * z)
        for c in ROAD_ORDER:
            casing, col, wd, zmin = ROAD_STYLE[c]
            if z < zmin:
                continue
            wd *= grow
            vis = [it[4] for it in self.road_items.get(c, ()) if it[2] >= vx0 and it[0] <= vx1 and it[3] >= vy0 and it[1] <= vy1]
            lines = [[v * sc + (ox if i % 2 == 0 else oy) for i, v in enumerate(xy)] for xy in vis]
            if casing:
                for ln in lines:
                    cv.create_line(*ln, fill=casing, width=wd + 2, capstyle='round', joinstyle='round', tags='road')
            for ln in lines:
                cv.create_line(*ln, fill=col, width=wd, capstyle='round', joinstyle='round', tags='road')

    # ------------------------------------------------------------------ satellite imagery
    def _saved_base(self):
        u = self.app.db.user['username'] if self.app.db.user else ''
        v = self.app.db.get_setting(f'map_base:{u}', 'map')
        return v if v in dict(BASE_CHOICES) else 'map'

    def mode(self):
        m = self.base.get()
        return m if (m == 'map' or Image is not None) else 'map'

    def tile_root(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.app.db.path)), 'tiles')

    def set_base(self):
        if self.base.get() != 'map' and Image is None:
            self.base.set('map')
            messagebox.showinfo('Satellite', 'Satellite imagery needs the Pillow package.\n\n'
                                'Run run_app.bat once (it installs it), or: python -m pip install pillow', parent=self)
            return
        u = self.app.db.user['username'] if self.app.db.user else ''
        try:                                          # a personal display choice - any role may change it
            self.app.db._put_setting(f'map_base:{u}', self.base.get()); self.app.db.con.commit()
        except Exception:
            pass
        self.redraw()

    def reload_satellite(self):
        if self.sat:
            self.sat.close()
        self.sat = None; self._ph = {}
        self.redraw()

    def _sat_cache(self):
        src = sat_tiles.load_source(self.app.db)
        if self.sat is None or self.sat.source != src:
            if self.sat:
                self.sat.close()
            self.sat = sat_tiles.TileCache(self.tile_root(), src); self._ph = {}
            import threading
            threading.Thread(target=sat_tiles.prune_cache, args=(self.tile_root(),), daemon=True).start()
        return self.sat

    def _draw_satellite(self):
        c = self._sat_cache(); cv = self.cv
        w, h = max(cv.winfo_width(), 50), max(cv.winfo_height(), 50)
        z = sat_tiles.zoom_for(self.scale * KX, c.source['max_zoom'])
        lon0, lat0 = self.s2w(0, 0); lon1, lat1 = self.s2w(w, h)
        while True:
            tx0, ty0 = sat_tiles.tile_xy(lon0, lat0, z); tx1, ty1 = sat_tiles.tile_xy(lon1, lat1, z)
            if (int(tx1) - int(tx0) + 1) * (int(ty1) - int(ty0) + 1) <= 140 or z <= 3:
                break
            z -= 1
        cx, cy = (tx0 + tx1) / 2, (ty0 + ty1) / 2
        keys = sorted(((z, x, y) for x in range(int(tx0), int(tx1) + 1) for y in range(int(ty0), int(ty1) + 1)),
                      key=lambda k: (k[1] + 0.5 - cx) ** 2 + (k[2] + 0.5 - cy) ** 2)
        need, ph_new = [], {}
        for k in keys:
            _, x, y = k
            X0, Y0 = self.w2s(sat_tiles.tile_lon(x, z), sat_tiles.tile_lat(y, z))          # exact tile corners
            X1, Y1 = self.w2s(sat_tiles.tile_lon(x + 1, z), sat_tiles.tile_lat(y + 1, z))
            ix0, iy0, ix1, iy1 = round(X0), round(Y0), round(X1), round(Y1)
            W, H = ix1 - ix0, iy1 - iy0
            if W <= 0 or H <= 0:
                continue
            im = c.cached(k); tag = 0
            if im is None:
                need.append(k)
                for d in range(1, 7):                  # meanwhile show an enlarged part of a coarser tile
                    a = (z - d, x >> d, y >> d)
                    aim = c.cached(a) if a[0] >= 0 else None
                    if aim is not None:
                        s = sat_tiles.TILE / 2 ** d
                        ox, oy = (x - (a[1] << d)) * s, (y - (a[2] << d)) * s
                        im = aim.crop((round(ox), round(oy), round(ox + s), round(oy + s))); tag = d
                        break
            if im is None:
                continue
            pk = (k, W, H, tag)
            ph = self._ph.get(pk)
            if ph is None:
                ph = ImageTk.PhotoImage(im.resize((W, H), Image.BILINEAR), master=cv)
            ph_new[pk] = ph
            cv.create_image(ix0, iy0, anchor='nw', image=ph, tags='sat')
        self._ph = ph_new
        self._sat_need = set(need)
        c.want(need)
        if need and self._poll_job is None:
            self._poll_job = self.after(250, self._poll_tiles)

    def _poll_tiles(self):
        self._poll_job = None
        if self.mode() == 'map' or not self.sat:
            return
        got = self.sat.take_done()
        if got and not self.drag:
            self.redraw()                              # schedules the next poll if tiles are still missing
        elif self._sat_need:
            self._poll_job = self.after(400 if got else 250, self._poll_tiles)

    def _sat_note(self):
        c = self.sat
        if not c or not self._sat_need:
            return ''
        if c.errors and not c.busy():
            return ('No satellite imagery: no internet, and this area is not saved on this PC.\n'
                    'Connect to the internet, or switch to Map.' if c.ok == 0
                    else 'Some satellite imagery could not be loaded – showing what is saved.')
        return f'Loading satellite imagery… ({len(self._sat_need)} tiles)'

    # ------------------------------------------------------------------ official station boundaries
    def load_areas(self):
        self.area_list = areas.load(self.app.db)
        return self.area_list

    def _toggle_areas(self):
        if self.show_areas.get() and not self.load_areas():
            self.show_areas.set(False)
            messagebox.showinfo('Station boundaries',
                                'No official police-station boundaries have been imported yet.\n\n'
                                'An administrator can import them from a GeoJSON, KML or shapefile under\n'
                                'Settings → Import police station boundaries…\n\n'
                                'Boundaries are never estimated by the app.', parent=self)
        self.redraw()

    def _draw_areas(self, z):
        cv = self.cv; f = self.app.base_font[0]
        for i, a in enumerate(self.area_list):
            col = AREA_COLS[i % len(AREA_COLS)]
            for ring in a['rings']:
                pts = [v for c in ring for v in self.w2s(*c)]
                if len(pts) >= 6:
                    cv.create_polygon(*pts, fill=col, outline='#555', width=1, stipple='gray50', tags='area')
        for a in self.area_list:
            x, y = self.w2s(*a['label_pt'])
            u = self.app.units.get(a['unit_id'])
            if u:
                self._label(x, y, u['name'].replace('PS ', '') + ' area', fill='#444', font=(f, 8, 'italic'), anchor='center')

    @staticmethod
    def _star(x, y, r):
        pts = []
        for i in range(10):
            a = math.radians(-90 + 36 * i); rr = r if i % 2 == 0 else r * 0.45
            pts += [x + rr * math.cos(a), y + rr * math.sin(a)]
        return pts

    @staticmethod
    def _shield(x, y, r):
        return [x - r, y - r, x + r, y - r, x + r, y + 0.1 * r, x, y + 1.25 * r, x - r, y + 0.1 * r]

    def _fit_scale(self):
        x0, y0, x1, y1 = self.bounds
        return 0.92 * min(max(self.cv.winfo_width(), 50) / (x1 - x0), max(self.cv.winfo_height(), 50) / (y1 - y0))

    def _furniture(self):
        cv = self.cv; f = self.app.base_font[0]
        w, h = cv.winfo_width(), cv.winfo_height()
        # scale bar
        px_per_km = self.scale / KM_PER_DEG
        km = next((k for k in (0.5, 1, 2, 5, 10, 20, 50) if k * px_per_km >= 70), 50)
        L = km * px_per_km; x0, y0 = 16, h - 22
        cv.create_rectangle(x0 - 6, y0 - 22, x0 + L + 40, y0 + 10, fill='white', outline='', stipple='gray75')
        cv.create_rectangle(x0, y0, x0 + L / 2, y0 + 5, fill='#1e2b2a', outline='#1e2b2a')
        cv.create_rectangle(x0 + L / 2, y0, x0 + L, y0 + 5, fill='white', outline='#1e2b2a')
        cv.create_text(x0, y0 - 9, text='0', font=(f, 8)); cv.create_text(x0 + L, y0 - 9, text=f'{km:g} km', font=(f, 8))
        # north arrow
        cv.create_polygon(w - 30, 18, w - 38, 42, w - 30, 36, w - 22, 42, fill='#1e2b2a')
        cv.create_text(w - 30, 52, text='N', font=(f, 11, 'bold'))
        # legend
        if self.by_status.get() and not self.route:     # legend hidden while a route is shown
            items = [(STATUS_COL[k], STATUS_TXT[k]) for k in ('full', 'some', 'many', 'none')]
            lx, ly = 16, 14
            hq = any(u['kind'] == 'Headquarters' for u in self.app.units.values())
            cv.create_rectangle(lx - 8, ly - 8, lx + 235, ly + 22 * len(items) + 30 + 18 * hq, fill='white', outline='#b9c1c9')
            cv.create_text(lx, ly + 2, text='Staffing (posted vs sanctioned)', anchor='w', font=(f, 9, 'bold'))
            for i, (c, t) in enumerate(items):
                yy = ly + 24 + i * 22
                cv.create_polygon(*self._shield(lx + 7, yy, 6), fill=c, outline='white')
                cv.create_text(lx + 20, yy, text=t, anchor='w', font=(f, 9))
            yy = ly + 24 + len(items) * 22
            cv.create_text(lx, yy, text='Large = PS (incl. posts)  small = PP, hollow = CP', anchor='w', font=(f, 7), fill='#5d6463')
            if any(u['kind'] == 'Headquarters' for u in self.app.units.values()):
                yy += 18
                cv.create_polygon(*self._star(lx + 7, yy, 8), fill=HQ_COL, outline='white')
                cv.create_text(lx + 20, yy, text='District headquarters (DPO Office)', anchor='w', font=(f, 9))
        mode = self.mode()
        if mode == 'map':
            foot = 'Base map: DPO draft (not an official survey boundary)\nRoads © OpenStreetMap contributors'
        else:
            foot = self.sat.source['attribution'] if self.sat else ''
            if mode == 'hybrid':
                foot += '\nLayers: DPO draft map · Roads © OpenStreetMap contributors'
            note = self._sat_note()
            if note:
                t = cv.create_text(w // 2, h - 54, text=note, font=(f, 9, 'bold'), fill='white', anchor='s', justify='center')
                bb = cv.bbox(t); r = cv.create_rectangle(bb[0] - 8, bb[1] - 4, bb[2] + 8, bb[3] + 4, fill='#1e1e1e', outline='')
                cv.tag_lower(r, t)
        tid = cv.create_text(w - 8, h - 6, text=foot, anchor='se', justify='right', font=(f, 7),
                             fill='#6b737a' if mode == 'map' else 'white')
        if mode != 'map':                               # dark band so the credit is readable on the photo
            bb = cv.bbox(tid); r = cv.create_rectangle(bb[0] - 4, bb[1] - 2, bb[2] + 4, bb[3] + 2, fill='#000', outline='', stipple='gray50')
            cv.tag_lower(r, tid)

    # ------------------------------------------------------------------ interaction
    def _uid_at(self, x, y):
        for item in reversed(self.cv.find_overlapping(x - 3, y - 3, x + 3, y + 3)):
            for t in self.cv.gettags(item):
                if t.startswith('u') and t[1:].isdigit():
                    return int(t[1:])
        return None

    def _press(self, e):
        self.drag = (e.x, e.y, self.ox, self.oy, False)

    def _motion_drag(self, e):
        if not self.drag:
            return
        x0, y0, ox, oy, moved = self.drag
        if moved or abs(e.x - x0) + abs(e.y - y0) > 4:
            nx, ny = ox + e.x - x0, oy + e.y - y0
            self.cv.move('all', nx - self.ox, ny - self.oy)      # fast: shift what is drawn; full redraw on release
            self.ox, self.oy = nx, ny; self.fitted = False
            self.drag = (x0, y0, ox, oy, True)

    def _release(self, e):
        if self.drag and self.drag[4]:
            self.redraw()
        elif self.drag and self.pin_mode:
            self._end_pin_mode(); self.set_pin(*self.s2w(e.x, e.y))
        elif self.drag:
            uid = self._uid_at(e.x, e.y)
            self.select(uid)
        self.drag = None

    def _double(self, e):
        uid = self._uid_at(e.x, e.y)
        if uid:
            self.select(uid); self.open_selected()

    def _motion(self, e):
        lon, lat = self.s2w(e.x, e.y)
        self.coord['text'] = f'{lat:.5f} N, {lon:.5f} E'
        uid = self._uid_at(e.x, e.y)
        self.cv.configure(cursor='crosshair' if self.pin_mode else 'hand2' if uid else 'fleur')
        if uid != self.hover:
            self.hover = uid
            self.cv.delete('tip')
            if uid:
                u = self.app.units[uid]
                _, s, p, v = self._unit_stats(uid, u['kind'] == 'Police station')
                txt = f'{u["name"]}\nSanctioned {s} • Posted {p} • Vacant {v}' if s or p else f'{u["name"]}\nNo strength entered yet'
                t = self.cv.create_text(e.x + 14, e.y + 14, text=txt, anchor='nw', font=(self.app.base_font[0], 9), tags='tip')
                bx = self.cv.bbox(t)
                r = self.cv.create_rectangle(bx[0] - 6, bx[1] - 4, bx[2] + 6, bx[3] + 4, fill='#fffbe6', outline='#c9b458', tags='tip')
                self.cv.tag_lower(r, t)

    def select(self, uid, from_tree=False):
        self.selected = uid
        self._set_info(uid)
        self.redraw()
        if uid and not from_tree:
            self.app.select_unit(uid, switch_tab=False)

    def open_selected(self):
        if self.selected:
            self.app.select_unit(self.selected, switch_tab=True)

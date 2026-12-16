"""Screens added in v3: Resources tab (vehicles / weapons / equipment), Duty roster tab, Dashboard tab, and the
dialogs for road speeds, station-boundary import, item and duty types, and language."""
import datetime as dt
import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import areas
import urdu
from ext_db import ITEM_CATEGORIES
from routing import CLASS_TEXT, DEFAULT_KMH
from urdu import T

BLUE = '#1f3a93'; RED = '#c0392b'; MUTED = '#5d6463'; LIGHT = '#eef1f8'
S1, S2 = '#257de0', '#f47230'          # chart series (validated categorical slots 1-2)
TXT, TXT2, GRIDC = '#191919', '#666666', '#e3e6ea'


def _center(w, parent):
    w.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - w.winfo_width()) // 2
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - w.winfo_height()) // 3)
    w.geometry(f'+{max(0, x)}+{max(0, y)}')


def _dialog(app, title):
    w = tk.Toplevel(app); w.title(title); w.transient(app); w.grab_set()
    f = ttk.Frame(w, padding=14); f.pack(fill='both', expand=True)
    w.bind('<Escape>', lambda e: w.destroy())
    return w, f


def _single_unit(app):
    return app.sel_unit if isinstance(app.sel_unit, int) else None


# ====================================================================================== Resources tab
class ResourcesTab(ttk.Frame):
    COLS = ['Category', 'Item', 'Sanctioned', 'Held', 'Serviceable', 'Unserviceable', 'Shortage', 'Surplus', 'Remarks']

    def __init__(self, parent, app):
        super().__init__(parent, padding=8)
        self.app = app
        bar = ttk.Frame(self); bar.pack(fill='x', pady=(0, 6))
        self.edit_btn = app._g(ttk.Button(bar, text='Edit numbers…', style='Accent.TButton', command=self.edit), 'edit_resources')
        self.edit_btn.pack(side='left')
        app._g(ttk.Button(bar, text='Print statement (PDF)…', command=lambda: app.reports_dialog('resources')), 'reports').pack(side='left', padx=6)
        ttk.Label(bar, text='  Show').pack(side='left')
        self.cat = tk.StringVar(value='All categories')
        cb = ttk.Combobox(bar, textvariable=self.cat, values=['All categories'] + ITEM_CATEGORIES, state='readonly', width=18)
        cb.pack(side='left', padx=4); cb.bind('<<ComboboxSelected>>', lambda e: self.refresh())
        app._g(ttk.Button(bar, text='Item list…', command=lambda: ItemTypesDialog(app)), 'edit_resources').pack(side='right')
        self.tree = app._grid_tree(self, [T(c) for c in self.COLS], [130, 280, 105, 90, 110, 125, 95, 90, 200])
        self.tree.bind('<Double-1>', lambda e: self.edit(self.tree.identify_row(e.y)))
        self.note = ttk.Label(self, text='', style='Muted.TLabel'); self.note.pack(anchor='w', pady=(6, 0))

    def refresh(self):
        ids = self.app.selected_unit_ids()
        cat = None if self.cat.get() == 'All categories' else self.cat.get()
        rows = self.app.db.resources(ids, cat)
        uid = _single_unit(self.app)
        t = self.tree; t.delete(*t.get_children())
        tot = [0] * 6
        for i, r in enumerate(rows):
            rem = self.app.db.get_unit_item(uid, r['item_id'])['remarks'] if uid and len(ids or []) == 1 else ''
            vals = [r['sanctioned'], r['held'], r['serviceable'], r['unserviceable'], r['shortage'], r['surplus']]
            tags = (['odd'] if i % 2 else []) + (['vac'] if r['shortage'] or r['unserviceable'] else [])
            t.insert('', 'end', iid=f'i{r["item_id"]}', values=[r['category'], r['item']] +
                     [v if v else '–' for v in vals] + [rem], tags=tags)
            tot = [a + b for a, b in zip(tot, vals)]
        t.insert('', 'end', iid='total', values=['', 'TOTAL'] + tot + [''], tags=('total',))
        self.note['text'] = ('Totals combine several units – select one police station, post or office to edit its numbers.'
                             if not uid else
                             'Showing this police station plus its posts; editing changes the police station itself only.'
                             if len(ids) > 1 else 'Double-click an item to edit it. Serviceable = held − unserviceable.')

    def edit(self, iid=None):
        uid = _single_unit(self.app)
        if not uid:
            messagebox.showinfo('Resources', 'Select one police station, post or office on the left first.', parent=self); return
        if not self.app.db.can('edit_resources'):
            return
        only = int(iid[1:]) if iid and iid.startswith('i') else None
        cat = None if self.cat.get() == 'All categories' else self.cat.get()
        items = [it for it in self.app.db.item_types(cat) if only is None or it['id'] == only]
        u = self.app.units[uid]
        w, f = _dialog(self.app, f'Vehicles / weapons / equipment – {u["name"]}')
        ttk.Label(f, text=u['name'], style='Head.TLabel').grid(row=0, column=0, columnspan=6, sticky='w')
        ttk.Label(f, text='Unserviceable = held but out of order. Leave 0 where the station has none.', style='Muted.TLabel').grid(
            row=1, column=0, columnspan=6, sticky='w', pady=(0, 8))
        canvas = tk.Canvas(f, highlightthickness=0, height=min(460, 34 * len(items) + 30), width=760)
        sb = ttk.Scrollbar(f, command=canvas.yview); canvas.configure(yscrollcommand=sb.set)
        canvas.grid(row=2, column=0, columnspan=6, sticky='nsew'); sb.grid(row=2, column=6, sticky='ns')
        inner = ttk.Frame(canvas); canvas.create_window(0, 0, window=inner, anchor='nw')
        for j, h in enumerate(['Item', 'Sanctioned', 'Held', 'Unserviceable', 'Remarks']):
            ttk.Label(inner, text=h, font=(self.app.base_font[0], 10, 'bold')).grid(row=0, column=j, padx=4, sticky='w')
        V = {}
        for i, it in enumerate(items, 1):
            cur = self.app.db.get_unit_item(uid, it['id'])
            ttk.Label(inner, text=f'{it["name"]}  ({it["category"]})').grid(row=i, column=0, sticky='w', padx=4, pady=2)
            vs = [tk.StringVar(value=str(cur[k])) for k in ('sanctioned', 'held', 'unserviceable')] + [tk.StringVar(value=cur['remarks'])]
            for j, v in enumerate(vs[:3], 1):
                ttk.Spinbox(inner, from_=0, to=9999, textvariable=v, width=7).grid(row=i, column=j, padx=4)
            ttk.Entry(inner, textvariable=vs[3], width=28).grid(row=i, column=4, padx=4)
            V[it['id']] = (it, vs)
        inner.update_idletasks(); canvas.configure(scrollregion=canvas.bbox('all'))
        msg = ttk.Label(f, text='', foreground=RED); msg.grid(row=3, column=0, columnspan=6, sticky='w')

        def save():
            try:
                for iid_, (it, vs) in V.items():
                    self.app.db.set_unit_item(uid, iid_, *[v.get() for v in vs], commit=False)
                self.app.db.con.commit()
            except (ValueError, PermissionError) as e:
                self.app.db.con.rollback(); msg.configure(text=f'{it["name"]}: {e}'); return
            w.destroy(); self.refresh()
        b = ttk.Frame(f); b.grid(row=4, column=0, columnspan=6, sticky='e', pady=(10, 0))
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save', style='Accent.TButton', command=save).pack(side='right', padx=6)
        _center(w, self.app)


class ItemTypesDialog:
    def __init__(self, app):
        self.app = app
        w, f = _dialog(app, 'Vehicles / weapons / equipment items')
        self.w = w
        ttk.Label(f, text='Item list used at every station. Urdu names are used in Urdu reports.', style='Muted.TLabel').pack(anchor='w')
        fr = ttk.Frame(f); fr.pack(fill='both', expand=True, pady=6)
        self.t = ttk.Treeview(fr, columns=('cat', 'name', 'short', 'ur'), show='headings', height=16)
        for c, h, wd in (('cat', 'Category', 130), ('name', 'Item', 260), ('short', 'Short', 90), ('ur', 'Urdu name', 200)):
            self.t.heading(c, text=h); self.t.column(c, width=wd)
        self.t.pack(side='left', fill='both', expand=True)
        b = ttk.Frame(f); b.pack(fill='x')
        ttk.Button(b, text='+ Add item', command=self.add).pack(side='left')
        ttk.Button(b, text='Urdu name…', command=self.urdu).pack(side='left', padx=6)
        ttk.Button(b, text='Delete', command=self.delete).pack(side='left')
        ttk.Button(b, text='Close', command=w.destroy).pack(side='right')
        self.fill(); _center(w, app)

    def fill(self):
        self.t.delete(*self.t.get_children())
        for it in self.app.db.item_types():
            self.t.insert('', 'end', iid=str(it['id']), values=(it['category'], it['name'], it['short'], urdu.ui(it['name_ur'] or '')))

    def add(self):
        w, f = _dialog(self.w, 'Add item')
        v = {k: tk.StringVar() for k in ('cat', 'name', 'short', 'ur')}; v['cat'].set(ITEM_CATEGORIES[0])
        for i, (k, lab) in enumerate((('cat', 'Category'), ('name', 'Item name'), ('short', 'Short form'), ('ur', 'Urdu name (optional)'))):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=3)
            wd = ttk.Combobox(f, textvariable=v[k], values=ITEM_CATEGORIES, state='readonly', width=30) if k == 'cat' else \
                ttk.Entry(f, textvariable=v[k], width=32)
            wd.grid(row=i, column=1, padx=8, pady=3)
        def ok():
            try:
                self.app.db.add_item_type(v['cat'].get(), v['name'].get(), v['short'].get(), v['ur'].get())
            except (ValueError, PermissionError) as e:
                messagebox.showerror('Items', str(e), parent=w); return
            w.destroy(); self.fill(); self.app.res_tab.refresh()
        ttk.Button(f, text='Add', style='Accent.TButton', command=ok).grid(row=5, column=1, sticky='e', pady=8)

    def urdu(self):
        s = self.t.selection()
        if s:
            ask_urdu(self.w, self.app.db, 'item_types', int(s[0]), self.fill)

    def delete(self):
        s = self.t.selection()
        if s and messagebox.askyesno('Items', 'Delete this item from the list?', parent=self.w):
            try:
                self.app.db.delete_item_type(int(s[0]))
            except (ValueError, PermissionError) as e:
                messagebox.showerror('Items', str(e), parent=self.w); return
            self.fill(); self.app.res_tab.refresh()


def ask_urdu(parent, db, table, row_id, done):
    r = db.con.execute(f'SELECT name, name_ur FROM {table} WHERE id=?', (row_id,)).fetchone()
    w, f = _dialog(parent, 'Urdu name')
    ttk.Label(f, text=r['name'], style='Head.TLabel').pack(anchor='w')
    ttk.Label(f, text='Type the Urdu name (Urdu keyboard). It is used in Urdu reports.', style='Muted.TLabel').pack(anchor='w', pady=(0, 6))
    v = tk.StringVar(value=r['name_ur'] or '')
    e = ttk.Entry(f, textvariable=v, width=40, justify='right', font=('Segoe UI', 12)); e.pack(fill='x'); e.focus_set()
    def ok():
        try:
            db.set_urdu_name(table, row_id, v.get())
        except PermissionError as ex:
            messagebox.showerror('Urdu name', str(ex), parent=w); return
        w.destroy(); done()
    ttk.Button(f, text='Save', style='Accent.TButton', command=ok).pack(anchor='e', pady=(8, 0))


# ====================================================================================== Duty roster tab
class RosterTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=8)
        self.app = app
        bar = ttk.Frame(self); bar.pack(fill='x', pady=(0, 6))
        ttk.Label(bar, text=T('Date')).pack(side='left')
        ttk.Button(bar, text='◀', width=3, command=lambda: self.shift(-1)).pack(side='left', padx=(6, 0))
        self.date = tk.StringVar(value=dt.date.today().isoformat())
        de = ttk.Entry(bar, textvariable=self.date, width=12, justify='center'); de.pack(side='left', padx=2)
        de.bind('<Return>', lambda e: self.refresh())
        ttk.Button(bar, text='▶', width=3, command=lambda: self.shift(1)).pack(side='left')
        ttk.Button(bar, text='Today', command=lambda: (self.date.set(dt.date.today().isoformat()), self.refresh())).pack(side='left', padx=6)
        self.day_lbl = ttk.Label(bar, text='', style='Muted.TLabel'); self.day_lbl.pack(side='left', padx=6)
        bar2 = ttk.Frame(self); bar2.pack(fill='x', pady=(0, 6))
        app._g(ttk.Button(bar2, text='+ Add duty', style='Accent.TButton', command=lambda: self.duty_dialog(None)), 'edit_roster').pack(side='left')
        app._g(ttk.Button(bar2, text='Edit', command=self.edit_sel), 'edit_roster').pack(side='left', padx=(6, 0))
        app._g(ttk.Button(bar2, text='Delete', command=self.delete_sel), 'edit_roster').pack(side='left', padx=(6, 0))
        app._g(ttk.Button(bar2, text='Copy from previous day', command=self.copy_prev), 'edit_roster').pack(side='left', padx=(6, 0))
        app._g(ttk.Button(bar2, text='Print roster (PDF)…', command=lambda: self.print_('roster')), 'reports').pack(side='left', padx=(16, 0))
        app._g(ttk.Button(bar2, text='Print nakabandi / patrol sheet…', command=lambda: self.print_('naka')), 'reports').pack(side='left', padx=(6, 0))
        app._g(ttk.Button(bar2, text='Duty types…', command=lambda: DutyTypesDialog(app)), 'edit_roster').pack(side='right')
        self.tree = app._grid_tree(self, ['Duty', 'Point / location', 'Time', 'Officers', 'Vehicle', 'Remarks', 'Unit'],
                                   [130, 170, 100, 380, 90, 140, 120])
        self.tree.bind('<Double-1>', lambda e: self.edit_sel())
        self.note = ttk.Label(self, text='', style='Muted.TLabel', wraplength=1000, justify='left'); self.note.pack(anchor='w', pady=(6, 0))

    def _date(self):
        try:
            return dt.date.fromisoformat(self.date.get().strip())
        except ValueError:
            messagebox.showerror('Duty roster', 'Date must be YYYY-MM-DD.', parent=self); return None

    def shift(self, n):
        d = self._date()
        if d:
            self.date.set((d + dt.timedelta(days=n)).isoformat()); self.refresh()

    def refresh(self):
        d = self._date()
        if not d:
            return
        self.day_lbl['text'] = d.strftime('%A')
        t = self.tree; t.delete(*t.get_children())
        uid = _single_unit(self.app)
        if not uid:
            self.note['text'] = 'Select one police station, post or office on the left to see and enter its duty roster.'
            self.rows = []; return
        ids = self.app.selected_unit_ids()
        self.rows = self.app.db.duties(d.isoformat(), ids)
        for i, r in enumerate(self.rows):
            team = ', '.join(f'{m["dshort"]} {m["name"]}' + (f' ({m["belt_no"]})' if m['belt_no'] else '') for m in r['team'])
            tm = f'{r["time_from"]}–{r["time_to"]}' if r['time_from'] or r['time_to'] else ''
            t.insert('', 'end', iid=str(r['id']), values=(r['duty'], r['point'], tm, team, r['vehicle'], r['remarks'], r['unit']),
                     tags=['odd'] if i % 2 else [])
        on = [s for s in self.app.db.staff_list(ids) if s['status'] == 'On duty']
        used = {m['id'] for r in self.rows for m in r['team']}
        free = [s for s in on if s['id'] not in used]
        self.note['text'] = (f'{len(self.rows)} duties  •  {len(used)} officers deployed  •  {len(free)} of {len(on)} on-duty staff '
                             f'not yet given a duty' + (': ' + ', '.join(f'{s["dshort"]} {s["name"]}' for s in free[:12])
                                                        + (' …' if len(free) > 12 else '') if free else ''))

    def _sel(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def edit_sel(self):
        if self._sel() and self.app.db.can('edit_roster'):
            self.duty_dialog(self._sel())

    def delete_sel(self):
        did = self._sel()
        if did and messagebox.askyesno('Duty roster', 'Delete this duty?', parent=self):
            self.app.db.delete_duty(did); self.refresh()

    def copy_prev(self):
        d = self._date(); uid = _single_unit(self.app)
        if not d or not uid:
            return
        prev = (d - dt.timedelta(days=1)).isoformat()
        try:
            n, dropped = self.app.db.copy_duties(prev, d.isoformat(), uid)
        except ValueError as e:
            messagebox.showwarning('Duty roster', str(e), parent=self); return
        messagebox.showinfo('Duty roster', f'{n} duties copied from {prev}.' +
                            (f'\n\nLeft out (no longer on duty here): {", ".join(dropped)}' if dropped else ''), parent=self)
        self.refresh()

    def print_(self, kind):
        d = self._date(); uid = _single_unit(self.app)
        if not d or not uid:
            messagebox.showinfo('Duty roster', 'Select one police station, post or office first.', parent=self); return
        self.app.reports_dialog('roster' if kind == 'roster' else 'naka', date=d.isoformat())

    def duty_dialog(self, duty_id):
        uid = _single_unit(self.app); d = self._date()
        if not uid or not d:
            messagebox.showinfo('Duty roster', 'Select one police station, post or office on the left first.', parent=self); return
        db = self.app.db
        cur = next((r for r in self.rows if r['id'] == duty_id), None) if duty_id else None
        ids = self.app.selected_unit_ids()
        types = db.duty_types(); tnames = [t['name'] for t in types]
        units = [self.app.units[i] for i in ids]
        w, f = _dialog(self.app, 'Edit duty' if cur else 'Add duty')
        V = {k: tk.StringVar() for k in ('type', 'point', 'from', 'to', 'vehicle', 'remarks', 'unit')}
        V['type'].set(cur['duty'] if cur else tnames[0]); V['point'].set(cur['point'] if cur else '')
        V['from'].set(cur['time_from'] if cur else ''); V['to'].set(cur['time_to'] if cur else '')
        V['vehicle'].set(cur['vehicle'] if cur else ''); V['remarks'].set(cur['remarks'] if cur else '')
        V['unit'].set(self.app.units[cur['unit_id']]['name'] if cur else units[0]['name'])
        r = 0
        ttk.Label(f, text=f'{d:%A %d %B %Y}', style='Head.TLabel').grid(row=r, column=0, columnspan=3, sticky='w'); r += 1
        rows = [('type', 'Type of duty', tnames), ('unit', 'Station / post', [u['name'] for u in units]),
                ('point', 'Point / location', None), ('from', 'From (HH:MM)', None), ('to', 'To (HH:MM)', None),
                ('vehicle', 'Vehicle (reg. no. / mobile)', None), ('remarks', 'Remarks', None)]
        for k, lab, vals in rows:
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky='w', pady=3)
            wd = ttk.Combobox(f, textvariable=V[k], values=vals, state='readonly', width=34) if vals else ttk.Entry(f, textvariable=V[k], width=36)
            wd.grid(row=r, column=1, sticky='w', padx=8, pady=3); r += 1
        ttk.Label(f, text='Officers (Ctrl+click to pick several)').grid(row=r, column=0, sticky='nw', pady=3)
        staff = sorted(db.staff_list(ids), key=lambda s: (s['status'] != 'On duty', s['dorder'], s['name']))
        lf = ttk.Frame(f); lf.grid(row=r, column=1, sticky='w', padx=8, pady=3); r += 1
        lb = tk.Listbox(lf, selectmode='extended', width=52, height=12, exportselection=False, font=self.app.base_font)
        sb = ttk.Scrollbar(lf, command=lb.yview); lb.configure(yscrollcommand=sb.set)
        lb.pack(side='left'); sb.pack(side='left', fill='y')
        chosen = {m['id'] for m in cur['team']} if cur else set()
        for i, s in enumerate(staff):
            lb.insert('end', f'{s["dshort"]:<7} {s["name"]}' + (f' ({s["belt_no"]})' if s['belt_no'] else '')
                      + ('' if s['status'] == 'On duty' else f'  – {s["status"]}'))
            if s['status'] != 'On duty':
                lb.itemconfigure(i, foreground='#999999')
            if s['id'] in chosen:
                lb.selection_set(i)
        msg = ttk.Label(f, text='', foreground=RED, wraplength=460, justify='left'); msg.grid(row=r, column=0, columnspan=2, sticky='w'); r += 1

        def save():
            fields = dict(date=d.isoformat(), unit_id=self.app.unit_names.get(V['unit'].get()),
                          duty_type_id=next((t['id'] for t in types if t['name'] == V['type'].get()), None),
                          point=V['point'].get(), time_from=V['from'].get().strip(), time_to=V['to'].get().strip(),
                          vehicle=V['vehicle'].get(), remarks=V['remarks'].get(),
                          staff_ids=[staff[i]['id'] for i in lb.curselection()])
            try:
                db._check_duty(fields)
            except ValueError as e:
                msg.configure(text=str(e)); return
            warns = db.duty_warnings(fields, duty_id)
            if warns and not messagebox.askyesno('Duty roster', 'Please check:\n\n• ' + '\n• '.join(warns) + '\n\nSave anyway?', parent=w):
                return
            try:
                db.save_duty(duty_id, **fields)
            except (ValueError, PermissionError) as e:
                msg.configure(text=str(e)); return
            w.destroy(); self.refresh()
        b = ttk.Frame(f); b.grid(row=r, column=0, columnspan=2, sticky='e', pady=(8, 0))
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save', style='Accent.TButton', command=save).pack(side='right', padx=6)
        _center(w, self.app)


class DutyTypesDialog:
    def __init__(self, app):
        self.app = app
        w, f = _dialog(app, 'Duty types')
        self.w = w
        ttk.Label(f, text='Types marked "sheet" are printed on the nakabandi / patrol duty sheet.', style='Muted.TLabel').pack(anchor='w')
        self.t = ttk.Treeview(f, columns=('name', 'ur', 'sheet'), show='headings', height=14)
        for c, h, wd in (('name', 'Duty type', 220), ('ur', 'Urdu name', 200), ('sheet', 'Sheet', 60)):
            self.t.heading(c, text=h); self.t.column(c, width=wd)
        self.t.pack(fill='both', expand=True, pady=6)
        b = ttk.Frame(f); b.pack(fill='x')
        ttk.Button(b, text='+ Add', command=self.add).pack(side='left')
        ttk.Button(b, text='Urdu name…', command=lambda: self.t.selection() and ask_urdu(w, app.db, 'duty_types', int(self.t.selection()[0]), self.fill)).pack(side='left', padx=6)
        ttk.Button(b, text='Delete', command=self.delete).pack(side='left')
        ttk.Button(b, text='Close', command=w.destroy).pack(side='right')
        self.fill(); _center(w, app)

    def fill(self):
        self.t.delete(*self.t.get_children())
        for d in self.app.db.duty_types():
            self.t.insert('', 'end', iid=str(d['id']), values=(d['name'], urdu.ui(d['name_ur'] or ''), '✓' if d['on_sheet'] else ''))

    def add(self):
        w, f = _dialog(self.w, 'Add duty type')
        n, ur, sh = tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        for i, (lab, v) in enumerate((('Name', n), ('Urdu name (optional)', ur))):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=3)
            ttk.Entry(f, textvariable=v, width=30).grid(row=i, column=1, padx=8)
        ttk.Checkbutton(f, text='Print on nakabandi / patrol sheet', variable=sh).grid(row=2, column=1, sticky='w')
        def ok():
            try:
                self.app.db.add_duty_type(n.get(), ur.get(), sh.get())
            except (ValueError, PermissionError) as e:
                messagebox.showerror('Duty types', str(e), parent=w); return
            w.destroy(); self.fill()
        ttk.Button(f, text='Add', style='Accent.TButton', command=ok).grid(row=3, column=1, sticky='e', pady=8)

    def delete(self):
        s = self.t.selection()
        if s and messagebox.askyesno('Duty types', 'Delete this duty type?', parent=self.w):
            try:
                self.app.db.delete_duty_type(int(s[0]))
            except (ValueError, PermissionError) as e:
                messagebox.showerror('Duty types', str(e), parent=self.w); return
            self.fill()


# ====================================================================================== Dashboard tab
class DashboardTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=8)
        self.app = app
        bar = ttk.Frame(self); bar.pack(fill='x')
        self.scope = ttk.Label(bar, text='', style='Head.TLabel'); self.scope.pack(side='left')
        ttk.Button(bar, text='Refresh', command=self.refresh).pack(side='right')
        self.snap_lbl = ttk.Label(bar, text='', style='Muted.TLabel'); self.snap_lbl.pack(side='right', padx=10)
        self.tiles = ttk.Frame(self); self.tiles.pack(fill='x', pady=8)
        body = ttk.Frame(self); body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=3); body.columnconfigure(1, weight=2); body.rowconfigure(0, weight=1); body.rowconfigure(1, weight=1)
        self.cv_trend = tk.Canvas(body, bg='white', highlightthickness=1, highlightbackground='#d5dae0')
        self.cv_trend.grid(row=0, column=0, sticky='nsew', padx=(0, 6), pady=(0, 6))
        self.cv_ps = tk.Canvas(body, bg='white', highlightthickness=1, highlightbackground='#d5dae0')
        self.cv_ps.grid(row=0, column=1, rowspan=2, sticky='nsew', pady=(0, 6))
        tf = ttk.Frame(body); tf.grid(row=1, column=0, sticky='nsew', padx=(0, 6))
        tv = ttk.Frame(tf); tv.pack(side='right', fill='y', padx=(6, 0))
        self.cv_rank = tk.Canvas(tf, bg='white', highlightthickness=1, highlightbackground='#d5dae0', width=300)
        self.cv_rank.pack(side='left', fill='both', expand=True)
        ttk.Label(tv, text='Month by month (table view)', style='Muted.TLabel').pack(anchor='w')
        self.table = ttk.Treeview(tv, columns=('m', 's', 'p', 'v'), show='headings', height=9)
        for c, h, wd in (('m', 'Month', 75), ('s', 'Sanctioned', 95), ('p', 'Posted', 65), ('v', 'Vacant', 65)):
            self.table.heading(c, text=h); self.table.column(c, width=wd, minwidth=wd, stretch=False, anchor='center')
        self.table.pack(fill='y', expand=True)
        for cv in (self.cv_trend, self.cv_ps, self.cv_rank):
            cv.bind('<Configure>', lambda e: self.draw())
            cv.bind('<Leave>', lambda e, c=cv: c.delete('hover'))
        self.cv_trend.bind('<Motion>', self._trend_hover)
        self.data = None

    def refresh(self):
        db = self.app.db
        ids = self.app.selected_unit_ids()
        self.scope['text'] = self.app.unit_title['text']
        st = db.strength(ids)
        s = sum(r['sanctioned'] for r in st); p = sum(r['posted'] for r in st)
        v = sum(r['vacant'] for r in st); od = sum(r['on_duty'] for r in st)
        trend = db.trend(ids)
        months = db.snapshot_months()
        self.snap_lbl['text'] = (f'Monthly figures saved automatically • first month {months[0]} • last saved {db.get_setting("last_snapshot")}'
                                 if months else 'Monthly figures are saved automatically from today')
        for w_ in self.tiles.winfo_children():
            w_.destroy()
        prev = trend[-2] if len(trend) >= 2 else None
        for label, val, sub in (('Sanctioned', s, ''), ('Posted', p, f'{od} on duty now'),
                                ('Vacant', v, f'{(v / s * 100):.0f} % of sanctioned' if s else 'sanction not entered'),
                                ('Change since last month', (p - prev[2]) if prev else None,
                                 f'posted strength vs {prev[0]}' if prev else 'needs two months of figures')):
            card = tk.Frame(self.tiles, bg='white', highlightthickness=1, highlightbackground='#d5dae0')
            card.pack(side='left', padx=(0, 8), ipadx=14, ipady=6)
            tk.Label(card, text=label, bg='white', fg=TXT2, font=(self.app.base_font[0], 9)).pack(anchor='w', padx=10, pady=(6, 0))
            txt = '–' if val is None else (f'{val:+d}' if label.startswith('Change') else f'{val:,}')
            tk.Label(card, text=txt, bg='white', fg=RED if label == 'Vacant' and val else TXT,
                     font=(self.app.base_font[0], 22, 'bold')).pack(anchor='w', padx=10)
            tk.Label(card, text=sub, bg='white', fg=TXT2, font=(self.app.base_font[0], 8)).pack(anchor='w', padx=10, pady=(0, 6))
        self.table.delete(*self.table.get_children())
        for m, ss, pp, _ in reversed(trend):
            self.table.insert('', 'end', values=(m, ss, pp, max(0, (ss or 0) - (pp or 0))))
        # by police station (whole district or the selected sub-division)
        ps_rows = []
        for u in self.app.units.values():
            if u['parent_id'] is None and u['kind'] == 'Police station':
                uids = [u['id']] + db.children(u['id'])
                if ids is not None and u['id'] not in ids:
                    continue
                stt = db.strength(uids)
                ps_rows.append((u['name'].replace('PS ', ''), sum(r['vacant'] for r in stt), sum(r['sanctioned'] for r in stt)))
        ps_rows.sort(key=lambda x: (-x[1], x[0]))
        rank_rows = sorted(((r['short'], r['vacant'], r['sanctioned']) for r in st if r['sanctioned'] or r['posted']), key=lambda x: -x[1])
        self.data = dict(trend=trend, ps=ps_rows, rank=rank_rows)
        self.draw()

    def draw(self):
        if not self.data:
            return
        self._draw_trend()
        self._draw_bars(self.cv_ps, 'Vacant posts by police station', self.data['ps'])
        self._draw_bars(self.cv_rank, 'Vacant posts by rank', self.data['rank'])

    def _title(self, cv, text):
        cv.create_text(12, 10, text=text, anchor='nw', fill=TXT, font=(self.app.base_font[0], 10, 'bold'))

    def _draw_trend(self):
        cv = self.cv_trend; cv.delete('all')
        f = self.app.base_font[0]
        W, H = cv.winfo_width(), cv.winfo_height()
        self._title(cv, 'Sanctioned and posted strength, month by month')
        tr = self.data['trend']
        if not tr:
            cv.create_text(W / 2, H / 2, text='No monthly figures yet – they are saved automatically each day.', fill=TXT2, font=(f, 10))
            return
        # legend (two series)
        lx = 12
        for col, name in ((S1, 'Sanctioned'), (S2, 'Posted')):
            cv.create_line(lx, 38, lx + 18, 38, fill=col, width=2); cv.create_oval(lx + 5, 34, lx + 13, 42, fill=col, outline='white', width=2)
            t = cv.create_text(lx + 24, 38, text=name, anchor='w', fill=TXT, font=(f, 9)); lx = cv.bbox(t)[2] + 18
        L, R_, T_, B = 52, W - 130, 56, H - 34
        vals = [x for m in tr for x in (m[1] or 0, m[2] or 0)]
        top = max(vals) or 1
        step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000) if top / s <= 5)
        ymax = step * (int(top / step) + 1)
        ys = lambda v: B - (v / ymax) * (B - T_)
        n = len(tr)
        xs = lambda i: (L + R_) / 2 if n == 1 else L + i * (R_ - L) / (n - 1)
        for k in range(0, int(ymax / step) + 1):
            y = ys(k * step)
            cv.create_line(L, y, R_, y, fill=GRIDC)
            cv.create_text(L - 6, y, text=f'{k * step:g}', anchor='e', fill=TXT2, font=(f, 8))
        every = max(1, n // 8)
        for i, m in enumerate(tr):
            if i % every == 0 or i == n - 1:
                cv.create_text(xs(i), B + 12, text=m[0], fill=TXT2, font=(f, 8))
        self._pts = []
        for idx, col, name in ((1, S1, 'Sanctioned'), (2, S2, 'Posted')):
            pts = [(xs(i), ys(m[idx] or 0)) for i, m in enumerate(tr)]
            if len(pts) > 1:
                cv.create_line(*[v for p in pts for v in p], fill=col, width=2, joinstyle='round', capstyle='round')
            for x, y in pts:
                cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill=col, outline='white', width=2)
            x, y = pts[-1]
            cv.create_text(x + 10, y, text=f'{name} {tr[-1][idx] or 0}', anchor='w', fill=TXT, font=(f, 8, 'bold'))
        self._geo = (L, R_, T_, B, xs, ys, n)
        if n == 1:
            cv.create_text((L + R_) / 2, T_ + 4, text='The trend line builds up as each month is saved.', fill=TXT2, font=(f, 8))

    def _trend_hover(self, e):
        cv = self.cv_trend; cv.delete('hover')
        if not self.data or not self.data['trend'] or not getattr(self, '_geo', None):
            return
        L, R_, T_, B, xs, ys, n = self._geo
        if not (L - 20 <= e.x <= R_ + 20 and T_ <= e.y <= B):
            return
        i = min(range(n), key=lambda k: abs(xs(k) - e.x))
        m = self.data['trend'][i]; x = xs(i)
        cv.create_line(x, T_, x, B, fill='#9aa3b5', dash=(3, 3), tags='hover')
        txt = f'{m[0]}\nSanctioned  {m[1] or 0}\nPosted  {m[2] or 0}\nVacant  {max(0, (m[1] or 0) - (m[2] or 0))}'
        tx = x + 12 if x < (L + R_) / 2 else x - 12
        t = cv.create_text(tx, T_ + 8, text=txt, anchor='nw' if x < (L + R_) / 2 else 'ne', fill=TXT,
                           font=(self.app.base_font[0], 9), tags='hover')
        bb = cv.bbox(t)
        r = cv.create_rectangle(bb[0] - 8, bb[1] - 6, bb[2] + 8, bb[3] + 6, fill='white', outline='#c9ced6', tags='hover')
        cv.tag_lower(r, t)

    def _draw_bars(self, cv, title, rows):
        cv.delete('all'); f = self.app.base_font[0]
        W, H = cv.winfo_width(), cv.winfo_height()
        self._title(cv, title)
        if not rows or not any(r[2] for r in rows):
            cv.create_text(W / 2, H / 2, text='Sanctioned strength not entered yet.', fill=TXT2, font=(f, 10)); return
        top = max(r[1] for r in rows) or 1
        L, R_, T_ = 128, W - 80, 38
        bh = max(8, min(18, (H - T_ - 12) / max(1, len(rows)) - 6))
        y = T_
        for name, v, s in rows:
            if y + bh > H - 4:
                cv.create_text(12, y, text=f'… {len(rows) - rows.index((name, v, s))} more', anchor='nw', fill=TXT2, font=(f, 8)); break
            cv.create_text(L - 8, y + bh / 2, text=name, anchor='e', fill=TXT, font=(f, 9))
            w_ = (R_ - L) * v / top
            if v:
                cv.create_rectangle(L, y, L + w_, y + bh, fill=S1, outline='')
            cv.create_text(L + w_ + 6, y + bh / 2, text=f'{v}' + (f' of {s}' if s else ''), anchor='w', fill=TXT2, font=(f, 8))
            hit = cv.create_rectangle(0, y - 3, W, y + bh + 3, fill='', outline='')
            cv.tag_bind(hit, '<Enter>', lambda e, n=name, v=v, s=s, c=cv: self._bar_tip(c, e, n, v, s))
            cv.tag_bind(hit, '<Leave>', lambda e, c=cv: c.delete('hover'))
            y += bh + 6
        cv.create_line(L, T_ - 4, L, y - 2, fill='#9aa3b5')

    def _bar_tip(self, cv, e, name, v, s):
        cv.delete('hover')
        txt = f'{name}\nVacant {v} of {s} sanctioned' + (f' ({v / s * 100:.0f} %)' if s else '')
        t = cv.create_text(min(e.x + 12, cv.winfo_width() - 170), e.y + 12, text=txt, anchor='nw', fill=TXT,
                           font=(self.app.base_font[0], 9), tags='hover')
        bb = cv.bbox(t)
        r = cv.create_rectangle(bb[0] - 6, bb[1] - 4, bb[2] + 6, bb[3] + 4, fill='white', outline='#c9ced6', tags='hover')
        cv.tag_lower(r, t)


# ====================================================================================== dialogs
class SpeedsDialog:
    """Average speeds per road class and the route preference (shortest / fastest)."""

    def __init__(self, app):
        self.app = app
        db = app.db
        try:
            cur = json.loads(db.get_setting('road_speeds') or '{}')
        except ValueError:
            cur = {}
        w, f = _dialog(app, 'Road speeds and route choice')
        ttk.Label(f, text='Assumed average driving speed (km/h)', style='Head.TLabel').grid(row=0, column=0, columnspan=3, sticky='w')
        ttk.Label(f, text='Used for travel times on the map, the nearest-station list and the distance chart.\n'
                          'They are estimates – adjust them to local experience (traffic, road condition).',
                  style='Muted.TLabel', justify='left').grid(row=1, column=0, columnspan=3, sticky='w', pady=(0, 8))
        V = {}
        for i, (k, d) in enumerate(DEFAULT_KMH.items(), 2):
            ttk.Label(f, text=CLASS_TEXT[k]).grid(row=i, column=0, sticky='w', pady=2)
            V[k] = tk.StringVar(value=str(cur.get(k, d)))
            ttk.Spinbox(f, from_=5, to=130, textvariable=V[k], width=6).grid(row=i, column=1, padx=8)
            ttk.Label(f, text=f'default {d}', style='Muted.TLabel').grid(row=i, column=2, sticky='w')
        r = len(DEFAULT_KMH) + 2
        ttk.Separator(f).grid(row=r, column=0, columnspan=3, sticky='ew', pady=8); r += 1
        metric = tk.StringVar(value=db.get_setting('route_metric') or 'km')
        ttk.Label(f, text='Route the car along the').grid(row=r, column=0, sticky='w')
        ttk.Radiobutton(f, text='shortest road distance', variable=metric, value='km').grid(row=r, column=1, columnspan=2, sticky='w'); r += 1
        ttk.Radiobutton(f, text='fastest route (by the speeds above)', variable=metric, value='min').grid(row=r, column=1, columnspan=2, sticky='w'); r += 1

        def save():
            sp = {}
            for k, v in V.items():
                try:
                    x = float(v.get())
                    if not 3 <= x <= 140:
                        raise ValueError
                except ValueError:
                    messagebox.showerror('Road speeds', f'{CLASS_TEXT[k]}: enter a speed between 3 and 140 km/h.', parent=w); return
                sp[k] = x
            try:
                db.set_setting('road_speeds', json.dumps(sp))
                db.set_setting('route_metric', metric.get())
            except PermissionError as e:
                messagebox.showerror('Road speeds', str(e), parent=w); return
            w.destroy()
            if app.map:
                app.map.reload_speeds()
        b = ttk.Frame(f); b.grid(row=r, column=0, columnspan=3, sticky='e', pady=(10, 0))
        ttk.Button(b, text='Restore defaults', command=lambda: [V[k].set(str(d)) for k, d in DEFAULT_KMH.items()]).pack(side='left')
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save', style='Accent.TButton', command=save).pack(side='right', padx=6)
        _center(w, app)


class BoundaryImport:
    """Import official police-station boundaries from a file, with a preview where each area is matched to a station."""

    def __init__(self, app):
        self.app = app
        p = filedialog.askopenfilename(parent=app, title='Official police-station boundaries',
                                       filetypes=[('Boundary files', '*.geojson *.json *.kml *.kmz *.shp *.zip'), ('All files', '*.*')])
        if not p:
            return
        try:
            feats = areas.read_file(p)
        except Exception as e:
            messagebox.showerror('Station boundaries', f'Could not read the file:\n\n{e}', parent=app); return
        ps = sorted((u for u in app.units.values() if u['kind'] == 'Police station'), key=lambda u: u['name'])
        guess = areas.match_units(feats, ps)
        w, f = _dialog(app, 'Import police-station boundaries')
        ttk.Label(f, text=f'{len(feats)} areas found in {p.split("/")[-1].split(chr(92))[-1]}', style='Head.TLabel').pack(anchor='w')
        ttk.Label(f, text='Check that each area is linked to the right police station. Choose "(skip)" for areas that are not '
                          'police-station boundaries.\nOnly boundaries from an official source should be imported – the map '
                          'will show them as the stations\' areas.', style='Muted.TLabel', justify='left').pack(anchor='w', pady=(0, 8))
        fr = ttk.Frame(f); fr.pack(fill='both', expand=True)
        canvas = tk.Canvas(fr, highlightthickness=0, width=640, height=min(420, 32 * len(feats) + 40))
        sb = ttk.Scrollbar(fr, command=canvas.yview); canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side='left', fill='both', expand=True); sb.pack(side='left', fill='y')
        inner = ttk.Frame(canvas); canvas.create_window(0, 0, window=inner, anchor='nw')
        ttk.Label(inner, text='Name in the file', font=(app.base_font[0], 10, 'bold')).grid(row=0, column=0, sticky='w', padx=4)
        ttk.Label(inner, text='Police station', font=(app.base_font[0], 10, 'bold')).grid(row=0, column=1, sticky='w', padx=4)
        names = ['(skip)'] + [u['name'] for u in ps]
        V = []
        for i, (ft, g) in enumerate(zip(feats, guess), 1):
            ttk.Label(inner, text=ft['name'] or f'(area {i}, no name)').grid(row=i, column=0, sticky='w', padx=4, pady=2)
            v = tk.StringVar(value=app.units[g]['name'] if g else '(skip)')
            ttk.Combobox(inner, textvariable=v, values=names, state='readonly', width=30).grid(row=i, column=1, padx=4, pady=2)
            V.append(v)
        inner.update_idletasks(); canvas.configure(scrollregion=canvas.bbox('all'))
        src = tk.StringVar(value='')
        sf = ttk.Frame(f); sf.pack(fill='x', pady=(8, 0))
        ttk.Label(sf, text='Source / authority (e.g. "DPO office notification no. …")').pack(anchor='w')
        ttk.Entry(sf, textvariable=src, width=70).pack(fill='x')

        def save():
            chosen = {}
            for ft, v in zip(feats, V):
                if v.get() == '(skip)':
                    continue
                uid = app.unit_names[v.get()]
                if uid in chosen:
                    chosen[uid] = areas.to_geojson(areas._rings_from_geojson(chosen[uid]) + ft['rings'])
                else:
                    chosen[uid] = areas.to_geojson(ft['rings'])
            if not chosen:
                messagebox.showinfo('Station boundaries', 'No area is linked to a police station.', parent=w); return
            if not src.get().strip():
                messagebox.showinfo('Station boundaries', 'Please record the source / authority of these boundaries.', parent=w); return
            try:
                app.db.save_areas(chosen, f'{src.get().strip()} ({p.split("/")[-1].split(chr(92))[-1]})')
            except PermissionError as e:
                messagebox.showerror('Station boundaries', str(e), parent=w); return
            w.destroy()
            if app.map:
                app.map.load_areas(); app.map.show_areas.set(True); app.map.redraw()
            messagebox.showinfo('Station boundaries', f'{len(chosen)} police-station boundaries saved.', parent=app)
        b = ttk.Frame(f); b.pack(fill='x', pady=(10, 0))
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save boundaries', style='Accent.TButton', command=save).pack(side='right', padx=6)
        _center(w, app)


class LanguageDialog:
    def __init__(self, app):
        db = app.db; me = db.user['username'] if db.user else 'system'
        w, f = _dialog(app, 'Language / زبان')
        lang = tk.StringVar(value=db.get_setting(f'lang:{me}') or 'en')
        shaping = tk.StringVar(value=db.get_setting(f'urdu_shaping:{me}') or 'auto')
        ttk.Label(f, text='Screen language for your account', style='Head.TLabel').grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Radiobutton(f, text='English', variable=lang, value='en').grid(row=1, column=0, sticky='w', pady=2)
        ttk.Radiobutton(f, text=urdu.ui('اردو') + '  (Urdu – menus, tabs, buttons and column headings)', variable=lang, value='ur').grid(
            row=2, column=0, sticky='w', pady=2)
        ttk.Separator(f).grid(row=3, column=0, sticky='ew', pady=8)
        ttk.Label(f, text='Urdu letters on screen', style='Muted.TLabel').grid(row=4, column=0, sticky='w')
        for i, (v, t) in enumerate((('auto', 'Automatic (recommended)'), ('app', 'Join letters in the app (use if letters look separate or reversed)'),
                                    ('system', 'Leave to Windows')), 5):
            ttk.Radiobutton(f, text=t, variable=shaping, value=v).grid(row=i, column=0, sticky='w')
        ttk.Label(f, text='Sample:  ' + urdu.ui('منظور شدہ نفری') + '  ←  should read "manzoor shuda nafri"', style='Muted.TLabel').grid(
            row=8, column=0, sticky='w', pady=(6, 0))

        def ok():
            db._put_setting(f'lang:{me}', lang.get()); db._put_setting(f'urdu_shaping:{me}', shaping.get()); db.con.commit()
            w.destroy(); app.apply_language(rebuild=True)
        b = ttk.Frame(f); b.grid(row=9, column=0, sticky='e', pady=(10, 0))
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Apply', style='Accent.TButton', command=ok).pack(side='right', padx=6)
        _center(w, app)


# ====================================================================================== satellite imagery source
class SatelliteDialog:
    """Where the satellite photos come from: Esri World Imagery (online) or the office's own tiles."""

    def __init__(self, app):
        import os
        import sat_tiles
        self.app = app
        db = app.db
        try:
            cur = json.loads(db.get_setting('sat_source') or '{}')
        except ValueError:
            cur = {}
        w, f = _dialog(app, 'Satellite imagery')
        ttk.Label(f, text='Source of the satellite photos on the map', style='Head.TLabel').grid(row=0, column=0, columnspan=3, sticky='w')
        kind = tk.StringVar(value='custom' if cur.get('url') else 'esri')
        url = tk.StringVar(value=cur.get('url', '')); mz = tk.StringVar(value=str(cur.get('max_zoom', 18)))
        att = tk.StringVar(value=cur.get('attribution', ''))
        ttk.Radiobutton(f, text='Esri World Imagery (internet needed; places already viewed are saved on this PC)',
                        variable=kind, value='esri').grid(row=1, column=0, columnspan=3, sticky='w', pady=(8, 0))
        ttk.Radiobutton(f, text='Our own imagery – tile address or folder:', variable=kind, value='custom').grid(
            row=2, column=0, columnspan=3, sticky='w', pady=(6, 2))
        ttk.Entry(f, textvariable=url, width=70).grid(row=3, column=0, columnspan=3, sticky='we', padx=(22, 0))
        ttk.Label(f, text='Use {z}, {x} and {y}, e.g.  https://gis.example.pk/tiles/{z}/{x}/{y}.jpg   or   D:\\Imagery\\{z}\\{x}\\{y}.jpg\n'
                          'Tiles must be standard 256-pixel Web-Mercator (XYZ / "Google") tiles.',
                  style='Muted.TLabel', justify='left').grid(row=4, column=0, columnspan=3, sticky='w', padx=(22, 0))
        ttk.Label(f, text='Most detailed zoom level').grid(row=5, column=0, sticky='w', padx=(22, 0), pady=(6, 0))
        ttk.Spinbox(f, from_=10, to=21, textvariable=mz, width=5).grid(row=5, column=1, sticky='w', pady=(6, 0))
        ttk.Label(f, text='Credit shown on the map').grid(row=6, column=0, sticky='w', padx=(22, 0), pady=(4, 0))
        ttk.Entry(f, textvariable=att, width=44).grid(row=6, column=1, columnspan=2, sticky='we', pady=(4, 0))

        root = app.map.tile_root() if app.map else os.path.join(os.path.dirname(os.path.abspath(db.path)), 'tiles')
        ttk.Separator(f).grid(row=7, column=0, columnspan=3, sticky='ew', pady=10)
        info = ttk.Label(f, style='Muted.TLabel', justify='left'); info.grid(row=8, column=0, columnspan=2, sticky='w')

        def show_info():
            size, n = sat_tiles.cache_size(root)
            info.configure(text=f'Saved imagery on this PC: {n} tiles, {size / 1048576:.1f} MB (largest kept: '
                                f'{sat_tiles.CACHE_LIMIT_MB} MB)\n{root}')
        show_info()

        def clear():
            if messagebox.askyesno('Satellite imagery', 'Delete the satellite photos saved on this PC?\n'
                                   'They are downloaded again when viewed (internet needed).', parent=w):
                if app.map and app.map.sat:
                    app.map.sat.close(); app.map.sat = None
                sat_tiles.clear_cache(root); show_info()
                if app.map:
                    app.map.redraw()
        ttk.Button(f, text='Delete saved imagery', command=clear).grid(row=8, column=2, sticky='e')

        def save():
            if kind.get() == 'esri':
                val = ''
            else:
                u = url.get().strip()
                if not all(t in u for t in ('{z}', '{x}', '{y}')):
                    messagebox.showerror('Satellite imagery', 'The tile address must contain {z}, {x} and {y}.', parent=w); return
                try:
                    z = int(mz.get())
                    if not 10 <= z <= 21:
                        raise ValueError
                except ValueError:
                    messagebox.showerror('Satellite imagery', 'Most detailed zoom level: a number from 10 to 21.', parent=w); return
                val = json.dumps({'url': u, 'max_zoom': z, 'name': 'Custom imagery',
                                  'attribution': att.get().strip() or 'Imagery: own source'})
            try:
                db.set_setting('sat_source', val)
            except PermissionError as e:
                messagebox.showerror('Satellite imagery', str(e), parent=w); return
            w.destroy()
            if app.map:
                app.map.reload_satellite()
        b = ttk.Frame(f); b.grid(row=9, column=0, columnspan=3, sticky='e', pady=(12, 0))
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save', style='Accent.TButton', command=save).pack(side='right', padx=6)
        _center(w, app)

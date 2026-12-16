"""Charsadda Police Staff Manager – desktop app (Tkinter + SQLite).

Run:  python staff_app.py            (data saved in Documents/CharsaddaPoliceStaff/staff.db)
      python staff_app.py --db FILE  (use another database file)
"""
import datetime as dt
import functools
import os
import subprocess
import sys
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk

import admin_ui
import ops_ui
import sanction_io
import urdu
from urdu import T
from map_view import DistrictMap
from staff_db import NOT_COUNTED, PERM_TEXT, ROLES, STATUSES, UNIT_KINDS, StaffDB

APP = 'Charsadda Police Staff Manager'
VERSION = '3.3'


def needs(perm):
    """Decorator for App actions: refuse politely if the logged-in role lacks the permission."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *a, **k):
            if not self.db.can(perm):
                messagebox.showwarning(APP, f'Your account ({ROLES[self.db.user["role"]]}) is not allowed to {PERM_TEXT[perm]}.',
                                       parent=self)
                return None
            return fn(self, *a, **k)
        return wrapper
    return deco
BLUE = '#1f3a93'; LIGHT = '#eef1f8'; RED = '#b03a2e'; GREEN = '#1b7f3b'; MUTED = '#5d6463'
ALL = 'ALL'


class App(tk.Tk):
    def __init__(self, db):
        super().__init__()
        self.db = db; self.ok = False; self._locked = False; self._guarded = []; self._menu_perms = []
        self.title(f'{APP} – District Charsadda')
        self._style()
        self.withdraw()
        if self.db.user is None and not self._login():
            self.destroy(); return
        self.ok = True
        self.geometry('1360x820'); self.minsize(1100, 650)
        self.sel_unit = ALL
        self.include_posts = tk.BooleanVar(value=True)
        self.apply_language(rebuild=False)
        self._menu(); self._layout()
        self.refresh_all()
        self._apply_permissions()
        self.protocol('WM_DELETE_WINDOW', self.quit_app)
        self.deiconify()
        self._start_backups()
        self._start_idle_lock()

    # ------------------------------------------------------------------ login, roles, locking
    def _login(self, mode='login', username=''):
        if self.db.user_count(active_only=False) == 0:
            d = admin_ui.FirstAdminDialog(self, self.db, APP); self.wait_window(d)
            if not d.done:
                return False
            username = username or d.username
        d = admin_ui.LoginDialog(self, self.db, APP, mode=mode, username=username); self.wait_window(d)
        return d.user is not None

    def apply_language(self, rebuild=True):
        me = self.db.user['username'] if self.db.user else 'system'
        urdu.set_language(self.db.get_setting(f'lang:{me}') or 'en', self.db.get_setting(f'urdu_shaping:{me}') or 'auto')
        if not rebuild:
            return
        sel = self.sel_unit
        for w in list(self.winfo_children()):
            w.destroy()
        self._guarded = []; self._menu_perms = []; self.map = None
        self._menu(); self._layout(); self.refresh_all(); self._apply_permissions()
        if isinstance(sel, int) and sel in self.units:
            self.select_unit(sel)

    def report_callback_exception(self, exc, val, tb):
        if isinstance(val, PermissionError):
            messagebox.showwarning(APP, str(val), parent=self)
        else:
            super().report_callback_exception(exc, val, tb)

    def _g(self, widget, perm):
        """Register a button that is disabled when the role lacks perm."""
        self._guarded.append((widget, perm))
        return widget

    def _apply_permissions(self):
        for w, p in self._guarded:
            w.state(['!disabled'] if self.db.can(p) else ['disabled'])
        for menu, label, p in self._menu_perms:
            menu.entryconfigure(label, state='normal' if self.db.can(p) else 'disabled')
        u = self.db.user
        self.title(f'{APP} – District Charsadda   |   {u["full_name"] or u["username"]} ({ROLES[u["role"]]})')
        self.user_lbl.configure(text=f'👤 {u["username"]} – {ROLES[u["role"]]}')
        self._show_backup_status()

    def _show_backup_status(self):
        self.backup_lbl.configure(text=f'Last backup: {self.db.get_setting("last_backup") or "never"}')

    def _close_dialogs(self):
        for w in self.winfo_children():
            if isinstance(w, tk.Toplevel):
                w.destroy()

    def lock_now(self):
        if self._locked:
            return
        self._locked = True
        me = self.db.user['username']
        hidden = [w for w in self.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()]
        for w in hidden:
            w.withdraw()
        self.withdraw()
        self.db._audit('lock', 'user', self.db.user['id'], me, 'locked (idle or by user)'); self.db.con.commit()
        self.db.user = None
        if not self._login(mode='unlock', username=me):
            self._locked = False; self.quit_app(); return
        if self.db.user['username'].lower() == me.lower():
            for w in hidden:
                w.deiconify()
        else:
            for w in hidden:
                w.destroy()
            self.refresh_all()
        self._apply_permissions(); self.deiconify(); self._locked = False; self._touch()

    def switch_user(self):
        if not messagebox.askyesno(APP, 'Log out and switch to another user?', parent=self):
            return
        self._close_dialogs(); self.withdraw(); self.db.logout()
        if not self._login():
            self.quit_app(); return
        self.sel_unit = ALL; self.refresh_all(); self._apply_permissions(); self.deiconify()

    def change_password(self):
        d = admin_ui.ChangePasswordDialog(self, self.db); self.wait_window(d)
        if d.done:
            messagebox.showinfo(APP, 'Password changed.', parent=self)

    def _touch(self, _=None):
        self._last_activity = time.monotonic()

    def _start_idle_lock(self):
        self._touch()
        for ev in ('<Any-KeyPress>', '<Any-ButtonPress>', '<Motion>', '<MouseWheel>'):
            self.bind_all(ev, self._touch, add='+')
        self._idle_check()

    def _idle_check(self):
        try:
            mins = int(self.db.get_setting('lock_minutes', '15') or 0)
        except ValueError:
            mins = 15
        if mins and not self._locked and self.db.user and time.monotonic() - self._last_activity > mins * 60:
            self.lock_now()
        self.after(20_000, self._idle_check)

    # ------------------------------------------------------------------ automatic backups
    def _start_backups(self):
        self._daily_backup(first=True)

    def _daily_backup(self, first=False):
        try:
            p, warns = self.db.auto_backup('daily')
        except OSError as e:
            p, warns = None, [f'Automatic backup failed: {e}']
        self._show_backup_status()
        try:
            self.db.take_snapshot()             # this month's strength figures for the dashboard trend
        except Exception as e:
            warns = list(warns) + [f'Monthly figures not saved: {e}']
        if warns and first:
            messagebox.showwarning(APP, '\n'.join(warns), parent=self)
        elif warns:
            self.status.set(' / '.join(warns))
        self.after(3_600_000, self._daily_backup)        # check again every hour (covers midnight)

    def quit_app(self):
        try:
            if self.db.user:
                self.db.auto_backup('daily')
                self.db.logout()
        finally:
            self.destroy()

    def after_settings_change(self):
        self._show_backup_status()

    # ------------------------------------------------------------------ admin windows
    @needs('reports')
    def reports_dialog(self, kind=None, date=None):
        admin_ui.ReportsDialog(self, kind, date)

    @needs('settings')
    def satellite_dialog(self):
        ops_ui.SatelliteDialog(self)

    @needs('settings')
    def speeds_dialog(self):
        ops_ui.SpeedsDialog(self)

    @needs('edit_areas')
    def import_areas(self):
        ops_ui.BoundaryImport(self)

    @needs('edit_areas')
    def delete_areas(self):
        n = len(self.db.areas())
        if not n:
            messagebox.showinfo(APP, 'No station boundaries have been imported.', parent=self); return
        if messagebox.askyesno(APP, f'Remove all {n} imported police-station boundaries from the map?', parent=self):
            self.db.delete_areas()
            if self.map:
                self.map.load_areas(); self.map.show_areas.set(False); self.map.redraw()

    @needs('edit_resources')
    def item_types_dialog(self):
        ops_ui.ItemTypesDialog(self)

    @needs('edit_roster')
    def duty_types_dialog(self):
        ops_ui.DutyTypesDialog(self)

    @needs('manage_users')
    def users_window(self):
        admin_ui.UsersWindow(self)

    @needs('view_audit')
    def audit_window(self):
        admin_ui.AuditWindow(self)

    @needs('settings')
    def backup_settings(self):
        admin_ui.BackupSettingsDialog(self)

    @needs('backup')
    def backup_now(self):
        p, warns = self.db.auto_backup('manual'); self._show_backup_status()
        messagebox.showinfo(APP, f'Backup saved:\n{p}' + ('\n\n' + '\n'.join(warns) if warns else ''), parent=self)

    @needs('edit_sanctioned')
    def sanction_template(self):
        p = filedialog.asksaveasfilename(parent=self, defaultextension='.xlsx', filetypes=[('Excel', '*.xlsx')],
                                         initialfile=f'Sanctioned_strength_template_{dt.date.today()}.xlsx')
        if p:
            n = sanction_io.write_template(self.db, p)
            messagebox.showinfo(APP, f'Template saved with {n} units and the current sanctioned numbers.\n\n{p}\n\n'
                                     'Fill in the numbers from the sanction order, save, then use '
                                     '"Import sanctioned strength from Excel".', parent=self)
            admin_ui.open_file(p)

    @needs('edit_sanctioned')
    def sanction_import(self):
        p = filedialog.askopenfilename(parent=self, filetypes=[('Excel or CSV', '*.xlsx *.csv'), ('All files', '*.*')])
        if not p:
            return
        try:
            res = sanction_io.read_sanction_file(self.db, p)
        except Exception as e:
            messagebox.showerror(APP, f'Could not read the file:\n{e}', parent=self); return
        admin_ui.SanctionImportPreview(self, p, res)

    # ------------------------------------------------------------------ look
    def _style(self):
        st = ttk.Style(self)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass
        base = ('Segoe UI', 10) if sys.platform.startswith('win') else ('DejaVu Sans', 10)
        self.option_add('*Font', base)
        st.configure('.', font=base)
        st.configure('Treeview', rowheight=26, font=base)
        st.configure('Treeview.Heading', font=(base[0], 10, 'bold'), background=BLUE, foreground='white')
        st.map('Treeview.Heading', background=[('active', '#2c4fb8')])
        st.configure('Title.TLabel', font=(base[0], 15, 'bold'), foreground='white', background=BLUE)
        st.configure('Sub.TLabel', font=(base[0], 10), foreground='#dfe6ff', background=BLUE)
        st.configure('Head.TLabel', font=(base[0], 13, 'bold'), foreground=BLUE)
        st.configure('Route.TLabel', font=(base[0], 10, 'bold'), foreground=BLUE)
        st.configure('Muted.TLabel', foreground=MUTED)
        st.configure('Accent.TButton', font=(base[0], 10, 'bold'), foreground='white', background=BLUE)
        st.map('Accent.TButton', background=[('disabled', '#a9b3cc'), ('active', '#2c4fb8')], foreground=[('disabled', '#eef1f8')])
        st.configure('TNotebook.Tab', padding=(14, 6), font=(base[0], 10, 'bold'))
        self.base_font = base

    def _menu(self):
        m = tk.Menu(self)

        def add(menu, label, cmd, perm=None, **kw):
            label = T(label)
            menu.add_command(label=label, command=cmd, **kw)
            if perm:
                self._menu_perms.append((menu, label, perm))
        f = tk.Menu(m, tearoff=0)
        add(f, 'Print reports (PDF)…', self.reports_dialog, 'reports', accelerator='Ctrl+P')
        f.add_separator()
        add(f, 'Export everything to Excel…', self.export_excel, 'export_data')
        add(f, 'Export staff list (CSV)…', lambda: self.export_csv(None), 'export_data')
        add(f, 'Import staff from CSV…', self.import_csv, 'import_staff')
        add(f, 'Download CSV import template…', self.csv_template, 'import_staff')
        f.add_separator()
        add(f, 'Back up now', self.backup_now, 'backup')
        add(f, 'Back up to a file…', self.backup, 'backup')
        add(f, 'Automatic backup settings…', self.backup_settings, 'settings')
        add(f, 'Restore from backup…', self.restore, 'restore')
        add(f, 'Open data folder', self.open_folder)
        f.add_separator(); add(f, 'Exit', self.quit_app)
        m.add_cascade(label=T('File'), menu=f)
        s = tk.Menu(m, tearoff=0)
        add(s, 'Designations / ranks…', self.edit_designations, 'edit_designations')
        add(s, 'Add police station / post / office…', lambda: self.unit_dialog(None), 'edit_units')
        s.add_separator()
        add(s, 'Download sanctioned-strength Excel template…', self.sanction_template, 'edit_sanctioned')
        add(s, 'Import sanctioned strength from Excel…', self.sanction_import, 'edit_sanctioned')
        s.add_separator()
        add(s, 'Vehicles / weapons / equipment items…', self.item_types_dialog, 'edit_resources')
        add(s, 'Duty types…', self.duty_types_dialog, 'edit_roster')
        s.add_separator()
        add(s, 'Road speeds and route choice…', self.speeds_dialog, 'settings')
        add(s, 'Satellite imagery source…', self.satellite_dialog, 'settings')
        add(s, 'Import police station boundaries…', self.import_areas, 'edit_areas')
        add(s, 'Remove all station boundaries…', self.delete_areas, 'edit_areas')
        m.add_cascade(label=T('Settings'), menu=s)
        a = tk.Menu(m, tearoff=0)
        add(a, 'Change my password…', self.change_password)
        add(a, 'Lock now', self.lock_now, accelerator='Ctrl+L')
        add(a, 'Switch user / log out…', self.switch_user)
        add(a, 'Language…', lambda: ops_ui.LanguageDialog(self))
        a.add_separator()
        add(a, 'My recovery key (forgotten password)…', lambda: admin_ui.NewRecoveryKeyDialog(self, self.db), 'manage_users')
        add(a, 'User accounts…', self.users_window, 'manage_users')
        add(a, 'Change log (who did what)…', self.audit_window, 'view_audit')
        m.add_cascade(label=T('Account'), menu=a)
        self.bind('<Control-p>', lambda e: self.reports_dialog())
        self.bind('<Control-l>', lambda e: self.lock_now())
        h = tk.Menu(m, tearoff=0)
        h.add_command(label=T('About'), command=lambda: messagebox.showinfo(
            APP, f'{APP} v{VERSION}\n\nSanctioned strength and staff posting register for District Charsadda.\n'
                 f'Police stations and posts preloaded from the DPO coordinate list (11 Dec 2026).\n\nDatabase:\n{self.db.path}'))
        m.add_cascade(label=T('Help'), menu=h)
        self.config(menu=m)
        self.bind('<Control-f>', lambda e: self.focus_find())

    # ------------------------------------------------------------------ layout
    def _layout(self):
        top = tk.Frame(self, bg=BLUE); top.pack(fill='x')
        ttk.Label(top, text=T('DISTRICT POLICE CHARSADDA – STAFF MANAGER'), style='Title.TLabel').pack(side='left', padx=14, pady=(8, 8))
        self.quick = tk.StringVar()
        qb = ttk.Button(top, text=T('Find'), style='Accent.TButton', command=self.quick_find); qb.pack(side='right', padx=(4, 14), pady=8)
        qe = ttk.Entry(top, textvariable=self.quick, width=34); qe.pack(side='right', pady=8)
        qe.bind('<Return>', lambda e: self.quick_find()); self.quick_entry = qe
        tk.Label(top, text=T('Find staff – name, belt no., CNIC or phone:'), bg=BLUE, fg='white').pack(side='right', padx=6)

        pw = ttk.PanedWindow(self, orient='horizontal'); pw.pack(fill='both', expand=True, padx=8, pady=8); self._pw = pw
        left = ttk.Frame(pw, width=290); pw.add(left, weight=0)
        ttk.Label(left, text=T('Police stations & posts'), style='Head.TLabel').pack(anchor='w')
        self.ufilter = tk.StringVar(); self.ufilter.trace_add('write', lambda *a: self.fill_tree())
        fe = ttk.Entry(left, textvariable=self.ufilter); fe.pack(fill='x', pady=(4, 4))
        ttk.Label(left, text=T('type to filter stations / posts'), style='Muted.TLabel').pack(anchor='w')
        tf = ttk.Frame(left); tf.pack(fill='both', expand=True, pady=4)
        self.tree = ttk.Treeview(tf, show='tree', selectmode='browse')
        self.tree.column('#0', width=270, minwidth=200)
        sb = ttk.Scrollbar(tf, command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        self.tree.bind('<<TreeviewSelect>>', self.on_unit)
        self.tree.tag_configure('ps', font=(self.base_font[0], 10, 'bold'))
        self.tree.tag_configure('sd', foreground=BLUE, font=(self.base_font[0], 10, 'bold'))
        ttk.Checkbutton(left, text=T('Include PP/CP under a police station'), variable=self.include_posts,
                        command=self.refresh_unit).pack(anchor='w', pady=(4, 0))

        right = ttk.Frame(pw); pw.add(right, weight=4)
        self.unit_title = ttk.Label(right, text='', style='Head.TLabel'); self.unit_title.pack(anchor='w')
        self.unit_sub = ttk.Label(right, text='', style='Muted.TLabel'); self.unit_sub.pack(anchor='w', pady=(0, 6))
        self.nb = ttk.Notebook(right); self.nb.pack(fill='both', expand=True)
        self.map = None
        self._tab_map(); self._tab_strength(); self._tab_staff(); self._tab_find(); self._tab_overview()
        self.res_tab = ops_ui.ResourcesTab(self.nb, self); self.nb.add(self.res_tab, text=T('Resources'))
        self.roster_tab = ops_ui.RosterTab(self.nb, self); self.nb.add(self.roster_tab, text=T('Roster'))
        self.dash_tab = ops_ui.DashboardTab(self.nb, self); self.nb.add(self.dash_tab, text=T('Dashboard'))
        self._tab_unit()
        self.nb.bind('<<NotebookTabChanged>>', lambda e: self._refresh_extra())
        self.status = tk.StringVar()
        sb = ttk.Frame(self); sb.pack(side='bottom', fill='x', padx=10, pady=(0, 4), before=pw)
        self.user_lbl = ttk.Label(sb, text='', style='Route.TLabel'); self.user_lbl.pack(side='right')
        self.backup_lbl = ttk.Label(sb, text='', style='Muted.TLabel'); self.backup_lbl.pack(side='right', padx=(0, 18))
        ttk.Label(sb, textvariable=self.status, style='Muted.TLabel', anchor='w').pack(side='left', fill='x', expand=True)

    def _grid_tree(self, parent, cols, widths, height=18):
        fr = ttk.Frame(parent); fr.pack(fill='both', expand=True)
        t = ttk.Treeview(fr, columns=cols, show='headings', height=height)
        for c, w in zip(cols, widths):
            t.heading(c, text=c, command=lambda c=c, t=t: self.sort_tree(t, c, False))
            t.column(c, width=w, anchor='w' if w > 110 else 'center', stretch=w > 110)
        vs = ttk.Scrollbar(fr, command=t.yview); hs = ttk.Scrollbar(fr, orient='horizontal', command=t.xview)
        t.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        t.grid(row=0, column=0, sticky='nsew'); vs.grid(row=0, column=1, sticky='ns'); hs.grid(row=1, column=0, sticky='ew')
        fr.rowconfigure(0, weight=1); fr.columnconfigure(0, weight=1)
        t.tag_configure('odd', background=LIGHT)
        t.tag_configure('total', font=(self.base_font[0], 10, 'bold'), background='#dfe4f2')
        t.tag_configure('vac', foreground=RED)
        t.tag_configure('ok', foreground=GREEN)
        return t

    def sort_tree(self, t, col, rev):
        items = [(t.set(k, col), k) for k in t.get_children('') if 'total' not in t.item(k, 'tags')]
        try:
            items.sort(key=lambda x: float(x[0].split('/')[0]), reverse=rev)
        except ValueError:
            items.sort(key=lambda x: x[0].lower(), reverse=rev)
        for i, (_, k) in enumerate(items):
            t.move(k, '', i)
        t.heading(col, command=lambda: self.sort_tree(t, col, not rev))

    # ---- tab: home map
    def _tab_map(self):
        f = self.tab_map = ttk.Frame(self.nb, padding=8); self.nb.add(f, text='🗺 ' + T('Map'))
        self.map = DistrictMap(f, self); self.map.pack(fill='both', expand=True)

    def select_unit(self, uid, switch_tab=False):
        """Select a unit everywhere (tree, panels, map); optionally jump to its sanctioned-strength tab."""
        self.sel_unit = uid
        if self.ufilter.get():
            self.ufilter.set('')
        iid = str(uid)
        if self.tree.exists(iid):
            p = self.tree.parent(iid)
            while p:
                self.tree.item(p, open=True); p = self.tree.parent(p)
            self.tree.selection_set(iid); self.tree.see(iid)
        self.refresh_unit()
        if switch_tab:
            self.nb.select(self.tab_strength)

    # ---- tab: strength
    def _tab_strength(self):
        f = self.tab_strength = ttk.Frame(self.nb, padding=8); self.nb.add(f, text=T('Sanctioned'))
        bar = ttk.Frame(f); bar.pack(fill='x', pady=(0, 6))
        self._g(ttk.Button(bar, text=T('Edit sanctioned strength…'), style='Accent.TButton', command=self.edit_sanctioned), 'edit_sanctioned').pack(side='left')
        self._g(ttk.Button(bar, text=T('Print return (PDF)…'), command=self.reports_dialog), 'reports').pack(side='left', padx=(6, 0))
        ttk.Label(bar, text='  Double-click a row to change its sanctioned number. Posted = staff whose status is not '
                            '“Transferred out” or “Retired”.', style='Muted.TLabel').pack(side='left')
        self.str_tree = self._grid_tree(f, [T(c) for c in ['Designation', 'Sanctioned', 'Posted', 'On duty', 'Vacant', 'Excess']],
                                        [320, 110, 100, 100, 100, 100])
        self.str_tree.bind('<Double-1>', self.edit_one_sanctioned)
        self.str_note = ttk.Label(f, text='', style='Muted.TLabel'); self.str_note.pack(anchor='w', pady=(6, 0))

    # ---- tab: staff
    def _tab_staff(self):
        f = ttk.Frame(self.nb, padding=8); self.nb.add(f, text=T('Staff'))
        bar = ttk.Frame(f); bar.pack(fill='x', pady=(0, 6))
        self._g(ttk.Button(bar, text=T('+ Add staff'), style='Accent.TButton', command=lambda: self.staff_dialog(None)), 'edit_staff').pack(side='left')
        for txt, cmd, perm in [('Open / edit', self.edit_selected, None), ('Transfer…', self.transfer_selected, 'edit_staff'),
                               ('History', self.history_selected, None), ('Delete', self.delete_selected, 'delete_staff'),
                               ('Export this list (CSV)', lambda: self.export_csv(self.staff_rows), 'export_data')]:
            b = ttk.Button(bar, text=T(txt), command=cmd); b.pack(side='left', padx=(6, 0))
            if perm:
                self._g(b, perm)
        self.show_out = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text='Show transferred out / retired', variable=self.show_out, command=self.refresh_unit).pack(side='right')
        self.staff_cols = ['Name', 'Father name', 'Designation', 'Belt No.', 'Personal No.', 'CNIC', 'Phone', 'Posted at',
                           'Since', 'Status', 'Duty']
        self.staff_tree = self._grid_tree(f, self.staff_cols, [170, 150, 170, 80, 100, 145, 115, 170, 95, 110, 120])
        self.staff_tree.bind('<Double-1>', lambda e: self.edit_selected())
        self.staff_rows = []

    # ---- tab: find
    def _tab_find(self):
        f = self.tab_find = ttk.Frame(self.nb, padding=8); self.nb.add(f, text=T('Find'))
        row = ttk.Frame(f); row.pack(fill='x', pady=(0, 6))
        self.f_text = tk.StringVar(); self.f_des = tk.StringVar(value='(any)'); self.f_status = tk.StringVar(value='(any)')
        self.f_unit = tk.StringVar(value='(any)')
        ttk.Label(row, text='Text').grid(row=0, column=0, sticky='w')
        e = ttk.Entry(row, textvariable=self.f_text, width=34); e.grid(row=1, column=0, padx=(0, 8)); e.bind('<Return>', lambda ev: self.run_find())
        self.f_entry = e
        ttk.Label(row, text='Designation').grid(row=0, column=1, sticky='w')
        self.f_des_cb = ttk.Combobox(row, textvariable=self.f_des, state='readonly', width=30); self.f_des_cb.grid(row=1, column=1, padx=(0, 8))
        ttk.Label(row, text='Status').grid(row=0, column=2, sticky='w')
        ttk.Combobox(row, textvariable=self.f_status, state='readonly', width=18, values=['(any)'] + STATUSES).grid(row=1, column=2, padx=(0, 8))
        ttk.Label(row, text='Posted at').grid(row=0, column=3, sticky='w')
        self.f_unit_cb = ttk.Combobox(row, textvariable=self.f_unit, state='readonly', width=26); self.f_unit_cb.grid(row=1, column=3, padx=(0, 8))
        ttk.Button(row, text='Find', style='Accent.TButton', command=self.run_find).grid(row=1, column=4)
        ttk.Button(row, text='Clear', command=self.clear_find).grid(row=1, column=5, padx=(6, 0))
        self._g(ttk.Button(row, text='Export results', command=lambda: self.export_csv(self.find_rows)), 'export_data').grid(row=1, column=6, padx=(6, 0))
        for cb in (self.f_des_cb, self.f_unit_cb):
            cb.bind('<<ComboboxSelected>>', lambda e: self.run_find())
        ttk.Label(f, text='Searches name, father name, belt no., personal no., CNIC (with or without dashes), phone, duty, remarks, '
                          'designation and station. Several words narrow the search. Double-click a result to open it.',
                  style='Muted.TLabel').pack(anchor='w', pady=(0, 6))
        self.find_tree = self._grid_tree(f, self.staff_cols, [170, 150, 170, 80, 100, 145, 115, 170, 95, 110, 120])
        self.find_tree.bind('<Double-1>', lambda e: self.edit_selected(self.find_tree))
        self.find_count = ttk.Label(f, text='', style='Muted.TLabel'); self.find_count.pack(anchor='w', pady=(6, 0))
        self.find_rows = []

    # ---- tab: district overview
    def _tab_overview(self):
        f = ttk.Frame(self.nb, padding=8); self.nb.add(f, text=T('Overview'))
        bar = ttk.Frame(f); bar.pack(fill='x', pady=(0, 6))
        ttk.Label(bar, text='Sanctioned / posted by police station (its PP/CP included). Red = vacancies.',
                  style='Muted.TLabel').pack(side='left')
        self._g(ttk.Button(bar, text='Export everything to Excel…', style='Accent.TButton', command=self.export_excel), 'export_data').pack(side='right')
        self._g(ttk.Button(bar, text='Print vacancy statement (PDF)…', command=self.reports_dialog), 'reports').pack(side='right', padx=6)
        self.ov_holder = ttk.Frame(f); self.ov_holder.pack(fill='both', expand=True)
        self.ov_tree = None

    # ---- tab: unit details
    def _tab_unit(self):
        f = ttk.Frame(self.nb, padding=12); self.nb.add(f, text=T('Details'))
        self.u_vars = {k: tk.StringVar() for k in ['name', 'name_ur', 'kind', 'parent', 'subdivision', 'lat', 'lon', 'phone', 'notes', 'source']}
        labels = [('name', 'Name'), ('name_ur', 'Name in Urdu (for Urdu reports)'), ('kind', 'Type'), ('parent', 'Parent police station'), ('subdivision', 'Sub-division'),
                  ('lat', 'Latitude'), ('lon', 'Longitude'), ('phone', 'Phone'), ('notes', 'Notes'), ('source', 'Coordinate source')]
        for i, (k, lab) in enumerate(labels):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=4)
            if k == 'kind':
                w = ttk.Combobox(f, textvariable=self.u_vars[k], values=UNIT_KINDS, state='readonly', width=40)
            elif k == 'parent':
                w = self.u_parent_cb = ttk.Combobox(f, textvariable=self.u_vars[k], state='readonly', width=40)
            else:
                w = ttk.Entry(f, textvariable=self.u_vars[k], width=60, state='readonly' if k == 'source' else 'normal')
            w.grid(row=i, column=1, sticky='w', pady=4, padx=8)
        b = ttk.Frame(f); b.grid(row=len(labels), column=1, sticky='w', pady=12, padx=8)
        self._g(ttk.Button(b, text='Save changes', style='Accent.TButton', command=self.save_unit_details), 'edit_units').pack(side='left')
        ttk.Button(b, text='Open in Google Maps', command=self.open_map).pack(side='left', padx=6)
        self._g(ttk.Button(b, text='Add new station / post / office…', command=lambda: self.unit_dialog(None)), 'edit_units').pack(side='left', padx=6)
        self._g(ttk.Button(b, text='Delete this unit', command=self.delete_unit), 'edit_units').pack(side='left', padx=6)
        self.u_note = ttk.Label(f, text='', style='Muted.TLabel'); self.u_note.grid(row=len(labels) + 1, column=1, sticky='w', padx=8)

    # ------------------------------------------------------------------ refresh
    def refresh_all(self):
        self.units = {u['id']: u for u in self.db.units()}
        self.des = self.db.designations()
        self.unit_names = {u['name']: uid for uid, u in self.units.items()}
        self.f_des_cb['values'] = ['(any)'] + [d['name'] for d in self.des]
        self.f_unit_cb['values'] = ['(any)'] + sorted(self.unit_names)
        self.u_parent_cb['values'] = ['(none)'] + sorted(u['name'] for u in self.units.values() if u['kind'] == 'Police station')
        self.fill_tree(); self.refresh_unit(); self.fill_overview()

    @staticmethod
    def _group_of(u):
        if u['kind'] == 'Headquarters':
            return 'Headquarters'
        return u['subdivision'] or ('Offices' if u['kind'] == 'Office' else 'Sub-division not stated')

    def fill_tree(self):
        flt = self.ufilter.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        self.tree.insert('', 'end', iid=ALL, text='District Charsadda (all units)', tags=('sd',), open=True)
        ps = [u for u in self.units.values() if u['parent_id'] is None]
        groups = {}
        for u in ps:
            groups.setdefault(self._group_of(u), []).append(u)
        for sd in sorted(groups, key=lambda s: (s != 'Headquarters', s in ('Offices', 'Sub-division not stated'), s)):
            members = []
            for u in sorted(groups[sd], key=lambda u: u['name']):
                kids = sorted((c for c in self.units.values() if c['parent_id'] == u['id']), key=lambda c: c['name'])
                hit = (not flt or flt in u['name'].lower() or flt in sd.lower())
                kid_hits = [c for c in kids if not flt or flt in c['name'].lower() or hit]
                if hit or kid_hits:
                    members.append((u, kid_hits))
            if not members:
                continue
            sid = f'sd:{sd}'
            self.tree.insert(ALL, 'end', iid=sid, text=f'{sd} sub-division' if sd not in ('Headquarters', 'Offices', 'Sub-division not stated') else sd,
                             tags=('sd',), open=True)
            for u, kids in members:
                self.tree.insert(sid, 'end', iid=str(u['id']), text=u['name'], tags=('ps',), open=bool(flt))
                for c in kids:
                    self.tree.insert(str(u['id']), 'end', iid=str(c['id']), text=('◇ ' if c['kind'] == 'Check post' else '• ') + c['name'])
        if self.tree.exists(str(self.sel_unit)):
            self.tree.selection_set(str(self.sel_unit)); self.tree.see(str(self.sel_unit))

    def on_unit(self, _=None):
        s = self.tree.selection()
        if not s:
            return
        if s[0] == str(self.sel_unit):
            return  # already showing this unit (selection came from the map)
        iid = s[0]
        if iid.startswith('sd:'):
            self.sel_unit = iid
        else:
            self.sel_unit = ALL if iid == ALL else int(iid)
        self.refresh_unit()

    def selected_unit_ids(self):
        if self.sel_unit == ALL:
            return None
        if isinstance(self.sel_unit, str) and self.sel_unit.startswith('sd:'):
            sd = self.sel_unit[3:]
            top = [u['id'] for u in self.units.values() if u['parent_id'] is None and
                   self._group_of(u) == sd]
            return top + [c for t in top for c in self.db.children(t)]
        ids = [self.sel_unit]
        if self.include_posts.get():
            ids += self.db.children(self.sel_unit)
        return ids

    def refresh_unit(self):
        ids = self.selected_unit_ids()
        if self.sel_unit == ALL:
            self.unit_title['text'] = 'District Charsadda – all police stations, posts and offices'
            self.unit_sub['text'] = f'{len(self.units)} units in the register'
        elif isinstance(self.sel_unit, str):
            self.unit_title['text'] = f'{self.sel_unit[3:]} sub-division'
            self.unit_sub['text'] = f'{len(ids)} units (police stations with their posts)'
        else:
            u = self.units[self.sel_unit]
            n_k = len(self.db.children(u['id']))
            par = self.units.get(u['parent_id'])
            self.unit_title['text'] = u['name']
            self.unit_sub['text'] = '   •   '.join(x for x in [
                u['kind'], f'Sub-division: {u["subdivision"]}' if u['subdivision'] else '',
                f'Under {par["name"]}' if par else '',
                (f'{n_k} PP/CP ' + ('included' if self.include_posts.get() else 'not included')) if n_k else '',
                f'{u["lat"]:.5f}, {u["lon"]:.5f}' if u['lat'] is not None else 'no coordinates'] if x)
        # strength
        t = self.str_tree; t.delete(*t.get_children())
        rows = self.db.strength(ids); tot = dict(s=0, p=0, o=0, v=0, e=0)
        for i, r in enumerate(rows):
            tags = ['odd'] if i % 2 else []
            tags.append('vac' if r['vacant'] else 'ok' if r['sanctioned'] else '')
            t.insert('', 'end', iid=f'd{r["designation_id"]}', values=(r['designation'], r['sanctioned'], r['posted'], r['on_duty'],
                                                                     r['vacant'] or '–', r['excess'] or '–'), tags=tags)
            tot['s'] += r['sanctioned']; tot['p'] += r['posted']; tot['o'] += r['on_duty']; tot['v'] += r['vacant']; tot['e'] += r['excess']
        t.insert('', 'end', iid='total', values=('TOTAL', tot['s'], tot['p'], tot['o'], tot['v'], tot['e']), tags=('total',))
        editable = isinstance(self.sel_unit, int)
        self.str_note['text'] = ('Totals combine several units – select one police station, post or office to edit its sanctioned strength.'
                                 if not editable else
                                 ('Showing this police station plus its posts; editing changes the police station itself only.'
                                  if len(ids) > 1 else ''))
        # staff
        self.staff_rows = self.db.staff_list(ids, include_out=self.show_out.get())
        self._fill_staff(self.staff_tree, self.staff_rows)
        # details
        if editable:
            u = self.units[self.sel_unit]
            for k in ['name', 'name_ur', 'kind', 'subdivision', 'phone', 'notes', 'source']:
                self.u_vars[k].set(u[k] or '')
            self.u_vars['lat'].set('' if u['lat'] is None else f'{u["lat"]:.7f}')
            self.u_vars['lon'].set('' if u['lon'] is None else f'{u["lon"]:.7f}')
            self.u_vars['parent'].set(self.units[u['parent_id']]['name'] if u['parent_id'] in self.units else '(none)')
            self.u_note['text'] = ''
        else:
            for v in self.u_vars.values():
                v.set('')
            self.u_note['text'] = 'Select a police station, post or office on the left to see and edit its details.'
        self.status.set(f'{sum(1 for _ in self.staff_rows)} staff shown   •   database: {self.db.path}')
        self._refresh_extra()
        if self.map is not None:
            self.map.selected = self.sel_unit if isinstance(self.sel_unit, int) else None
            self.map._set_info(self.map.selected); self.map.update_glance(); self.map.redraw()

    def _refresh_extra(self):
        try:
            cur = self.nb.nametowidget(self.nb.select())
        except (KeyError, tk.TclError):
            return
        if cur in (getattr(self, 'res_tab', None), getattr(self, 'roster_tab', None), getattr(self, 'dash_tab', None)):
            cur.refresh()

    def _fill_staff(self, t, rows):
        t.delete(*t.get_children())
        for i, r in enumerate(rows):
            t.insert('', 'end', iid=str(r['id']), values=tuple(v or '' for v in (
                r['name'], r['father_name'], r['designation'], r['belt_no'], r['personal_no'], r['cnic'], r['phone'],
                r['unit'], r['posting_date'], r['status'], r['duty'])),
                     tags=(['odd'] if i % 2 else []) + (['vac'] if r['status'] in ('Suspended', 'Absent') else []))

    def fill_overview(self):
        if self.ov_tree is not None:
            self.ov_tree.master.destroy()
        cols = ['Police station', 'Sub-division'] + [d['short'] for d in self.des] + ['Sanct.', 'Posted', 'Vacant']
        self.ov_tree = self._grid_tree(self.ov_holder, cols, [190, 130] + [62] * len(self.des) + [70, 70, 70])
        tot_s = [0] * len(self.des); tot_p = [0] * len(self.des)
        for i, m in enumerate(self.db.vacancy_matrix()):
            cells = []
            for j, r in enumerate(m['strength']):
                cells.append(f'{r["posted"]}/{r["sanctioned"]}' if r['sanctioned'] or r['posted'] else '–')
                tot_s[j] += r['sanctioned']; tot_p[j] += r['posted']
            self.ov_tree.insert('', 'end', values=[m['unit'], m['subdivision']] + cells + [m['sanctioned'], m['posted'], m['vacant'] or '–'],
                                tags=(['odd'] if i % 2 else []) + (['vac'] if m['vacant'] else []))
        self.ov_tree.insert('', 'end', values=['DISTRICT TOTAL', ''] + [f'{p}/{s}' for p, s in zip(tot_p, tot_s)]
                            + [sum(tot_s), sum(tot_p), sum(max(0, s - p) for s, p in zip(tot_s, tot_p))], tags=('total',))
        ttk.Label(self.ov_tree.master, text='Cells show posted / sanctioned.', style='Muted.TLabel').grid(row=2, column=0, sticky='w', pady=(4, 0))

    # ------------------------------------------------------------------ sanctioned editing
    @needs('edit_sanctioned')
    def edit_one_sanctioned(self, e):
        iid = self.str_tree.identify_row(e.y)
        if not iid or iid == 'total':
            return
        if not isinstance(self.sel_unit, int):
            messagebox.showinfo(APP, 'Select a single police station, post or office first.'); return
        did = int(iid[1:])
        cur = self.db.con.execute('SELECT count FROM sanctioned WHERE unit_id=? AND designation_id=?', (self.sel_unit, did)).fetchone()
        d = next(x for x in self.des if x['id'] == did)
        v = simpledialog.askinteger(APP, f'Sanctioned {d["name"]} at {self.units[self.sel_unit]["name"]}:',
                                    initialvalue=cur[0] if cur else 0, minvalue=0, maxvalue=999, parent=self)
        if v is not None:
            self.db.set_sanctioned(self.sel_unit, did, v); self.refresh_unit(); self.fill_overview()

    @needs('edit_sanctioned')
    def edit_sanctioned(self):
        if not isinstance(self.sel_unit, int):
            messagebox.showinfo(APP, 'Select a single police station, post or office on the left first.'); return
        u = self.units[self.sel_unit]
        w = tk.Toplevel(self); w.title(f'Sanctioned strength – {u["name"]}'); w.transient(self); w.grab_set()
        fr = ttk.Frame(w, padding=14); fr.pack(fill='both', expand=True)
        ttk.Label(fr, text=f'Sanctioned strength – {u["name"]}', style='Head.TLabel').grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        cur = {r['designation_id']: r['count'] for r in self.db.con.execute('SELECT * FROM sanctioned WHERE unit_id=?', (u['id'],))}
        posted = {r['designation_id']: r['posted'] for r in self.db.strength([u['id']])}
        vars_ = {}
        ttk.Label(fr, text='Designation', font=(self.base_font[0], 10, 'bold')).grid(row=1, column=0, sticky='w')
        ttk.Label(fr, text='Sanctioned', font=(self.base_font[0], 10, 'bold')).grid(row=1, column=1)
        ttk.Label(fr, text='Posted now', font=(self.base_font[0], 10, 'bold')).grid(row=1, column=2, padx=(12, 0))
        for i, d in enumerate(self.des, start=2):
            ttk.Label(fr, text=d['name']).grid(row=i, column=0, sticky='w', pady=2)
            v = tk.StringVar(value=str(cur.get(d['id'], 0))); vars_[d['id']] = v
            ttk.Spinbox(fr, from_=0, to=999, textvariable=v, width=8).grid(row=i, column=1, padx=8)
            ttk.Label(fr, text=str(posted.get(d['id'], 0)), style='Muted.TLabel').grid(row=i, column=2)

        def save():
            try:
                vals = {k: int(v.get() or 0) for k, v in vars_.items()}
                if any(x < 0 for x in vals.values()):
                    raise ValueError
            except ValueError:
                messagebox.showerror(APP, 'Enter whole numbers (0 or more).', parent=w); return
            for k, x in vals.items():
                self.db.set_sanctioned(u['id'], k, x)
            w.destroy(); self.refresh_unit(); self.fill_overview()
        b = ttk.Frame(fr); b.grid(row=len(self.des) + 2, column=0, columnspan=3, pady=(12, 0), sticky='e')
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save', style='Accent.TButton', command=save).pack(side='right', padx=6)

    # ------------------------------------------------------------------ staff dialogs
    def staff_dialog(self, sid, unit_id=None):
        readonly = not self.db.can('edit_staff')
        if readonly and not sid:
            messagebox.showwarning(APP, f'Your account ({ROLES[self.db.user["role"]]}) is not allowed to {PERM_TEXT["edit_staff"]}.', parent=self)
            return
        rec = dict(self.db.staff_one(sid)) if sid else {}
        if not sid:
            unit_id = unit_id or (self.sel_unit if isinstance(self.sel_unit, int) else None)
        w = tk.Toplevel(self); w.transient(self); w.grab_set()
        w.title('Staff member (read-only)' if readonly else 'Edit staff member' if sid else 'Add staff member')
        fr = ttk.Frame(w, padding=14); fr.pack(fill='both', expand=True)
        dnames = [d['name'] for d in self.des]; dmap = {d['name']: d['id'] for d in self.des}
        unames = sorted(self.unit_names)
        V = {k: tk.StringVar() for k in ['name', 'name_ur', 'father_name', 'designation', 'belt_no', 'personal_no', 'cnic', 'phone',
                                          'unit', 'posting_date', 'status', 'duty']}
        V['name_ur'].set(rec.get('name_ur', '') or '')
        V['name'].set(rec.get('name', '')); V['father_name'].set(rec.get('father_name', ''))
        did = rec.get('designation_id')
        V['designation'].set(next((d['name'] for d in self.des if d['id'] == did), ''))
        for k in ['belt_no', 'personal_no', 'cnic', 'phone', 'duty']:
            V[k].set(rec.get(k, '') or '')
        uid = rec.get('unit_id', unit_id)
        V['unit'].set(self.units[uid]['name'] if uid in self.units else '')
        V['posting_date'].set(rec.get('posting_date') or dt.date.today().isoformat())
        V['status'].set(rec.get('status') or 'On duty')
        rows = [('name', 'Name *', 'entry'), ('name_ur', 'Name in Urdu (optional)', 'entry'), ('father_name', 'Father name', 'entry'), ('designation', 'Designation / rank *', dnames),
                ('belt_no', 'Belt No.', 'entry'), ('personal_no', 'Personal No.', 'entry'), ('cnic', 'CNIC (17301-1234567-1)', 'entry'),
                ('phone', 'Mobile / phone', 'entry'), ('unit', 'Posted at', unames), ('posting_date', 'Posted since (YYYY-MM-DD)', 'entry'),
                ('status', 'Status', STATUSES), ('duty', 'Duty / role (e.g. Moharrir, IO, gunman)', 'entry')]
        first = None
        for i, (k, lab, kind) in enumerate(rows):
            ttk.Label(fr, text=lab).grid(row=i, column=0, sticky='w', pady=3)
            if kind == 'entry':
                e = ttk.Entry(fr, textvariable=V[k], width=42)
            else:
                e = ttk.Combobox(fr, textvariable=V[k], values=kind, state='readonly', width=40, height=20)
            e.grid(row=i, column=1, sticky='w', padx=8, pady=3)
            if readonly:
                e.state(['readonly'] if kind == 'entry' else ['disabled'])
            first = first or e
        ttk.Label(fr, text='Remarks').grid(row=len(rows), column=0, sticky='nw', pady=3)
        rem = tk.Text(fr, width=42, height=3, font=self.base_font); rem.grid(row=len(rows), column=1, sticky='w', padx=8, pady=3)
        rem.insert('1.0', rec.get('remarks', '') or '')
        if readonly:
            rem.configure(state='disabled'); w._vars = V          # keep the variables alive after return
            b = ttk.Frame(fr); b.grid(row=len(rows) + 1, column=0, columnspan=2, sticky='e', pady=(10, 0))
            ttk.Button(b, text='Close', command=w.destroy).pack(side='right')
            w.bind('<Escape>', lambda e: w.destroy())
            return
        first.focus_set()

        def save():
            f = {k: V[k].get().strip() for k in V}
            f['designation_id'] = dmap.get(f.pop('designation'))
            f['unit_id'] = self.unit_names.get(f.pop('unit'))
            f['remarks'] = rem.get('1.0', 'end').strip()
            errs, warns = self.db.validate_staff(sid, f)
            if errs:
                messagebox.showerror(APP, '\n'.join(errs), parent=w); return
            if warns and not messagebox.askyesno(APP, '\n'.join(warns) + '\n\nSave anyway?', parent=w):
                return
            if not f['unit_id'] and not messagebox.askyesno(APP, 'No unit is selected. Save without a posting?', parent=w):
                return
            new = self.db.save_staff(sid, **f)
            w.destroy(); self.refresh_unit(); self.fill_overview()
            if self.find_rows:
                self.run_find()
            self.status.set(f'Saved {f["name"]} (record {new}).')
        b = ttk.Frame(fr); b.grid(row=len(rows) + 1, column=0, columnspan=2, sticky='e', pady=(10, 0))
        ttk.Button(b, text='Cancel', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Save', style='Accent.TButton', command=save).pack(side='right', padx=6)
        if not sid:
            def save_add():
                save()
                if not w.winfo_exists():
                    self.staff_dialog(None, unit_id=self.unit_names.get(V['unit'].get()))
            ttk.Button(b, text='Save and add another', command=save_add).pack(side='right')
        w.bind('<Return>', lambda e: save() if not isinstance(e.widget, tk.Text) else None)

    def _sel(self, tree=None):
        tree = tree or (self.find_tree if self.nb.select() == str(self.tab_find) else self.staff_tree)
        s = tree.selection()
        if not s:
            messagebox.showinfo(APP, 'Select a staff member in the list first.'); return None
        return int(s[0])

    def edit_selected(self, tree=None):
        sid = self._sel(tree)
        if sid:
            self.staff_dialog(sid)

    @needs('edit_staff')
    def transfer_selected(self):
        sid = self._sel()
        if not sid:
            return
        s = self.db.staff_one(sid)
        w = tk.Toplevel(self); w.title('Transfer'); w.transient(self); w.grab_set()
        fr = ttk.Frame(w, padding=14); fr.pack()
        ttk.Label(fr, text=f'Transfer {s["name"]}', style='Head.TLabel').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
        ttk.Label(fr, text='New posting').grid(row=1, column=0, sticky='w')
        to = tk.StringVar(); ttk.Combobox(fr, textvariable=to, values=sorted(self.unit_names), state='readonly', width=34).grid(row=1, column=1, padx=8, pady=4)
        ttk.Label(fr, text='Date (YYYY-MM-DD)').grid(row=2, column=0, sticky='w')
        d = tk.StringVar(value=dt.date.today().isoformat()); ttk.Entry(fr, textvariable=d, width=36).grid(row=2, column=1, padx=8, pady=4)

        def go():
            if to.get() not in self.unit_names:
                messagebox.showerror(APP, 'Choose the new police station / post.', parent=w); return
            try:
                self.db.transfer(sid, self.unit_names[to.get()], d.get().strip())
            except ValueError as e:
                messagebox.showerror(APP, str(e), parent=w); return
            w.destroy(); self.refresh_unit(); self.fill_overview()
        ttk.Button(fr, text='Transfer', style='Accent.TButton', command=go).grid(row=3, column=1, sticky='e', pady=(10, 0))

    def history_selected(self):
        sid = self._sel()
        if not sid:
            return
        s = self.db.staff_one(sid)
        h = self.db.history(sid)
        messagebox.showinfo(f'History – {s["name"]}', '\n'.join(f'{r["at"]}   {r["event"]}' for r in h) or 'No history yet.')

    @needs('delete_staff')
    def delete_selected(self):
        sid = self._sel()
        if not sid:
            return
        s = self.db.staff_one(sid)
        if messagebox.askyesno(APP, f'Permanently delete the record of {s["name"]}?\n\n'
                                    'To keep the record, set the status to “Transferred out” or “Retired” instead.'):
            self.db.delete_staff(sid); self.refresh_unit(); self.fill_overview()

    # ------------------------------------------------------------------ find
    def focus_find(self):
        self.nb.select(self.tab_find); self.f_entry.focus_set()

    def quick_find(self):
        self.f_text.set(self.quick.get()); self.nb.select(self.tab_find); self.run_find()

    def clear_find(self):
        self.f_text.set(''); self.f_des.set('(any)'); self.f_status.set('(any)'); self.f_unit.set('(any)')
        self.find_rows = []; self.find_tree.delete(*self.find_tree.get_children()); self.find_count['text'] = ''

    def run_find(self):
        dmap = {d['name']: d['id'] for d in self.des}
        self.find_rows = self.db.find(self.f_text.get(), dmap.get(self.f_des.get()),
                                      None if self.f_status.get() == '(any)' else self.f_status.get(),
                                      self.unit_names.get(self.f_unit.get()))
        self._fill_staff(self.find_tree, self.find_rows)
        n = len(self.find_rows)
        self.find_count['text'] = f'{n} result{"s" if n != 1 else ""}' + (' (first 2000 shown)' if n == 2000 else '')

    # ------------------------------------------------------------------ units
    @needs('edit_units')
    def save_unit_details(self):
        if not isinstance(self.sel_unit, int):
            return
        f = {k: self.u_vars[k].get().strip() for k in ['name', 'name_ur', 'kind', 'subdivision', 'lat', 'lon', 'phone', 'notes']}
        p = self.u_vars['parent'].get()
        f['parent_id'] = self.unit_names.get(p) if p and p != '(none)' else None
        if f['parent_id'] == self.sel_unit:
            messagebox.showerror(APP, 'A unit cannot be its own parent.'); return
        try:
            self.db.save_unit(self.sel_unit, **f)
        except Exception as e:
            messagebox.showerror(APP, str(e)); return
        self.refresh_all(); self.status.set('Station details saved.')

    @needs('edit_units')
    def unit_dialog(self, _):
        w = tk.Toplevel(self); w.title('Add police station / post / office'); w.transient(self); w.grab_set()
        fr = ttk.Frame(w, padding=14); fr.pack()
        V = {k: tk.StringVar() for k in ['name', 'kind', 'parent', 'subdivision', 'lat', 'lon', 'phone']}
        V['kind'].set('Office')
        pss = ['(none)'] + sorted(u['name'] for u in self.units.values() if u['kind'] == 'Police station')
        rows = [('name', 'Name *', None), ('kind', 'Type', UNIT_KINDS), ('parent', 'Parent police station', pss),
                ('subdivision', 'Sub-division', sorted({u['subdivision'] for u in self.units.values() if u['subdivision']})),
                ('lat', 'Latitude (decimal)', None), ('lon', 'Longitude (decimal)', None), ('phone', 'Phone', None)]
        for i, (k, lab, opts) in enumerate(rows):
            ttk.Label(fr, text=lab).grid(row=i, column=0, sticky='w', pady=3)
            (ttk.Combobox(fr, textvariable=V[k], values=opts, width=34) if opts else ttk.Entry(fr, textvariable=V[k], width=36)).grid(
                row=i, column=1, padx=8, pady=3)
        ttk.Label(fr, text='e.g. DPO Office, Police Lines, Traffic Police, CTD, SDPO offices', style='Muted.TLabel').grid(
            row=len(rows), column=0, columnspan=2, sticky='w')

        def save():
            f = {k: V[k].get().strip() for k in V}
            p = f.pop('parent'); f['parent_id'] = self.unit_names.get(p) if p and p != '(none)' else None
            try:
                new = self.db.save_unit(None, **f)
            except Exception as e:
                messagebox.showerror(APP, str(e), parent=w); return
            w.destroy(); self.sel_unit = new; self.refresh_all()
        ttk.Button(fr, text='Add', style='Accent.TButton', command=save).grid(row=len(rows) + 1, column=1, sticky='e', pady=(10, 0))

    @needs('edit_units')
    def delete_unit(self):
        if not isinstance(self.sel_unit, int):
            return
        u = self.units[self.sel_unit]
        if not messagebox.askyesno(APP, f'Delete {u["name"]} from the register? Its sanctioned strength is deleted too.'):
            return
        try:
            self.db.delete_unit(u['id'])
        except ValueError as e:
            messagebox.showerror(APP, str(e)); return
        self.sel_unit = ALL; self.refresh_all()

    def open_map(self):
        if isinstance(self.sel_unit, int) and self.units[self.sel_unit]['lat'] is not None:
            u = self.units[self.sel_unit]
            webbrowser.open(f'https://www.google.com/maps?q={u["lat"]},{u["lon"]}')

    # ------------------------------------------------------------------ designations
    @needs('edit_designations')
    def edit_designations(self):
        w = tk.Toplevel(self); w.title('Designations / ranks'); w.transient(self); w.grab_set()
        fr = ttk.Frame(w, padding=12); fr.pack(fill='both', expand=True)
        lb = tk.Listbox(fr, width=48, height=16, font=self.base_font); lb.grid(row=0, column=0, rowspan=6, sticky='nsew')

        def load():
            self.des = self.db.designations(); lb.delete(0, 'end')
            for d in self.des:
                lb.insert('end', f'{d["name"]}   [{d["short"]}]' + (f'   {urdu.ui(d["name_ur"])}' if d['name_ur'] else ''))

        def cur():
            s = lb.curselection()
            return self.des[s[0]]['id'] if s else None

        def add():
            n = simpledialog.askstring(APP, 'Full designation (e.g. Lady Head Constable):', parent=w)
            if not n:
                return
            s = simpledialog.askstring(APP, 'Short form for tables (e.g. LHC):', parent=w)
            try:
                self.db.add_designation(n, s or n[:6])
            except Exception as e:
                messagebox.showerror(APP, str(e), parent=w)
            load()

        def delete():
            d = cur()
            if d:
                try:
                    self.db.delete_designation(d)
                except ValueError as e:
                    messagebox.showerror(APP, str(e), parent=w)
                load()

        def move(step):
            d = cur()
            if d:
                self.db.move_designation(d, step); load()
                i = [x['id'] for x in self.des].index(d); lb.selection_set(i)
        def urdu_name():
            d = cur()
            if d:
                ops_ui.ask_urdu(w, self.db, 'designations', d, load)
        for i, (t, c) in enumerate([('Add…', add), ('Move up', lambda: move(-1)), ('Move down', lambda: move(1)), ('Delete', delete),
                                    ('Urdu name…', urdu_name)]):
            ttk.Button(fr, text=t, command=c, width=12).grid(row=i, column=1, padx=8, pady=3, sticky='n')
        ttk.Button(fr, text='Close', style='Accent.TButton', command=lambda: (w.destroy(), self.refresh_all())).grid(row=6, column=1, sticky='s')
        load()

    # ------------------------------------------------------------------ files
    @needs('export_data')
    def export_excel(self):
        p = filedialog.asksaveasfilename(defaultextension='.xlsx', filetypes=[('Excel', '*.xlsx')],
                                         initialfile=f'Charsadda_police_strength_{dt.date.today()}.xlsx')
        if not p:
            return
        try:
            self.db.export_excel(p)
        except ImportError:
            messagebox.showerror(APP, 'Excel export needs the openpyxl package (pip install openpyxl). Use CSV export instead.'); return
        messagebox.showinfo(APP, f'Saved:\n{p}')

    @needs('export_data')
    def export_csv(self, rows):
        p = filedialog.asksaveasfilename(defaultextension='.csv', filetypes=[('CSV', '*.csv')],
                                         initialfile=f'Charsadda_staff_{dt.date.today()}.csv')
        if p:
            n = self.db.export_staff_csv(p, rows)
            messagebox.showinfo(APP, f'{n} records saved:\n{p}')

    @needs('import_staff')
    def csv_template(self):
        p = filedialog.asksaveasfilename(defaultextension='.csv', initialfile='staff_import_template.csv')
        if p:
            with open(p, 'w', encoding='utf-8-sig', newline='') as fh:
                fh.write(','.join(StaffDB.STAFF_COLS) + '\n')
                fh.write('Example Name,Father Name,ASI,1234,P-5678,17301-1234567-1,03001234567,PS Tangi,2026-01-15,On duty,Moharrir,\n')
            messagebox.showinfo(APP, 'Template saved. Designation may be the full name or short form (SHO, Insp, SI, ASI, HC, FC, LC, '
                                     'Driver, CO, Clerk, Class-IV). Unit must match a station / post name exactly. Delete the example row.')

    @needs('import_staff')
    def import_csv(self):
        p = filedialog.askopenfilename(filetypes=[('CSV', '*.csv')])
        if not p:
            return
        added, errs = self.db.import_staff_csv(p)
        self.refresh_all()
        msg = f'{added} staff imported.'
        if errs:
            msg += f'\n\n{len(errs)} rows skipped:\n' + '\n'.join(errs[:25]) + ('\n…' if len(errs) > 25 else '')
        messagebox.showinfo(APP, msg)

    @needs('backup')
    def backup(self):
        p = filedialog.asksaveasfilename(defaultextension='.db', initialfile=f'staff_backup_{dt.date.today()}.db',
                                         filetypes=[('Database', '*.db')])
        if p:
            self.db.backup(p); messagebox.showinfo(APP, f'Backup saved:\n{p}')

    @needs('restore')
    def restore(self):
        p = filedialog.askopenfilename(filetypes=[('Database', '*.db')])
        if not p or not messagebox.askyesno(APP, 'Replace ALL current data with this backup?\n\n'
                                                 'A safety copy of the current data is made automatically first.'):
            return
        try:
            safety = self.db.restore(p)
        except Exception as e:
            messagebox.showerror(APP, str(e)); return
        self.sel_unit = ALL; self.refresh_all(); self._apply_permissions()
        messagebox.showinfo(APP, f'Backup restored.\n\nThe data you had before was saved first:\n{safety}')

    def open_folder(self):
        d = os.path.dirname(self.db.path)
        if sys.platform.startswith('win'):
            os.startfile(d)  # noqa
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', d])


def main():
    path = None
    if '--db' in sys.argv:
        path = sys.argv[sys.argv.index('--db') + 1]
    app = App(StaffDB(path))
    if app.ok:
        app.mainloop()


if __name__ == '__main__':
    main()

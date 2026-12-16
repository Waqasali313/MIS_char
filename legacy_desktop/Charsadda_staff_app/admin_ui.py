"""Dialogs for login, accounts, change log, backups, PDF reports and the sanctioned-strength import."""
import datetime as dt
import os
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import reports
import sanction_io
from staff_db import ROLES, password_problem

BLUE = '#1f3a93'; MUTED = '#5d6463'; RED = '#b03a2e'


def open_file(path):
    try:
        if sys.platform.startswith('win'):
            os.startfile(path)  # noqa
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', path])
    except Exception:
        pass


def _center(w, parent=None):
    w.update_idletasks()
    sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
    ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
    w.geometry(f'+{max(0, (sw - ww) // 2)}+{max(0, (sh - wh) // 3)}')


# ------------------------------------------------------------------ login
class LoginDialog(tk.Toplevel):
    """Modal login. mode='login' (start / switch user) or 'unlock' (idle lock: same user, or switch)."""

    def __init__(self, root, db, app_name, mode='login', username=''):
        super().__init__(root)
        self.db = db; self.user = None; self.mode = mode
        self.title(f'{app_name} – {"Locked" if mode == "unlock" else "Log in"}')
        self.resizable(False, False); self.protocol('WM_DELETE_WINDOW', self.cancel)
        top = tk.Frame(self, bg=BLUE); top.pack(fill='x')
        tk.Label(top, text='DISTRICT POLICE CHARSADDA', bg=BLUE, fg='white', font=('', 13, 'bold')).pack(padx=30, pady=(14, 0))
        tk.Label(top, text='Staff Manager', bg=BLUE, fg='#dfe6ff').pack(pady=(0, 12))
        f = ttk.Frame(self, padding=22); f.pack()
        if mode == 'unlock':
            ttk.Label(f, text=f'Locked after inactivity. Enter the password for {username}\nor log in as another user.',
                      foreground=MUTED, justify='left').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 10))
        self.u = tk.StringVar(value=username); self.p = tk.StringVar()
        ttk.Label(f, text='User name').grid(row=1, column=0, sticky='w', pady=4)
        ue = ttk.Entry(f, textvariable=self.u, width=28); ue.grid(row=1, column=1, pady=4, padx=(8, 0))
        ttk.Label(f, text='Password').grid(row=2, column=0, sticky='w', pady=4)
        pe = ttk.Entry(f, textvariable=self.p, show='•', width=28); pe.grid(row=2, column=1, pady=4, padx=(8, 0))
        self.msg = ttk.Label(f, text='', foreground=RED, wraplength=300); self.msg.grid(row=3, column=0, columnspan=2, sticky='w')
        fg = tk.Label(f, text='Forgot password? (administrator)', fg=BLUE, cursor='hand2', font=('', 9, 'underline'))
        fg.grid(row=4, column=0, columnspan=2, sticky='w', pady=(6, 0)); fg.bind('<Button-1>', lambda e: self.forgot())
        b = ttk.Frame(f); b.grid(row=5, column=0, columnspan=2, sticky='e', pady=(12, 0))
        ttk.Button(b, text='Exit' if mode == 'login' else 'Close app', command=self.cancel).pack(side='right')
        ttk.Button(b, text='Log in', style='Accent.TButton', command=self.ok).pack(side='right', padx=6)
        self.bind('<Return>', lambda e: self.ok()); self.bind('<Escape>', lambda e: self.cancel())
        (pe if username else ue).focus_set()
        _center(self); self.grab_set(); self.lift(); self.attributes('-topmost', True)
        self.after(300, lambda: self.attributes('-topmost', False))

    def ok(self):
        try:
            self.user = self.db.authenticate(self.u.get(), self.p.get())
        except ValueError as e:
            self.p.set(''); self.msg.configure(text=str(e)); return
        if self.user['must_change']:
            d = ChangePasswordDialog(self, self.db, forced=True)
            self.wait_window(d)
            if not d.done:
                self.db.logout(); self.user = None
                self.msg.configure(text='You must set a new password before continuing.'); return
            self.user = self.db.user
        if self.user['role'] == 'admin' and not self.db.has_recovery_key(self.user['id']):
            if messagebox.askyesno('Recovery key', 'Your administrator account has no recovery key yet.\n\n'
                                   'Without it, a forgotten administrator password cannot be recovered.\n'
                                   'Create one now? (It takes a minute: write it down or save it.)', parent=self):
                key = self.db._set_recovery_key(self.user['id'], 'created at log-in')
                self.wait_window(RecoveryKeyDialog(self, key, self.user['username']))
        self.destroy()

    def forgot(self):
        d = ForgotPasswordDialog(self, self.db, self.u.get()); self.wait_window(d)
        if d.username:
            self.u.set(d.username); self.p.set('')
            self.msg.configure(text='Password changed. Log in with the new password.', foreground='#1b7f3b')

    def cancel(self):
        self.user = None; self.destroy()


class FirstAdminDialog(tk.Toplevel):
    """Shown once, when the database has no accounts: create the first administrator."""

    def __init__(self, root, db, app_name):
        super().__init__(root)
        self.db = db; self.done = False; self.username = ''
        self.title(f'{app_name} – first-time setup'); self.resizable(False, False)
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        f = ttk.Frame(self, padding=22); f.pack()
        ttk.Label(f, text='Create the administrator account', style='Head.TLabel').grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(f, text='This account can add other users (data entry, viewers), change sanctioned strength,\n'
                          'restore backups and see the change log. Next you get a recovery key for a forgotten password.',
                  foreground=MUTED, justify='left').grid(row=1, column=0, columnspan=2, sticky='w', pady=(4, 12))
        self.v = {k: tk.StringVar() for k in ('user', 'name', 'p1', 'p2')}
        self.v['user'].set('admin')
        for i, (k, lab, show) in enumerate([('user', 'User name', ''), ('name', 'Full name / designation', ''),
                                            ('p1', 'Password', '•'), ('p2', 'Repeat password', '•')], start=2):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=4)
            ttk.Entry(f, textvariable=self.v[k], show=show, width=32).grid(row=i, column=1, pady=4, padx=(8, 0))
        ttk.Label(f, text='At least 8 characters, with letters and a digit.', foreground=MUTED).grid(row=6, column=1, sticky='w', padx=(8, 0))
        self.msg = ttk.Label(f, text='', foreground=RED, wraplength=380); self.msg.grid(row=7, column=0, columnspan=2, sticky='w', pady=(6, 0))
        ttk.Button(f, text='Create account', style='Accent.TButton', command=self.ok).grid(row=8, column=1, sticky='e', pady=(10, 0))
        self.bind('<Return>', lambda e: self.ok())
        _center(self); self.grab_set(); self.lift()

    def ok(self):
        v = {k: x.get() for k, x in self.v.items()}
        if v['p1'] != v['p2']:
            self.msg.configure(text='The two passwords do not match.'); return
        try:
            uid = self.db.create_user(v['user'], v['name'], 'admin', v['p1'])
        except ValueError as e:
            self.msg.configure(text=str(e)); return
        key = self.db._set_recovery_key(uid, 'created with the first administrator account')
        self.withdraw()
        self.wait_window(RecoveryKeyDialog(self.master, key, v['user'].strip()))
        self.username = v['user'].strip(); self.done = True; self.destroy()


class ChangePasswordDialog(tk.Toplevel):
    def __init__(self, root, db, forced=False):
        super().__init__(root)
        self.db = db; self.done = False
        self.title('Set a new password' if forced else 'Change password'); self.resizable(False, False)
        f = ttk.Frame(self, padding=20); f.pack()
        if forced:
            ttk.Label(f, text='Your password was set by the administrator.\nPlease choose your own password now.',
                      foreground=MUTED, justify='left').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
        self.v = {k: tk.StringVar() for k in ('old', 'p1', 'p2')}
        for i, (k, lab) in enumerate([('old', 'Current password'), ('p1', 'New password'), ('p2', 'Repeat new password')], start=1):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=4)
            ttk.Entry(f, textvariable=self.v[k], show='•', width=28).grid(row=i, column=1, pady=4, padx=(8, 0))
        self.msg = ttk.Label(f, text='', foreground=RED, wraplength=330); self.msg.grid(row=4, column=0, columnspan=2, sticky='w')
        ttk.Button(f, text='Save', style='Accent.TButton', command=self.ok).grid(row=5, column=1, sticky='e', pady=(10, 0))
        self.bind('<Return>', lambda e: self.ok())
        _center(self); self.transient(root); self.grab_set()

    def ok(self):
        v = {k: x.get() for k, x in self.v.items()}
        if v['p1'] != v['p2']:
            self.msg.configure(text='The new passwords do not match.'); return
        try:
            self.db.change_password(v['old'], v['p1'])
        except ValueError as e:
            self.msg.configure(text=str(e)); return
        self.done = True; self.destroy()


class RecoveryKeyDialog(tk.Toplevel):
    """Shows a new administrator recovery key once. Closing needs the 'I have saved it' tick."""

    def __init__(self, root, key, username):
        super().__init__(root)
        self.key = key; self.username = username
        self.title('Administrator recovery key'); self.resizable(False, False)
        self.protocol('WM_DELETE_WINDOW', self.close)
        f = ttk.Frame(self, padding=22); f.pack()
        ttk.Label(f, text=f'Recovery key for administrator "{username}"', style='Head.TLabel').grid(row=0, column=0, columnspan=3, sticky='w')
        ttk.Label(f, text='If you forget your password, click "Forgot password?" on the log-in window and enter this key\n'
                          'to set a new password. Each key works once; after use you get a new one.',
                  foreground=MUTED, justify='left').grid(row=1, column=0, columnspan=3, sticky='w', pady=(4, 10))
        e = tk.Entry(f, font=('Courier', 20, 'bold'), justify='center', width=26, relief='solid', bd=1,
                     readonlybackground='#fffbe6', fg='#1e2b2a')
        e.insert(0, key); e.configure(state='readonly'); e.grid(row=2, column=0, columnspan=3, pady=(0, 10), ipady=8)
        ttk.Label(f, text='• Write it on paper and keep it in a sealed envelope in the office safe, or save it to a USB drive.\n'
                          '• Do NOT keep it on this computer next to the app – anyone with the key can take over this account.\n'
                          '• This key is shown only now. You can make a new one later: Account → My recovery key…',
                  justify='left').grid(row=3, column=0, columnspan=3, sticky='w')
        b = ttk.Frame(f); b.grid(row=4, column=0, columnspan=3, sticky='we', pady=(12, 0))
        ttk.Button(b, text='Copy', command=self.copy).pack(side='left')
        ttk.Button(b, text='Save to a file…', command=self.save).pack(side='left', padx=6)
        self.ok = tk.BooleanVar()
        ttk.Checkbutton(f, text='I have written down or saved the recovery key', variable=self.ok,
                        command=lambda: self.done_btn.state(['!disabled'] if self.ok.get() else ['disabled'])).grid(
            row=5, column=0, columnspan=2, sticky='w', pady=(12, 0))
        self.done_btn = ttk.Button(f, text='Done', style='Accent.TButton', command=self.close)
        self.done_btn.grid(row=5, column=2, sticky='e', pady=(12, 0)); self.done_btn.state(['disabled'])
        _center(self); self.grab_set(); self.lift(); self.attributes('-topmost', True)
        self.after(300, lambda: self.attributes('-topmost', False))

    def copy(self):
        self.clipboard_clear(); self.clipboard_append(self.key)

    def save(self):
        p = filedialog.asksaveasfilename(parent=self, defaultextension='.txt', initialfile='Charsadda_staff_app_recovery_key.txt',
                                         filetypes=[('Text file', '*.txt')], title='Save the recovery key (preferably on a USB drive)')
        if p:
            with open(p, 'w', encoding='utf-8') as fh:
                fh.write(f'District Police Charsadda – Staff Manager\nAdministrator recovery key\n\nUser name: {self.username}\n'
                         f'Recovery key: {self.key}\nCreated: {dt.datetime.now():%Y-%m-%d %H:%M}\n\n'
                         'Use: log-in window -> "Forgot password? (administrator)". The key works once.\n'
                         'Keep this file away from the computer that runs the app.\n')
            messagebox.showinfo('Recovery key', f'Saved to\n{p}', parent=self)

    def close(self):
        if not self.ok.get():
            messagebox.showwarning('Recovery key', 'Write down or save the key first, then tick the box.', parent=self); return
        self.destroy()


class ForgotPasswordDialog(tk.Toplevel):
    """Set a new administrator password with the recovery key."""

    def __init__(self, root, db, username=''):
        super().__init__(root)
        self.db = db; self.username = None
        self.title('Forgot password – administrator'); self.resizable(False, False)
        f = ttk.Frame(self, padding=20); f.pack()
        ttk.Label(f, text='Set a new password with your recovery key', style='Head.TLabel').grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(f, text='Only for administrators. Other users: ask an administrator to reset your password\n'
                          '(Account → User accounts… → Reset password).', foreground=MUTED, justify='left').grid(
            row=1, column=0, columnspan=2, sticky='w', pady=(4, 10))
        self.v = {k: tk.StringVar() for k in ('user', 'key', 'p1', 'p2')}
        self.v['user'].set(username)
        for i, (k, lab, show) in enumerate([('user', 'Administrator user name', ''), ('key', 'Recovery key', ''),
                                            ('p1', 'New password', '•'), ('p2', 'Repeat new password', '•')], start=2):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=4)
            ttk.Entry(f, textvariable=self.v[k], show=show, width=32,
                      font=('Courier', 11) if k == 'key' else None).grid(row=i, column=1, pady=4, padx=(8, 0))
        ttk.Label(f, text='Key like K7P2M-QX9RT-4HD8W-ZB3NC (dashes and capitals optional).', foreground=MUTED).grid(
            row=6, column=1, sticky='w', padx=(8, 0))
        self.msg = ttk.Label(f, text='', foreground=RED, wraplength=400); self.msg.grid(row=7, column=0, columnspan=2, sticky='w', pady=(6, 0))
        b = ttk.Frame(f); b.grid(row=8, column=0, columnspan=2, sticky='e', pady=(10, 0))
        ttk.Button(b, text='Cancel', command=self.destroy).pack(side='right')
        ttk.Button(b, text='Set new password', style='Accent.TButton', command=self.ok).pack(side='right', padx=6)
        self.bind('<Return>', lambda e: self.ok()); self.bind('<Escape>', lambda e: self.destroy())
        _center(self); self.transient(root); self.grab_set()

    def ok(self):
        v = {k: x.get() for k, x in self.v.items()}
        if v['p1'] != v['p2']:
            self.msg.configure(text='The new passwords do not match.'); return
        try:
            new_key = self.db.recover_password(v['user'], v['key'], v['p1'])
        except ValueError as e:
            self.msg.configure(text=str(e)); return
        self.withdraw()
        messagebox.showinfo('Password changed', 'Your new password is set.\n\nThe old recovery key is now used up. '
                            'The next window shows your NEW recovery key – write it down or save it.', parent=self.master)
        self.wait_window(RecoveryKeyDialog(self.master, new_key, v['user'].strip()))
        self.username = v['user'].strip(); self.destroy()


class NewRecoveryKeyDialog(tk.Toplevel):
    """Account → My recovery key…: confirm the password, then issue a new key."""

    def __init__(self, root, db):
        super().__init__(root)
        self.db = db
        self.title('My recovery key'); self.resizable(False, False)
        f = ttk.Frame(self, padding=20); f.pack()
        has = db.has_recovery_key(db.user['id'])
        ttk.Label(f, text=('You already have a recovery key. Making a new one stops the old key from working.'
                           if has else 'You have no recovery key yet.') + '\nEnter your password to make a new key.',
                  justify='left').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
        self.p = tk.StringVar()
        ttk.Label(f, text='Password').grid(row=1, column=0, sticky='w')
        pe = ttk.Entry(f, textvariable=self.p, show='•', width=28); pe.grid(row=1, column=1, padx=(8, 0)); pe.focus_set()
        self.msg = ttk.Label(f, text='', foreground=RED); self.msg.grid(row=2, column=0, columnspan=2, sticky='w')
        b = ttk.Frame(f); b.grid(row=3, column=0, columnspan=2, sticky='e', pady=(10, 0))
        ttk.Button(b, text='Cancel', command=self.destroy).pack(side='right')
        ttk.Button(b, text='Make new key', style='Accent.TButton', command=self.ok).pack(side='right', padx=6)
        self.bind('<Return>', lambda e: self.ok())
        _center(self); self.transient(root); self.grab_set()

    def ok(self):
        try:
            key = self.db.make_recovery_key(self.p.get())
        except (ValueError, PermissionError) as e:
            self.msg.configure(text=str(e)); return
        self.withdraw()
        self.wait_window(RecoveryKeyDialog(self.master, key, self.db.user['username']))
        self.destroy()


# ------------------------------------------------------------------ users
class UsersWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app; self.db = app.db
        self.title('User accounts'); self.geometry('820x430'); self.transient(app); self.grab_set()
        f = ttk.Frame(self, padding=12); f.pack(fill='both', expand=True)
        ttk.Label(f, text='User accounts', style='Head.TLabel').pack(anchor='w')
        ttk.Label(f, text='Administrator: everything.  Data entry: add / edit / transfer staff, import staff, exports, backups.  '
                          'Viewer: look, find and print reports without CNIC / phone.', foreground=MUTED, wraplength=780).pack(anchor='w', pady=(2, 8))
        cols = ('User name', 'Full name', 'Role', 'Status', 'Last login')
        self.t = ttk.Treeview(f, columns=cols, show='headings', height=10)
        for c, w in zip(cols, (130, 220, 160, 90, 140)):
            self.t.heading(c, text=c); self.t.column(c, width=w)
        self.t.pack(fill='both', expand=True)
        self.t.bind('<Double-1>', lambda e: self.edit())
        b = ttk.Frame(f); b.pack(fill='x', pady=(8, 0))
        ttk.Button(b, text='+ New user', style='Accent.TButton', command=self.new).pack(side='left')
        ttk.Button(b, text='Edit role / enable / disable', command=self.edit).pack(side='left', padx=6)
        ttk.Button(b, text='Reset password…', command=self.reset).pack(side='left')
        ttk.Button(b, text='Close', command=self.destroy).pack(side='right')
        self.load()

    def load(self):
        self.t.delete(*self.t.get_children())
        for u in self.db.list_users():
            self.t.insert('', 'end', iid=str(u['id']), values=(u['username'], u['full_name'], ROLES[u['role']],
                                                               'active' if u['active'] else 'disabled', u['last_login'] or '–'))

    def _sel(self):
        s = self.t.selection()
        if not s:
            messagebox.showinfo('Users', 'Select a user first.', parent=self); return None
        return int(s[0])

    def _form(self, title, user=None):
        w = tk.Toplevel(self); w.title(title); w.transient(self); w.grab_set(); w.resizable(False, False)
        f = ttk.Frame(w, padding=16); f.pack()
        v = dict(user=tk.StringVar(value=user['username'] if user else ''), name=tk.StringVar(value=user['full_name'] if user else ''),
                 role=tk.StringVar(value=ROLES[user['role']] if user else ROLES['data_entry']),
                 active=tk.BooleanVar(value=bool(user['active']) if user else True), p1=tk.StringVar(), p2=tk.StringVar())
        rows = [('User name', ttk.Entry(f, textvariable=v['user'], width=30, state='disabled' if user else 'normal')),
                ('Full name / designation', ttk.Entry(f, textvariable=v['name'], width=30)),
                ('Role', ttk.Combobox(f, textvariable=v['role'], values=list(ROLES.values()), state='readonly', width=28))]
        if user:
            rows.append(('', ttk.Checkbutton(f, text='Account enabled', variable=v['active'])))
        else:
            rows += [('Temporary password', ttk.Entry(f, textvariable=v['p1'], show='•', width=30)),
                     ('Repeat password', ttk.Entry(f, textvariable=v['p2'], show='•', width=30))]
        for i, (lab, wid) in enumerate(rows):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=4); wid.grid(row=i, column=1, sticky='w', pady=4, padx=(8, 0))
        if not user:
            ttk.Label(f, text='The user must choose their own password at first login.', foreground=MUTED).grid(
                row=len(rows), column=0, columnspan=2, sticky='w')
        msg = ttk.Label(f, text='', foreground=RED, wraplength=330); msg.grid(row=len(rows) + 1, column=0, columnspan=2, sticky='w')
        role_key = {lab: k for k, lab in ROLES.items()}

        def save():
            try:
                if user:
                    self.db.update_user(user['id'], v['name'].get(), role_key[v['role'].get()], v['active'].get())
                else:
                    if v['p1'].get() != v['p2'].get():
                        msg.configure(text='The passwords do not match.'); return
                    self.db.create_user(v['user'].get(), v['name'].get(), role_key[v['role'].get()], v['p1'].get(), must_change=True)
            except (ValueError, PermissionError) as e:
                msg.configure(text=str(e)); return
            w.destroy(); self.load()
        ttk.Button(f, text='Save', style='Accent.TButton', command=save).grid(row=len(rows) + 2, column=1, sticky='e', pady=(10, 0))

    def new(self):
        self._form('New user')

    def edit(self):
        uid = self._sel()
        if uid:
            self._form('Edit user', self.db.con.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone())

    def reset(self):
        uid = self._sel()
        if not uid:
            return
        u = self.db.con.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
        w = tk.Toplevel(self); w.title('Reset password'); w.transient(self); w.grab_set()
        f = ttk.Frame(w, padding=16); f.pack()
        ttk.Label(f, text=f'Temporary password for {u["username"]}:').grid(row=0, column=0, columnspan=2, sticky='w')
        p = tk.StringVar(); ttk.Entry(f, textvariable=p, show='•', width=30).grid(row=1, column=0, pady=6)
        msg = ttk.Label(f, text='', foreground=RED, wraplength=300); msg.grid(row=2, column=0, sticky='w')

        def go():
            try:
                self.db.reset_password(uid, p.get())
            except (ValueError, PermissionError) as e:
                msg.configure(text=str(e)); return
            w.destroy(); messagebox.showinfo('Users', f'Password reset. {u["username"]} must choose a new one at next login.', parent=self)
        ttk.Button(f, text='Reset', style='Accent.TButton', command=go).grid(row=3, column=0, sticky='e')


# ------------------------------------------------------------------ change log
class AuditWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app; self.db = app.db
        self.title('Change log – who did what'); self.geometry('1180x620'); self.transient(app)
        f = ttk.Frame(self, padding=10); f.pack(fill='both', expand=True)
        row = ttk.Frame(f); row.pack(fill='x', pady=(0, 6))
        self.txt = tk.StringVar(); self.usr = tk.StringVar(value='(all users)')
        self.d0 = tk.StringVar(value=(dt.date.today() - dt.timedelta(days=30)).isoformat()); self.d1 = tk.StringVar(value=dt.date.today().isoformat())
        ttk.Label(row, text='Text').pack(side='left')
        e = ttk.Entry(row, textvariable=self.txt, width=26); e.pack(side='left', padx=(4, 10)); e.bind('<Return>', lambda ev: self.load())
        ttk.Label(row, text='User').pack(side='left')
        users = ['(all users)'] + sorted({r[0] for r in self.db.con.execute('SELECT DISTINCT username FROM audit')})
        ttk.Combobox(row, textvariable=self.usr, values=users, state='readonly', width=16).pack(side='left', padx=(4, 10))
        ttk.Label(row, text='From').pack(side='left'); ttk.Entry(row, textvariable=self.d0, width=11).pack(side='left', padx=4)
        ttk.Label(row, text='to').pack(side='left'); ttk.Entry(row, textvariable=self.d1, width=11).pack(side='left', padx=(4, 10))
        ttk.Button(row, text='Show', style='Accent.TButton', command=self.load).pack(side='left')
        ttk.Button(row, text='Export CSV…', command=self.export).pack(side='left', padx=6)
        ttk.Button(row, text='Verify integrity', command=self.verify).pack(side='left')
        cols = ('Time', 'User', 'Action', 'Item type', 'Item', 'Details')
        fr = ttk.Frame(f); fr.pack(fill='both', expand=True)
        self.t = ttk.Treeview(fr, columns=cols, show='headings')
        for c, w in zip(cols, (130, 80, 160, 90, 170, 500)):
            self.t.heading(c, text=c); self.t.column(c, width=w, stretch=c == 'Details')
        vs = ttk.Scrollbar(fr, command=self.t.yview); self.t.configure(yscrollcommand=vs.set)
        self.t.pack(side='left', fill='both', expand=True); vs.pack(side='right', fill='y')
        self.t.tag_configure('warn', foreground=RED)
        self.t.bind('<Double-1>', self.show_row)
        self.count = ttk.Label(f, text='', foreground=MUTED); self.count.pack(anchor='w', pady=(4, 0))
        self.rows = []; self.load()

    def load(self):
        u = '' if self.usr.get() == '(all users)' else self.usr.get()
        self.rows = self.db.audit_rows(self.txt.get(), u, self.d0.get().strip(), self.d1.get().strip())
        self.t.delete(*self.t.get_children())
        for r in self.rows:
            tag = ('warn',) if r['action'] in ('login failed', 'delete staff', 'delete unit', 'restore') else ()
            self.t.insert('', 'end', iid=str(r['id']), values=(r['at'], r['username'], r['action'], r['entity'],
                                                               r['entity_name'] or '', r['details'] or ''), tags=tag)
        self.count.configure(text=f'{len(self.rows)} entries' + (' (latest 5000)' if len(self.rows) == 5000 else '')
                             + '   •   double-click an entry to read it in full')

    def show_row(self, e):
        iid = self.t.identify_row(e.y)
        if iid:
            r = next(x for x in self.rows if str(x['id']) == iid)
            messagebox.showinfo('Change log entry', f'{r["at"]}   {r["username"]}\n{r["action"]} – {r["entity"]}: {r["entity_name"] or ""}\n\n'
                                                    f'{r["details"] or ""}', parent=self)

    def export(self):
        p = filedialog.asksaveasfilename(parent=self, defaultextension='.csv', initialfile=f'change_log_{dt.date.today()}.csv')
        if p:
            self.db.export_audit_csv(p, self.rows); messagebox.showinfo('Change log', f'Saved:\n{p}', parent=self)

    def verify(self):
        ok, n, bad = self.db.verify_audit()
        if ok:
            messagebox.showinfo('Change log', f'All {n} entries are intact – no entry was edited or removed from the middle of the log.\n\n'
                                              'Note: this check cannot detect removal of the newest entries; keep regular backups.', parent=self)
        else:
            messagebox.showerror('Change log', f'The log has been altered outside the app at entry no. {bad} '
                                               f'(entries before it are intact). Compare with a backup.', parent=self)


# ------------------------------------------------------------------ backups
class BackupSettingsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app; self.db = app.db
        self.title('Automatic backups'); self.transient(app); self.grab_set(); self.resizable(False, False)
        f = ttk.Frame(self, padding=16); f.pack()
        ttk.Label(f, text='Automatic backups', style='Head.TLabel').grid(row=0, column=0, columnspan=3, sticky='w')
        ttk.Label(f, text='A copy is made once a day (when the app starts, every hour while open, and on exit), and before '
                          'restores and imports.\nCopies older than the number kept are deleted automatically.',
                  foreground=MUTED, justify='left').grid(row=1, column=0, columnspan=3, sticky='w', pady=(2, 10))
        self.v = dict(d1=tk.StringVar(value=self.db.backup_dir()), d2=tk.StringVar(value=self.db.get_setting('backup_dir2')),
                      keep=tk.StringVar(value=self.db.get_setting('backup_keep', '30')),
                      lock=tk.StringVar(value=self.db.get_setting('lock_minutes', '15')))
        for i, (k, lab, browse) in enumerate([('d1', 'Backup folder', True), ('d2', 'Second copy to (USB / network, optional)', True),
                                              ('keep', 'Number of copies to keep', False),
                                              ('lock', 'Lock the app after idle minutes (0 = never)', False)], start=2):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky='w', pady=4)
            ttk.Entry(f, textvariable=self.v[k], width=46 if browse else 8).grid(row=i, column=1, sticky='w', pady=4, padx=8)
            if browse:
                ttk.Button(f, text='Browse…', command=lambda k=k: self._browse(k)).grid(row=i, column=2)
        bl = self.db.list_backups()
        ttk.Label(f, text=f'Last backup: {self.db.get_setting("last_backup") or "never"}   •   {len(bl)} copies in the backup folder',
                  foreground=MUTED).grid(row=6, column=0, columnspan=3, sticky='w', pady=(8, 0))
        b = ttk.Frame(f); b.grid(row=7, column=0, columnspan=3, sticky='e', pady=(12, 0))
        ttk.Button(b, text='Open backup folder', command=lambda: open_file(self.db.backup_dir())).pack(side='left')
        ttk.Button(b, text='Back up now', command=self.now).pack(side='left', padx=6)
        ttk.Button(b, text='Save', style='Accent.TButton', command=self.save).pack(side='left')
        ttk.Button(b, text='Cancel', command=self.destroy).pack(side='left', padx=(6, 0))

    def _browse(self, k):
        d = filedialog.askdirectory(parent=self, initialdir=self.v[k].get() or os.path.expanduser('~'))
        if d:
            self.v[k].set(d)

    def save(self):
        try:
            keep = int(self.v['keep'].get()); lock = int(self.v['lock'].get())
            if keep < 3 or lock < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror('Backups', 'Copies to keep must be a whole number of at least 3; idle minutes 0 or more.', parent=self); return
        d1 = self.v['d1'].get().strip()
        default = os.path.join(os.path.dirname(os.path.abspath(self.db.path)), 'backups')
        try:
            self.db.set_setting('backup_dir', '' if os.path.normpath(d1) == os.path.normpath(default) else d1)
            self.db.set_setting('backup_dir2', self.v['d2'].get().strip())
            self.db.set_setting('backup_keep', keep); self.db.set_setting('lock_minutes', lock)
        except PermissionError as e:
            messagebox.showerror('Backups', str(e), parent=self); return
        self.destroy(); self.app.after_settings_change()

    def now(self):
        p, warns = self.db.auto_backup('manual')
        messagebox.showinfo('Backups', f'Backup saved:\n{p}' + ('\n\n' + '\n'.join(warns) if warns else ''), parent=self)


# ------------------------------------------------------------------ PDF reports
class ReportsDialog(tk.Toplevel):
    KINDS = [('station', 'Sanctioned strength return – one police station / post'),
             ('district', 'District vacancy statement – all police stations × ranks'),
             ('roll', 'Nominal roll of staff'),
             ('resources', 'Vehicles, weapons and equipment statement'),
             ('roster', 'Daily duty roster – one police station'),
             ('naka', 'Nakabandi / patrol duty sheet – one police station'),
             ('distance', 'Distance and travel-time chart between police stations')]

    def __init__(self, app, kind=None, date=None):
        super().__init__(app)
        self.app = app; self.db = app.db
        self.title('Print reports (PDF)'); self.transient(app); self.grab_set(); self.resizable(False, False)
        f = ttk.Frame(self, padding=16); f.pack()
        ttk.Label(f, text='Print reports', style='Head.TLabel').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
        self.kind = tk.StringVar(value=kind or 'station')
        units = sorted(self.app.unit_names, key=lambda n: (not n.startswith('PS '), n))
        sel = self.app.units.get(self.app.sel_unit) if isinstance(self.app.sel_unit, int) else None
        self.unit = tk.StringVar(value=sel['name'] if sel else (units[0] if units else ''))
        self.scope = tk.StringVar(value=sel['name'] if sel and kind == 'resources' else 'District Charsadda')
        self.posts = tk.BooleanVar(value=True); self.personal = tk.BooleanVar(value=False); self.out = tk.BooleanVar(value=False)
        self.date = tk.StringVar(value=date or dt.date.today().isoformat())
        self.lang = tk.StringVar(value='ur' if __import__('urdu').language() == 'ur' else 'en')
        self.dist_fmt = tk.StringVar(value='pdf')
        r = 1
        for k, txt in self.KINDS:
            ttk.Radiobutton(f, text=txt, variable=self.kind, value=k, command=self._update).grid(row=r, column=0, columnspan=2, sticky='w', pady=1); r += 1
        ttk.Separator(f).grid(row=r, column=0, columnspan=2, sticky='ew', pady=8); r += 1
        self.opts = ttk.Frame(f); self.opts.grid(row=r, column=0, columnspan=2, sticky='w'); r += 1
        o = self.opts
        scopes = ['District Charsadda'] + [f'{sd} sub-division' for sd in sorted({u['subdivision'] for u in self.app.units.values() if u['subdivision']})] + units
        self.w_unit = (ttk.Label(o, text='Station / post / office'), ttk.Combobox(o, textvariable=self.unit, values=units, state='readonly', width=32))
        self.w_scope = (ttk.Label(o, text='For'), ttk.Combobox(o, textvariable=self.scope, values=scopes, state='readonly', width=32))
        self.w_date = (ttk.Label(o, text='Date (YYYY-MM-DD)'), ttk.Entry(o, textvariable=self.date, width=14))
        self.w_posts = ttk.Checkbutton(o, text='Include its police posts / check posts', variable=self.posts)
        self.w_out = ttk.Checkbutton(o, text='Include transferred out / retired', variable=self.out)
        self.w_pers = ttk.Checkbutton(o, text='Include CNIC and phone numbers (marked CONFIDENTIAL)', variable=self.personal)
        self.w_dist = (ttk.Radiobutton(o, text='PDF – the 13 police stations', variable=self.dist_fmt, value='pdf'),
                       ttk.Radiobutton(o, text='Excel – every station, post and office', variable=self.dist_fmt, value='xlsx'))
        if not self.db.can('export_data'):
            self.w_pers.state(['disabled'])
        lf = ttk.Frame(f); lf.grid(row=r, column=0, columnspan=2, sticky='w', pady=(8, 0)); r += 1
        ttk.Label(lf, text='Language:').pack(side='left')
        ttk.Radiobutton(lf, text='English', variable=self.lang, value='en').pack(side='left', padx=6)
        ttk.Radiobutton(lf, text='Urdu', variable=self.lang, value='ur').pack(side='left')
        b = ttk.Frame(f); b.grid(row=r, column=0, columnspan=2, sticky='e', pady=(12, 0))
        ttk.Button(b, text='Cancel', command=self.destroy).pack(side='right')
        ttk.Button(b, text='Create', style='Accent.TButton', command=self.go).pack(side='right', padx=6)
        self._update()
        self.bind('<Escape>', lambda e: self.destroy())

    def _update(self):
        for w in self.opts.winfo_children():
            w.grid_forget()
        k = self.kind.get(); r = 0
        def pair(p):
            nonlocal r
            p[0].grid(row=r, column=0, sticky='w', pady=2); p[1].grid(row=r, column=1, sticky='w', pady=2, padx=6); r += 1
        def one(w):
            nonlocal r
            w.grid(row=r, column=0, columnspan=2, sticky='w', pady=1); r += 1
        if k == 'station':
            pair(self.w_unit); one(self.w_posts); one(self.w_pers)
        elif k == 'roll':
            pair(self.w_scope); one(self.w_out); one(self.w_pers)
        elif k == 'resources':
            pair(self.w_scope)
        elif k in ('roster', 'naka'):
            pair(self.w_unit); pair(self.w_date); one(self.w_posts)
        elif k == 'distance':
            one(self.w_dist[0]); one(self.w_dist[1])
        if k == 'district':
            one(ttk.Label(self.opts, text='All police stations with their posts.', foreground=MUTED))

    def go(self):
        k = self.kind.get(); lang = self.lang.get()
        if k in ('roster', 'naka'):
            try:
                dt.date.fromisoformat(self.date.get().strip())
            except ValueError:
                messagebox.showerror('Reports', 'Date must be YYYY-MM-DD.', parent=self); return
        name = {'station': f'Strength_return_{self.unit.get()}', 'district': 'District_vacancy_statement',
                'roll': f'Nominal_roll_{self.scope.get()}', 'resources': f'Resources_{self.scope.get()}',
                'roster': f'Duty_roster_{self.unit.get()}_{self.date.get()}', 'naka': f'Nakabandi_sheet_{self.unit.get()}_{self.date.get()}',
                'distance': 'Distance_chart'}[k]
        if lang == 'ur':
            name += '_Urdu'
        ext = '.xlsx' if k == 'distance' and self.dist_fmt.get() == 'xlsx' else '.pdf'
        safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in name).strip('_')
        p = filedialog.asksaveasfilename(parent=self, defaultextension=ext, filetypes=[('PDF', '*.pdf')] if ext == '.pdf' else [('Excel', '*.xlsx')],
                                         initialfile=f'{safe}{"" if k in ("roster", "naka") else "_" + str(dt.date.today())}{ext}')
        if not p:
            return
        self.configure(cursor='watch'); self.update_idletasks()
        try:
            uid = self.app.unit_names.get(self.unit.get())
            uids = [uid] + (self.db.children(uid) if self.posts.get() else []) if uid else []
            if k == 'station':
                reports.station_return(self.db, uid, p, self.posts.get(), self.personal.get(), lang)
            elif k == 'district':
                reports.district_statement(self.db, p, lang)
            elif k == 'roll':
                ids, label = self._scope_ids()
                reports.staff_list(self.db, p, ids, label, self.personal.get(), self.out.get(), lang)
            elif k == 'resources':
                ids, label = self._scope_ids()
                reports.resources_statement(self.db, p, ids, label, lang)
            elif k == 'roster':
                reports.duty_roster(self.db, p, self.date.get().strip(), uids, self.unit.get(), lang)
            elif k == 'naka':
                reports.nakabandi_sheet(self.db, p, self.date.get().strip(), uids, self.unit.get(), lang)
            elif k == 'distance':
                net = self.app.map.net; metric = self.app.map.metric()
                if ext == '.pdf':
                    ps = sorted((u for u in self.app.units.values() if u['kind'] == 'Police station'), key=lambda u: u['name'])
                    reports.distance_chart(self.db, net, p, [u['id'] for u in ps], metric, lang)
                else:
                    reports.distance_excel(self.db, net, p, sorted(self.app.units), metric)
        except PermissionError as e:
            self.configure(cursor=''); messagebox.showerror('Reports', str(e), parent=self); return
        except OSError as e:
            self.configure(cursor=''); messagebox.showerror('Reports', f'Could not write the file (is it open in another program?)\n\n{e}', parent=self); return
        self.destroy(); open_file(p)

    def _scope_ids(self):
        s = self.scope.get()
        if s == 'District Charsadda':
            return None, s
        if s.endswith(' sub-division'):
            sd = s[:-len(' sub-division')]
            top = [u['id'] for u in self.app.units.values() if u['parent_id'] is None and u['subdivision'] == sd]
            return top + [c for t in top for c in self.db.children(t)], s
        uid = self.app.unit_names[s]
        return [uid] + self.db.children(uid), s


# ------------------------------------------------------------------ sanctioned strength import
class SanctionImportPreview(tk.Toplevel):
    def __init__(self, app, path, result):
        super().__init__(app)
        self.app = app; self.db = app.db; self.path = path; self.res = result
        self.title('Import sanctioned strength – check before saving'); self.geometry('860x560'); self.transient(app); self.grab_set()
        f = ttk.Frame(self, padding=12); f.pack(fill='both', expand=True)
        ch, er, wa = result['changes'], result['errors'], result['warnings']
        ttk.Label(f, text=os.path.basename(path), style='Head.TLabel').pack(anchor='w')
        summary = f'{len(ch)} sanctioned numbers will change   •   {result["unchanged"]} unchanged   •   {len(er)} errors   •   {len(wa)} warnings'
        ttk.Label(f, text=summary, foreground=RED if er else BLUE).pack(anchor='w', pady=(2, 6))
        if er or wa:
            box = tk.Text(f, height=min(8, len(er) + len(wa) + 1), wrap='word', relief='flat', bg=self.cget('bg'))
            box.tag_configure('e', foreground=RED); box.tag_configure('w', foreground='#8a6d00')
            for e in er:
                box.insert('end', '✖ ' + e + '\n', 'e')
            for w in wa:
                box.insert('end', '⚠ ' + w + '\n', 'w')
            box.configure(state='disabled'); box.pack(fill='x', pady=(0, 6))
        cols = ('Unit', 'Rank', 'Current', 'New', 'Change', 'Cell')
        fr = ttk.Frame(f); fr.pack(fill='both', expand=True)
        t = ttk.Treeview(fr, columns=cols, show='headings')
        for c, w in zip(cols, (260, 90, 90, 90, 90, 80)):
            t.heading(c, text=c); t.column(c, width=w, anchor='w' if c == 'Unit' else 'center')
        vs = ttk.Scrollbar(fr, command=t.yview); t.configure(yscrollcommand=vs.set)
        t.pack(side='left', fill='both', expand=True); vs.pack(side='right', fill='y')
        t.tag_configure('up', foreground='#1b7f3b'); t.tag_configure('down', foreground=RED)
        for c in ch:
            d = c['new'] - c['old']
            t.insert('', 'end', values=(c['unit'], c['designation'], c['old'], c['new'], f'{d:+d}', c['cell']), tags=('up' if d > 0 else 'down',))
        b = ttk.Frame(f); b.pack(fill='x', pady=(8, 0))
        if er:
            ttk.Label(b, text='Nothing can be saved until the errors are corrected in the file. Fix them and import again.',
                      foreground=RED).pack(side='left')
        ttk.Button(b, text='Cancel', command=self.destroy).pack(side='right')
        sb = ttk.Button(b, text=f'Save {len(ch)} changes', style='Accent.TButton', command=self.apply)
        sb.pack(side='right', padx=6)
        if er or not ch:
            sb.state(['disabled'])

    def apply(self):
        try:
            n, bk = sanction_io.apply_changes(self.db, self.res, os.path.basename(self.path))
        except (ValueError, PermissionError) as e:
            messagebox.showerror('Import', str(e), parent=self); return
        self.destroy(); self.app.refresh_all()
        messagebox.showinfo('Import', f'{n} sanctioned numbers saved.\n\nA backup of the previous data was made first:\n{bk}')

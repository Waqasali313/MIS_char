"""Printable PDF reports (reportlab), in English or Urdu.

Reports: station strength return, district vacancy statement, nominal roll, resources statement (vehicles /
weapons / equipment), daily duty roster, nakabandi / patrol duty sheet, and distance / travel-time chart.
Every page carries the office heading on page 1, a footer with who generated it, when, and "Page x of y",
and a CONFIDENTIAL marking when CNIC / phone numbers are included. Each report is recorded in the change log.
Urdu reports run right-to-left and use Urdu names where they have been entered (English otherwise).
"""
import datetime as dt
import os

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import urdu

OFFICE = 'OFFICE OF THE DISTRICT POLICE OFFICER'
DISTRICT = 'CHARSADDA'
BLUE = colors.HexColor('#1f3a93'); LIGHT = colors.HexColor('#eef1f8'); RED = colors.HexColor('#b03a2e')
GRID = colors.HexColor('#9aa3b5')
_ss = getSampleStyleSheet()


class Ctx:
    """Language context for one report: fonts, direction, translations and names."""

    def __init__(self, lang='en'):
        self.ur = lang == 'ur' and urdu.register_pdf_fonts()
        self.lang = 'ur' if self.ur else 'en'
        self.font = 'Urdu' if self.ur else 'Helvetica'
        self.bold = 'Urdu-Bold' if self.ur else 'Helvetica-Bold'
        al = TA_RIGHT if self.ur else TA_LEFT
        k = 1.12 if self.ur else 1.0       # Naskh needs a little more line height
        mk = lambda n, **kw: ParagraphStyle(n, parent=_ss['Normal'], **kw)
        self.S_OFFICE = mk('office', fontName=self.bold, fontSize=13, alignment=TA_CENTER, leading=17 * k)
        self.S_TITLE = mk('title', fontName=self.bold, fontSize=12, alignment=TA_CENTER, textColor=BLUE, leading=16 * k, spaceBefore=4)
        self.S_SUB = mk('sub', fontName=self.font, fontSize=8.5, alignment=TA_CENTER, textColor=colors.HexColor('#444444'), leading=11 * k)
        self.S_H2 = mk('h2', fontName=self.bold, fontSize=10, textColor=BLUE, spaceBefore=8, spaceAfter=3, alignment=al, leading=13 * k)
        self.S_CELL = mk('cell', fontName=self.font, fontSize=7.6, leading=9.5 * k, alignment=al)
        self.S_NOTE = mk('note', fontName=self.font, fontSize=7.5, textColor=colors.HexColor('#555555'), leading=9.5 * k, alignment=al)

    def t(self, s):
        return urdu.R(s, self.lang)

    def s(self, v):
        """Any cell text: shaped if it contains Urdu."""
        return urdu.shape(v) if isinstance(v, str) else v

    def name(self, row, key='name', ur_key='name_ur'):
        if self.ur and ur_key in row.keys() and row[ur_key]:
            return row[ur_key]
        return row[key] or ''

    def p(self, text, style=None):
        from xml.sax.saxutils import escape
        return Paragraph(self.s(escape(str(text))) if text else '', style or self.S_CELL)

    P = p

    def row(self, r):
        return list(reversed(r)) if self.ur else list(r)


class _NumberedCanvas(rl_canvas.Canvas):
    """Two-pass canvas so the footer can say 'Page x of y'."""
    footer_left = ''
    confidential = False
    ctx = None

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._pages)
        for p in self._pages:
            self.__dict__.update(p)
            self._footer(n)
            super().showPage()
        super().save()

    def _footer(self, total):
        c = self.ctx; w, h = self._pagesize
        self.setStrokeColor(GRID); self.setLineWidth(0.5); self.line(15 * mm, 12 * mm, w - 15 * mm, 12 * mm)
        self.setFont('Helvetica', 7); self.setFillColor(colors.HexColor('#555555'))
        self.drawString(15 * mm, 8 * mm, self.footer_left)
        if c.ur:
            self.setFont('Urdu', 7.5)
            self.drawRightString(w - 15 * mm, 8 * mm, urdu.shape(f'صفحہ {self._pageNumber} از {total}'))
        else:
            self.drawRightString(w - 15 * mm, 8 * mm, f'Page {self._pageNumber} of {total}')
        if self.confidential:
            self.setFont('Helvetica-Bold', 7.5); self.setFillColor(RED)
            self.drawCentredString(w / 2, h - 8 * mm, 'CONFIDENTIAL – CONTAINS PERSONAL DATA (CNIC / PHONE)')


def _canvas_class(footer, confidential, ctx):
    return type('NC', (_NumberedCanvas,), {'footer_left': footer, 'confidential': confidential, 'ctx': ctx})


def _head(c, title, sub, title_suffix=''):
    today = dt.date.today().strftime('%d-%m-%Y' if c.ur else '%d %B %Y')
    as_on = f'{c.t("As on")} {today}'
    return [c.P(c.t(OFFICE), c.S_OFFICE), c.P(c.t(DISTRICT), c.S_OFFICE),
            c.P(c.t(title) + (' – ' + title_suffix if title_suffix else ''), c.S_TITLE),
            c.P(f'{sub}{" • " if sub else ""}{as_on}', c.S_SUB), Spacer(1, 3 * mm)]


def _table(c, data, widths, total_row=False, red_cols=(), num_from=2, head_rows=1, zebra=True, font_size=7.8, valign='MIDDLE'):
    """data/widths/red_cols/num_from are given left-to-right; Urdu tables are mirrored here."""
    n = len(widths)
    hs = ParagraphStyle('th', parent=c.S_CELL, fontName=c.bold, fontSize=font_size, textColor=colors.white,
                        alignment=TA_CENTER, leading=font_size * (1.35 if c.ur else 1.2))
    data = [[Paragraph(c.s(v), hs) if (i < head_rows and isinstance(v, str) and v) else v for v in r]
            for i, r in enumerate(data)]
    data = [c.row([c.s(v) for v in r]) for r in data]
    widths = c.row(widths)
    mir = (lambda j: n - 1 - j) if c.ur else (lambda j: j)
    t = Table(data, colWidths=widths, repeatRows=head_rows)
    num_cols = [mir(j) for j in range(num_from, n)]
    txt_cols = [mir(j) for j in range(0, num_from)]
    st = [('FONT', (0, 0), (-1, -1), c.font, font_size),
          ('FONT', (0, 0), (-1, head_rows - 1), c.bold, font_size),
          ('BACKGROUND', (0, 0), (-1, head_rows - 1), BLUE), ('TEXTCOLOR', (0, 0), (-1, head_rows - 1), colors.white),
          ('GRID', (0, 0), (-1, -1), 0.4, GRID), ('VALIGN', (0, 0), (-1, -1), valign),
          ('ALIGN', (0, 0), (-1, head_rows - 1), 'CENTER'),
          ('TOPPADDING', (0, 0), (-1, -1), 2.2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.2 if not c.ur else 3.2)]
    for j in num_cols:
        st.append(('ALIGN', (j, head_rows), (j, -1), 'CENTER'))
    for j in txt_cols:
        st.append(('ALIGN', (j, head_rows), (j, -1), 'RIGHT' if c.ur else 'LEFT'))
    if zebra:
        for i in range(head_rows, len(data) - (1 if total_row else 0)):
            if (i - head_rows) % 2:
                st.append(('BACKGROUND', (0, i), (-1, i), LIGHT))
    if total_row:
        st += [('FONT', (0, -1), (-1, -1), c.bold, font_size), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#dfe4f2'))]
    for j in red_cols:
        jj = mir(j)
        for i in range(head_rows, len(data)):
            v = data[i][jj]
            if isinstance(v, int) and v > 0:
                st.append(('TEXTCOLOR', (jj, i), (jj, i), RED))
    t.setStyle(TableStyle(st))
    t._mirror = mir
    return t


def _signatures(c, labels, width):
    labels = c.row(labels)
    cells = [[Paragraph('<br/><br/>_______________________<br/>' + c.s(c.t(l)), c.S_NOTE) for l in labels]]
    t = Table(cells, colWidths=[width / len(labels)] * len(labels))
    t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'BOTTOM'), ('TOPPADDING', (0, 0), (-1, -1), 14)]))
    return KeepTogether([Spacer(1, 6 * mm), t])


def _build(db, path, story, pagesize, confidential, report_name, details, c):
    db._require('reports')
    if confidential:
        db._require('export_data')
    who = db.user['full_name'] or db.user['username'] if db.user else 'system'
    footer = f'Charsadda Police Staff Manager – generated by {who} on {dt.datetime.now():%d-%m-%Y %H:%M}'
    doc = SimpleDocTemplate(path, pagesize=pagesize, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm,
                            bottomMargin=17 * mm, title=report_name, author=OFFICE.title() + ' ' + DISTRICT.title())
    doc.build(story, canvasmaker=_canvas_class(footer, confidential, c))
    db._audit('print report', 'report', None, report_name + (' (Urdu)' if c.ur else ''),
              details + ('; includes CNIC/phone' if confidential else '') + f' → {os.path.basename(path)}')
    db.con.commit()
    return path


def _des_names(db, c):
    return {d['id']: c.name(d) for d in db.designations()}


def _strength_rows(db, c, st):
    dn = _des_names(db, c)
    rows = [[c.t('S#'), c.t('Designation'), c.t('Sanctioned'), c.t('Posted'), c.t('On duty'), c.t('Vacant'), c.t('Excess')]]
    tot = [0] * 5
    for i, r in enumerate(st, 1):
        vals = [r['sanctioned'], r['posted'], r['on_duty'], r['vacant'], r['excess']]
        rows.append([i, dn.get(r['designation_id'], r['designation'])] + vals)
        tot = [a + b for a, b in zip(tot, vals)]
    rows.append(['', c.t('TOTAL')] + tot)
    return rows


def _staff_table(db, c, staff, personal, width, show_unit=True):
    head = [c.t('S#'), c.t('Name'), c.t('Father name'), c.t('Designation'), c.t('Belt No.')] \
        + (['CNIC', 'Phone'] if personal else []) + ([c.t('Posted at')] if show_unit else []) + [c.t('Since'), c.t('Status')]
    rel = [5, 22, 20, 19, 9] + ([17, 14] if personal else []) + ([18] if show_unit else []) + ([12, 13])
    k = width / sum(rel)
    dn = _des_names(db, c)
    un = {u['id']: c.name(u) for u in db.units()}
    data = [head]
    for i, r in enumerate(staff, 1):
        data.append([i, c.p(c.name(r)), c.p(r['father_name'] or ''), c.p(dn.get(r['designation_id'], r['designation'])),
                     r['belt_no'] or '']
                    + ([r['cnic'] or '', r['phone'] or ''] if personal else [])
                    + ([c.p(un.get(r['unit_id'], r['unit'] or ''))] if show_unit else [])
                    + [r['posting_date'] or '', r['status'] or ''])
    if len(data) == 1:
        data.append(['', c.t('No staff entered.')] + [''] * (len(head) - 2))
    return _table(c, data, [x * k for x in rel], num_from=len(head) - 2, zebra=True)


# ---------------------------------------------------------------------------------------------------- staff reports
def station_return(db, unit_id, path, include_posts=True, personal=False, lang='en'):
    """Sanctioned strength return for one police station / post / office."""
    c = Ctx(lang)
    u = db.unit(unit_id)
    kids = db.children(unit_id) if include_posts else []
    ids = [unit_id] + kids
    W = A4[0] - 30 * mm
    sub = ' • '.join(x for x in [u['kind'], f'Sub-division: {u["subdivision"]}' if u['subdivision'] else '',
                                 (f'Includes {len(kids)} PP/CP' if kids else '')] if x) if not c.ur else ''
    title_sfx = c.name(u) if c.ur else u['name'].upper()
    story = _head(c, 'SANCTIONED STRENGTH RETURN', sub, title_sfx)
    story += [c.P(('A. ' if not c.ur else '') + c.t('Strength by rank'), c.S_H2),
              _table(c, _strength_rows(db, c, db.strength(ids)), [W * x for x in (.06, .38, .12, .11, .11, .11, .11)],
                     total_row=True, red_cols=(5,))]
    if kids:
        rows = [[c.t('Unit'), c.t('Type'), c.t('Sanctioned'), c.t('Posted'), c.t('Vacant')]]
        for x in ids:
            st = db.strength([x]); uu = db.unit(x)
            rows.append([c.name(uu), uu['kind'], sum(r['sanctioned'] for r in st), sum(r['posted'] for r in st),
                         sum(r['vacant'] for r in st)])
        story += [c.P(('B. ' if not c.ur else '') + c.t('Breakdown by police station and posts'), c.S_H2),
                  _table(c, rows, [W * x for x in (.36, .22, .14, .14, .14)], red_cols=(4,))]
    staff = db.staff_list(ids)
    story += [c.P((f'{"C" if kids else "B"}. ' if not c.ur else '') + f'{c.t("Staff posted")} ({len(staff)})', c.S_H2),
              _staff_table(db, c, staff, personal, W, show_unit=bool(kids))]
    if not c.ur:
        story.append(Paragraph('Posted = all staff except "Transferred out" and "Retired". Vacant = sanctioned − posted.', c.S_NOTE))
    story.append(_signatures(c, ['Prepared by (Moharrir)', 'Station House Officer', 'Verified by SDPO'], W))
    return _build(db, path, story, A4, personal, f'Strength return {u["name"]}',
                  f'{u["name"]}' + (' with PP/CP' if kids else ''), c)


def district_statement(db, path, lang='en'):
    """District vacancy statement: every police station × rank (posted / sanctioned), plus district totals."""
    c = Ctx(lang)
    ps = landscape(A4); W = ps[0] - 30 * mm
    des = db.designations()
    story = _head(c, 'DISTRICT VACANCY STATEMENT – SANCTIONED vs POSTED STRENGTH',
                  '' if c.ur else 'Cells show posted / sanctioned for each police station, its PP/CP included')
    head = [c.t('S#'), c.t('Police station'), c.t('Sub-division')] + [d['short'] for d in des] + \
           [c.t('Sanctioned'), c.t('Posted'), c.t('Vacant')]
    un = {u['name']: c.name(u) for u in db.units()}
    data = [head]; ts = [0] * len(des); tp = [0] * len(des)
    for i, m in enumerate(db.vacancy_matrix(), 1):
        cells = []
        for j, r in enumerate(m['strength']):
            cells.append(f'{r["posted"]}/{r["sanctioned"]}' if r['sanctioned'] or r['posted'] else '–')
            ts[j] += r['sanctioned']; tp[j] += r['posted']
        data.append([i, un.get(m['unit'], m['unit']), m['subdivision'] or '–'] + cells + [m['sanctioned'], m['posted'], m['vacant']])
    data.append(['', c.t('DISTRICT TOTAL'), ''] + [f'{p}/{s}' for p, s in zip(tp, ts)]
                + [sum(ts), sum(tp), sum(max(0, s - p) for s, p in zip(ts, tp))])
    fixed = [.035, .14, .1]; rest = (1 - sum(fixed) - 3 * .06) / len(des)
    widths = [W * x for x in fixed + [rest] * len(des) + [.06] * 3]
    t = _table(c, data, widths, total_row=True, red_cols=(len(head) - 1,), num_from=3)
    extra = []
    for i in range(1, len(data)):
        for j in range(3, 3 + len(des)):
            v = data[i][j]
            if '/' in str(v):
                p, s = map(int, v.split('/'))
                if p < s:
                    jj = t._mirror(j)
                    extra.append(('TEXTCOLOR', (jj, i), (jj, i), RED))
    t.setStyle(TableStyle(extra))
    story += [t, Spacer(1, 2 * mm),
              c.P(('Short forms: ' if not c.ur else 'مخففات: ') +
                        ', '.join(f'{d["short"]} = {c.name(d)}' for d in des), c.S_NOTE),
              c.P(c.t('District summary by rank'), c.S_H2),
              _table(c, _strength_rows(db, c, db.strength()), [W * x for x in (.05, .35, .12, .12, .12, .12, .12)],
                     total_row=True, red_cols=(5,))]
    story.append(_signatures(c, ['Prepared by (Establishment Branch)', 'Checked by', 'District Police Officer, Charsadda'], W))
    return _build(db, path, story, ps, False, 'District vacancy statement', 'all police stations', c)


def staff_list(db, path, unit_ids=None, scope_label='District Charsadda', personal=False, include_out=False, lang='en'):
    """Nominal roll of staff for the district, a sub-division or a station."""
    c = Ctx(lang)
    ps = landscape(A4) if personal else A4
    W = ps[0] - 30 * mm
    staff = db.staff_list(unit_ids, include_out=include_out)
    staff = sorted(staff, key=lambda r: ((r['unit'] or 'zzz'), r['dorder'], r['name']))
    story = _head(c, 'NOMINAL ROLL OF STAFF', f'{len(staff)} ' + (c.t('staff') if c.ur else 'staff')
                  + (' (incl. transferred out / retired)' if include_out and not c.ur else ''),
                  scope_label if c.ur else scope_label.upper())
    story += [_staff_table(db, c, staff, personal, W, show_unit=True)]
    story.append(_signatures(c, ['Prepared by', 'Verified by'], W))
    return _build(db, path, story, ps, personal, f'Nominal roll {scope_label}', scope_label, c)


# ---------------------------------------------------------------------------------------------------- resources
def resources_statement(db, path, unit_ids=None, scope_label='District Charsadda', lang='en'):
    """Vehicles, weapons and equipment: sanctioned vs held (serviceable / unserviceable) by item; for the district
    also a police-station breakdown per category."""
    from ext_db import ITEM_CATEGORIES
    c = Ctx(lang)
    ps = landscape(A4); W = ps[0] - 30 * mm
    story = _head(c, 'RESOURCES STATEMENT – VEHICLES, WEAPONS AND EQUIPMENT', '', scope_label if c.ur else scope_label.upper())
    cat_ur = {'Vehicles': 'گاڑیاں', 'Weapons': 'اسلحہ', 'Protective gear': 'حفاظتی سامان', 'Communication': 'مواصلات',
              'Other equipment': 'دیگر سامان'}
    head = [c.t('S#'), c.t('Item'), c.t('Sanctioned'), c.t('Held'), c.t('Serviceable'), c.t('Unserviceable'),
            c.t('Shortage'), c.t('Surplus')]
    for cat in ITEM_CATEGORIES:
        rows = db.resources(unit_ids, cat)
        if not rows:
            continue
        data = [head]
        tot = [0] * 6
        for i, r in enumerate(rows, 1):
            vals = [r['sanctioned'], r['held'], r['serviceable'], r['unserviceable'], r['shortage'], r['surplus']]
            data.append([i, (r['name_ur'] if c.ur and r['name_ur'] else r['item'])] + vals)
            tot = [a + b for a, b in zip(tot, vals)]
        data.append(['', c.t('TOTAL')] + tot)
        story += [c.P(cat_ur[cat] if c.ur else cat, c.S_H2),
                  _table(c, data, [W * x for x in (.05, .35, .1, .1, .1, .1, .1, .1)], total_row=True, red_cols=(5, 6))]
    if unit_ids is None:
        # police station × item (held / sanctioned) for vehicles and weapons
        stations = [u for u in db.units() if u['parent_id'] is None]
        for cat in ('Vehicles', 'Weapons'):
            items = db.item_types(cat)
            if not items:
                continue
            data = [[c.t('S#'), c.t('Police station')] + [i['short'] for i in items]]
            any_val = False
            for k, u in enumerate(stations, 1):
                ids = [u['id']] + db.children(u['id'])
                res = {r['item_id']: r for r in db.resources(ids, cat)}
                cells = []
                for it in items:
                    r = res[it['id']]
                    any_val |= bool(r['held'] or r['sanctioned'])
                    cells.append(f'{r["held"]}/{r["sanctioned"]}' if r['held'] or r['sanctioned'] else '–')
                data.append([k, c.name(u)] + cells)
            if not any_val:
                continue
            rest = (1 - .05 - .2) / len(items)
            t = _table(c, data, [W * x for x in [.05, .2] + [rest] * len(items)], num_from=2)
            story += [c.P((cat_ur[cat] if c.ur else cat) + (' – ' + c.t('Police station') if c.ur else ' by police station (held / sanctioned)'), c.S_H2), t]
    story.append(_signatures(c, ['Prepared by', 'Verified by'], W))
    return _build(db, path, story, ps, False, f'Resources statement {scope_label}', scope_label, c)


# ---------------------------------------------------------------------------------------------------- duty roster
def _team_text(c, team):
    return ', '.join(f'{(t["dname_ur"] if c.ur and t.get("dname_ur") else t["dshort"])} '
                     f'{(t["name_ur"] if c.ur and t.get("name_ur") else t["name"])}'
                     + ((f' – {t["belt_no"]}' if c.ur else f' ({t["belt_no"]})') if t['belt_no'] else '') for t in team)


def duty_roster(db, path, date, unit_ids, scope_label, lang='en'):
    c = Ctx(lang)
    ps = landscape(A4); W = ps[0] - 30 * mm
    d = dt.date.fromisoformat(date)
    story = _head(c, 'DAILY DUTY ROSTER', f'{d:%A %d-%m-%Y}' if not c.ur else d.strftime('%d-%m-%Y'), scope_label)
    rows = db.duties(date, unit_ids)
    multi = len(set(r['unit_id'] for r in rows)) > 1 or len(unit_ids) > 1
    head = [c.t('S#'), c.t('Duty'), c.t('Point / location'), c.t('Time')] + ([c.t('Unit')] if multi else []) + \
           [c.t('Officers'), c.t('Vehicle'), c.t('Remarks')]
    rel = [4, 13, 18, 9] + ([12] if multi else []) + [36, 9, 11]
    k = W / sum(rel)
    data = [head]
    un = {u['id']: c.name(u) for u in db.units()}
    for i, r in enumerate(rows, 1):
        tm = f'{r["time_from"]}–{r["time_to"]}' if r['time_from'] or r['time_to'] else ''
        data.append([i, c.p(r['duty_ur'] if c.ur and r['duty_ur'] else r['duty']), c.p(r['point']), tm]
                    + ([c.p(un.get(r['unit_id'], ''))] if multi else [])
                    + [c.p(_team_text(c, r['team'])), c.p(r['vehicle']), c.p(r['remarks'])])
    if not rows:
        data.append(['', c.t('No duties entered for this date.')] + [''] * (len(head) - 2))
    story.append(_table(c, data, [x * k for x in rel], num_from=len(head), valign='TOP'))
    n_off = len({t['id'] for r in rows for t in r['team']})
    if not c.ur:
        story.append(Paragraph(f'{len(rows)} duties, {n_off} officers deployed.', c.S_NOTE))
    story.append(_signatures(c, ['Prepared by (Moharrir)', 'Station House Officer'], W))
    return _build(db, path, story, ps, False, f'Duty roster {scope_label} {date}', f'{scope_label} {date}', c)


def nakabandi_sheet(db, path, date, unit_ids, scope_label, lang='en'):
    """Duty sheet for nakabandi / patrol teams, with blank columns filled by hand during the duty."""
    c = Ctx(lang)
    ps = landscape(A4); W = ps[0] - 30 * mm
    d = dt.date.fromisoformat(date)
    story = _head(c, 'NAKABANDI / PATROL DUTY SHEET', d.strftime('%d-%m-%Y'), scope_label)
    rows = [r for r in db.duties(date, unit_ids) if r['on_sheet']]
    head = [c.t('S#'), c.t('Duty'), c.t('Point / location'), c.t('Time'), c.t('Officers'), c.t('Vehicle'),
            c.t('Vehicles checked'), c.t('Persons checked'), c.t('Recoveries / arrests'), c.t('Signature of in-charge')]
    rel = [4, 10, 15, 8, 26, 8, 9, 9, 12, 11]
    k = W / sum(rel)
    data = [head]
    for i, r in enumerate(rows, 1):
        tm = f'{r["time_from"]}–{r["time_to"]}' if r['time_from'] or r['time_to'] else ''
        data.append([i, c.p(r['duty_ur'] if c.ur and r['duty_ur'] else r['duty']), c.p(r['point']), tm,
                     c.p(_team_text(c, r['team'])), c.p(r['vehicle']), '', '', '', ''])
    if not rows:
        data.append(['', c.t('No duties entered for this date.')] + [''] * (len(head) - 2))
    t = _table(c, data, [x * k for x in rel], num_from=len(head), valign='TOP', zebra=False)
    t.setStyle(TableStyle([('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white])] +
                          [('BOTTOMPADDING', (0, i), (-1, i), 30) for i in range(1, len(data))]))
    story.append(t)
    story.append(_signatures(c, ['Station House Officer', 'Verified by SDPO'], W))
    return _build(db, path, story, ps, False, f'Nakabandi sheet {scope_label} {date}', f'{scope_label} {date}', c)


# ---------------------------------------------------------------------------------------------------- distance chart
def distance_matrix(net, places, metric='km'):
    """places: [(name, (lon, lat))]. Returns {(i, j): route dict} for i < j (routes are treated as symmetric)."""
    out = {}
    for i, (_, a) in enumerate(places):
        for j in range(i + 1, len(places)):
            out[(i, j)] = net.route(a, places[j][1], metric)
    return out


def distance_chart(db, net, path, unit_ids, metric='km', lang='en'):
    from routing import fmt_minutes
    c = Ctx(lang)
    ps = landscape(A4); W = ps[0] - 30 * mm
    us = [db.unit(u) for u in unit_ids]
    us = [u for u in us if u and u['lat'] is not None]
    places = [(c.name(u), (u['lon'], u['lat'])) for u in us]
    m = distance_matrix(net, places, metric)
    story = _head(c, 'DISTANCE AND TRAVEL TIME BETWEEN POLICE STATIONS',
                  '' if c.ur else ('Each cell: km by road / approximate driving time. Route: '
                                   + ('fastest' if metric == 'min' else 'shortest') + '.'))
    n = len(places)
    short = [p[0].replace('PS ', '') for p in places]
    data = [[''] + short]
    for i in range(n):
        row = [short[i]]
        for j in range(n):
            if i == j:
                row.append('–')
            else:
                r = m[(min(i, j), max(i, j))]
                row.append(f'{r["total_km"]:.1f} km\n{fmt_minutes(r["minutes"])}')
        data.append(row)
    first = .12
    widths = [W * first] + [W * (1 - first) / n] * n
    t = _table(c, data, widths, num_from=1, font_size=6.6 if n > 10 else 7.4, zebra=True)
    t.setStyle(TableStyle([('BACKGROUND', (0, 1), (0, -1) if not c.ur else (-1, -1), LIGHT)]))
    story.append(t)
    sp = net.kmh
    story += [Spacer(1, 3 * mm), Paragraph(
        'Distances follow the road network (OpenStreetMap via Overture Maps, release ' + net.release + '). '
        'Times use assumed average speeds: ' + ', '.join(f'{k} {v:g} km/h' for k, v in sp.items() if k in
                                                         ('motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'track'))
        + '. One-way streets and traffic are not modelled. Roads © OpenStreetMap contributors (ODbL).', c.S_NOTE if not c.ur else
        ParagraphStyle('n2', parent=c.S_NOTE, fontName='Helvetica', alignment=TA_LEFT))]
    return _build(db, path, story, ps, False, 'Distance and travel-time chart', f'{n} places, {metric}', c)


def distance_excel(db, net, path, unit_ids, metric='km'):
    """All selected places in an Excel file: km sheet and minutes sheet."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    db._require('reports')
    us = [db.unit(u) for u in unit_ids]
    us = [u for u in us if u and u['lat'] is not None]
    places = [(u['name'], (u['lon'], u['lat'])) for u in us]
    m = distance_matrix(net, places, metric)
    wb = Workbook()
    for k, (title, key, fmt) in enumerate((('Road km', 'total_km', '0.0'), ('Minutes', 'minutes', '0'))):
        ws = wb.active if k == 0 else wb.create_sheet()
        ws.title = title
        ws.cell(1, 1, title).font = Font(bold=True)
        for j, (nm, _) in enumerate(places, 2):
            ws.cell(1, j, nm).font = Font(bold=True, color='FFFFFF'); ws.cell(1, j).fill = PatternFill('solid', fgColor='1F3A93')
            ws.cell(j, 1, nm).font = Font(bold=True)
        for i in range(len(places)):
            for j in range(len(places)):
                if i != j:
                    v = m[(min(i, j), max(i, j))][key]
                    cell = ws.cell(i + 2, j + 2, round(v, 1)); cell.number_format = fmt
        ws.column_dimensions['A'].width = 26
    ws = wb.create_sheet('About')
    for r in (['Road network', net.source], ['Route choice', 'fastest' if metric == 'min' else 'shortest'],
              ['Speeds (km/h)', ', '.join(f'{k} {v:g}' for k, v in net.kmh.items())],
              ['Note', 'One-way streets and traffic are not modelled; times are estimates.']):
        ws.append(r)
    wb.save(path)
    db._audit('export', 'distances', None, os.path.basename(path), f'{len(places)} places distance / time matrix')
    db.con.commit()
    return path

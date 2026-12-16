"""Sanctioned strength from an Excel sheet (or CSV): template, validation with preview, all-or-nothing import.

Template layout (sheet "Sanctioned strength"): one row per unit, one column per designation.
  Unit | Type | Parent PS | SHO (Station House Officer) [SHO] | Inspector [Insp] | ...
A blank cell means "leave unchanged"; 0 clears a sanctioned post. Column headings may be the full designation
name, the short form, or the template form "Full name [Short]".
"""
import csv
import os
import re

INFO_COLS = {'unit', 'type', 'parent ps', 'sub-division', 'subdivision', 'total', 'remarks', 'no.', 's #', 's#'}


def _col_letter(i):
    s = ''
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def write_template(db, path):
    """Excel template pre-filled with every unit and the current sanctioned numbers."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook(); ws = wb.active; ws.title = 'Sanctioned strength'
    des = db.designations()
    head = ['Unit', 'Type', 'Parent PS'] + [f'{d["name"]} [{d["short"]}]' for d in des]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='1F3A93')
        c.alignment = Alignment(wrap_text=True, vertical='center', horizontal='center')
    ws.row_dimensions[1].height = 48
    units = sorted(db.units(), key=lambda u: (u['kind'] == 'Office', db._uname(u['parent_id']) if u['parent_id'] else u['name'],
                                              u['parent_id'] is not None, u['name']))
    cur = {(r['unit_id'], r['designation_id']): r['count'] for r in db.con.execute('SELECT * FROM sanctioned')}
    for u in units:
        ws.append([u['name'], u['kind'], db._uname(u['parent_id']) if u['parent_id'] else '']
                  + [cur.get((u['id'], d['id']), 0) for d in des])
        if u['kind'] == 'Police station':
            for c in ws[ws.max_row][:3]:
                c.font = Font(bold=True)
    last = _col_letter(len(head) - 1)
    dv = DataValidation(type='whole', operator='between', formula1='0', formula2='999', allow_blank=True,
                        showErrorMessage=True, errorTitle='Whole number', error='Enter a whole number from 0 to 999.')
    ws.add_data_validation(dv); dv.add(f'D2:{last}{ws.max_row}')
    ws.column_dimensions['A'].width = 26; ws.column_dimensions['B'].width = 14; ws.column_dimensions['C'].width = 20
    for i in range(3, len(head)):
        ws.column_dimensions[_col_letter(i)].width = 13
    ws.freeze_panes = 'D2'
    info = wb.create_sheet('How to fill')
    for line in ['How to fill this sheet',
                 '',
                 '1. Type the sanctioned number for each unit and rank (whole numbers 0–999).',
                 '2. A blank cell leaves the current number unchanged; 0 means no sanctioned post.',
                 '3. Do not change the unit names in column A or the headings in row 1.',
                 '4. Save the file, then in the app: Settings → Import sanctioned strength from Excel.',
                 '5. The app shows every change for checking before anything is saved; nothing is saved if any cell has an error.',
                 '',
                 'Units can be added in the app first (Settings → Add police station / post / office) and the template downloaded again.']:
        info.append([line])
    info['A1'].font = Font(bold=True, size=14); info.column_dimensions['A'].width = 110
    wb.save(path)
    db._audit('export', 'sanctioned template', None, os.path.basename(path), f'{len(units)} units × {len(des)} ranks')
    db.con.commit()
    return len(units)


def _read_rows(path):
    """Return (header list, list of (row_number, values list)) from .xlsx or .csv."""
    if path.lower().endswith('.csv'):
        with open(path, newline='', encoding='utf-8-sig') as fh:
            rows = list(csv.reader(fh))
        return (rows[0] if rows else []), [(i + 2, r) for i, r in enumerate(rows[1:])]
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=True)
    ws = wb['Sanctioned strength'] if 'Sanctioned strength' in wb.sheetnames else wb.worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return ([('' if v is None else str(v)) for v in rows[0]] if rows else []), [(i + 2, r) for i, r in enumerate(rows[1:])]


def read_sanction_file(db, path):
    """Validate a filled template. Returns dict(changes, unchanged, errors, warnings).
    changes: list of dict(unit_id, unit, designation_id, designation, old, new, cell)."""
    header, rows = _read_rows(path)
    errors, warnings, changes = [], [], []
    des = db.designations()
    by_key = {}
    for d in des:
        for k in (d['name'], d['short'], f'{d["name"]} [{d["short"]}]'):
            by_key[k.strip().lower()] = d
    cols = {}            # column index -> designation row
    unit_col = None
    for i, h in enumerate(header):
        key = re.sub(r'\s+', ' ', str(h or '')).strip().lower()
        if not key:
            continue
        if key == 'unit':
            unit_col = i
        elif key in by_key:
            if by_key[key]['id'] in [d['id'] for d in cols.values()]:
                errors.append(f'Column {_col_letter(i)} "{h}": this rank appears twice.')
            cols[i] = by_key[key]
        elif key not in INFO_COLS:
            warnings.append(f'Column {_col_letter(i)} "{h}" is not a known designation – ignored.')
    if unit_col is None:
        errors.append('No "Unit" column found in row 1. Use the template from the app.')
        return dict(changes=[], unchanged=0, errors=errors, warnings=warnings)
    if not cols:
        errors.append('No designation columns recognised in row 1. Use the template from the app.')
    units = {u['name'].strip().lower(): u for u in db.units()}
    cur = {(r['unit_id'], r['designation_id']): r['count'] for r in db.con.execute('SELECT * FROM sanctioned')}
    seen = {}
    unchanged = 0
    for rn, vals in rows:
        vals = list(vals) + [None] * (len(header) - len(vals))
        name = str(vals[unit_col] or '').strip()
        if not name and all(v in (None, '') for v in vals):
            continue
        u = units.get(name.lower())
        if not u:
            errors.append(f'Row {rn}: unit "{name}" is not in the register (check spelling or add it in the app first).')
            continue
        if u['id'] in seen:
            errors.append(f'Row {rn}: "{name}" also appears in row {seen[u["id"]]}.')
            continue
        seen[u['id']] = rn
        for ci, d in cols.items():
            v = vals[ci]
            if v is None or (isinstance(v, str) and not v.strip()):
                continue
            cell = f'{_col_letter(ci)}{rn}'
            try:
                if isinstance(v, float) and not v.is_integer():
                    raise ValueError
                n = int(float(str(v).strip()))
                if n < 0 or n > 999:
                    raise ValueError
            except ValueError:
                errors.append(f'Cell {cell} ({name}, {d["short"]}): "{v}" is not a whole number 0–999.')
                continue
            old = cur.get((u['id'], d['id']), 0)
            if n != old:
                changes.append(dict(unit_id=u['id'], unit=u['name'], designation_id=d['id'], designation=d['short'],
                                    old=old, new=n, cell=cell))
            else:
                unchanged += 1
    return dict(changes=changes, unchanged=unchanged, errors=errors, warnings=warnings)


def apply_changes(db, result, source_name):
    """Save all changes in one transaction (after a safety backup). Refuses if the check found errors."""
    db._require('edit_sanctioned')
    if result['errors']:
        raise ValueError('The file has errors – nothing was imported.')
    if not result['changes']:
        return 0, None
    backup, _ = db.auto_backup('before-sanction-import')
    try:
        for c in result['changes']:
            db.set_sanctioned(c['unit_id'], c['designation_id'], c['new'], commit=False, source=f'import {source_name}')
        db._audit('import', 'sanctioned', None, source_name, f'{len(result["changes"])} sanctioned numbers changed')
        db.con.commit()
    except Exception:
        db.con.rollback()
        raise
    return len(result['changes']), backup

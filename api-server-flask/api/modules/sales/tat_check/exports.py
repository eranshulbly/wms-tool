# -*- encoding: utf-8 -*-
"""Excel export of Analytics → Inventory Report → By Category.

The page sends the rows it is showing — already filtered and sorted — so the file is
exactly the view on screen. Nothing is read from or written to the database here.

  One sheet per category, in the order the categories come in the rows sent (the page
  sends them biggest category first): SKU Code | SKU Description | Qty, the category as
  the sheet's title, Excel filters on every column, header frozen, total at the foot.
"""

import io
import re
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

MAX_ROWS = 20000

HEAD_FILL = PatternFill('solid', fgColor='1F3A5F')
HEAD_FONT = Font(bold=True, color='FFFFFF')
TOTAL_FILL = PatternFill('solid', fgColor='EEF2F7')
STRIPE_FILL = PatternFill('solid', fgColor='F8FAFC')
# Indian grouping (5,13,905 / 1,23,45,678): Excel has no such built-in format, so the
# lakh and crore commas are placed by value. Whole numbers only — no trailing '.'.
QTY_FORMAT = r'[>=10000000]##\,##\,##\,##0;[>=100000]##\,##\,##0;##,##0'
THIN = Side(style='thin', color='D9DEE5')


class ExportError(ValueError):
    pass


def clean_rows(rows):
    """[{category, sku_code, description, qty}] from the request body, or ExportError."""
    if not isinstance(rows, list):
        raise ExportError('Nothing to export.')
    if len(rows) > MAX_ROWS:
        raise ExportError(f'Too many rows to export ({len(rows):,}); narrow the filters.')
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        try:
            qty = float(r.get('qty') or 0)
        except (TypeError, ValueError):
            qty = 0.0
        out.append({'category': str(r.get('category') or '')[:128],
                    'sku_code': str(r.get('sku_code') or '')[:128],
                    'description': str(r.get('description') or '')[:500],
                    'qty': int(qty) if qty.is_integer() else qty})
    if not out:
        raise ExportError('Nothing to export.')
    return out


def _text(cell, value):
    """Write `value` as text. A string starting with '=' would otherwise be stored as a
    formula; SKU names come from supplier files, so never let one become one."""
    cell.value = value
    if isinstance(value, str) and value.startswith('='):
        cell.data_type = 's'
    return cell


def _title(ws, title, width):
    ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=14)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=width)
    return 3  # header row: the title, then one blank row


def _header(ws, row, labels):
    for col, label in enumerate(labels, start=1):
        c = ws.cell(row=row, column=col, value=label)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(horizontal='right' if label == 'Qty' else 'left', vertical='center')
    ws.row_dimensions[row].height = 20


# Excel sheet names: at most 31 characters, none of []:*?/\, unique without case.
SHEET_NAME_MAX = 31
_BAD_SHEET_CHARS = re.compile(r'[\[\]:*?/\\]')


def sheet_name(category, taken):
    """A valid sheet name for `category`, not already in `taken` (lower-cased names);
    adds it to `taken`."""
    base = _BAD_SHEET_CHARS.sub('-', category).strip().strip("'") or 'Uncategorised'
    base = base[:SHEET_NAME_MAX]
    name, n = base, 2
    while name.lower() in taken:
        suffix = f' ({n})'
        name = base[:SHEET_NAME_MAX - len(suffix)] + suffix
        n += 1
    taken.add(name.lower())
    return name


def _category_sheet(ws, category, rows):
    labels = ['SKU Code', 'SKU Description', 'Qty']
    head = _title(ws, category, len(labels))
    _header(ws, head, labels)
    for i, r in enumerate(rows, start=1):
        n = head + i
        _text(ws.cell(row=n, column=1), r['sku_code'])
        _text(ws.cell(row=n, column=2), r['description'])
        ws.cell(row=n, column=3, value=r['qty']).number_format = QTY_FORMAT
        if i % 2 == 0:
            for col in range(1, 4):
                ws.cell(row=n, column=col).fill = STRIPE_FILL
    last = head + len(rows)
    total = last + 1
    ws.cell(row=total, column=1, value=f'Total · {len(rows):,} SKUs')
    ws.cell(row=total, column=3, value=f'=SUBTOTAL(9,C{head + 1}:C{last})').number_format = QTY_FORMAT
    for col in range(1, 4):
        c = ws.cell(row=total, column=col)
        c.font, c.fill, c.border = Font(bold=True), TOTAL_FILL, Border(top=THIN)
    ws.auto_filter.ref = f'A{head}:C{last}'
    ws.freeze_panes = ws.cell(row=head + 1, column=1)
    for col, width in zip('ABC', (24, 60, 12)):
        ws.column_dimensions[col].width = width


def build_workbook(rows):
    """The .xlsx bytes for `rows` (clean_rows output): one sheet per category, rows kept
    in the order sent."""
    groups = {}
    for r in rows:
        groups.setdefault(r['category'], []).append(r)

    wb = Workbook()
    wb.remove(wb.active)
    taken = set()
    for category, items in groups.items():
        ws = wb.create_sheet(sheet_name(category, taken))
        _category_sheet(ws, category, items)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── TAT Check → Download: every SKU in stock, in transit or in PO ─────────────

STOCK_COLUMNS = [  # (label, key, width, number)
    ('SKU Code', 'sku_code', 24, False),
    ('SKU Description', 'sku_name', 50, False),
    ('Category', 'category', 24, False),
    ('In Stock', 'stock', 11, True),
    ('In Transit', 'transit', 11, True),
    ('Expected Arrival', 'arrival', 22, False),
    ('In PO', 'po', 11, True),
    ('Status', 'status', 14, False),
]


def _arrival(r):
    """'05-Dec-2026', or a range when the SKU is on invoices dispatched on different days."""
    from datetime import date as _date
    if not r.get('transit') or not r.get('eta'):
        return ''
    first, last = (_date.fromisoformat(str(d)[:10]) for d in (r['eta'], r.get('eta_last') or r['eta']))
    return f'{first:%d-%b-%Y}' if first == last else f'{first:%d-%b-%Y} – {last:%d-%b-%Y}'


def stock_workbook(rows, subtitle=''):
    """The .xlsx bytes for service.stock_list rows: one sheet, a row per SKU, Excel filters
    on every column, header frozen, totals (of the rows filtered in) at the foot."""
    wb = Workbook()
    ws = wb.active
    ws.title = 'TAT Check'
    labels = [c[0] for c in STOCK_COLUMNS]
    ws.cell(row=1, column=1, value='SKUs in stock, in transit or in PO').font = Font(bold=True, size=14)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(labels))
    if subtitle:
        ws.cell(row=2, column=1, value=subtitle).font = Font(italic=True, color='6B7280')
    head = 3
    for col, (label, _key, width, number) in enumerate(STOCK_COLUMNS, start=1):
        c = ws.cell(row=head, column=col, value=label)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(horizontal='right' if number else 'left', vertical='center')
        ws.column_dimensions[c.column_letter].width = width
    ws.row_dimensions[head].height = 20
    for i, r in enumerate(rows, start=1):
        n = head + i
        values = {**r, 'arrival': _arrival(r)}
        for col, (_label, key, _w, number) in enumerate(STOCK_COLUMNS, start=1):
            c = ws.cell(row=n, column=col)
            if number:
                q = float(values.get(key) or 0)
                c.value = int(q) if q.is_integer() else q
                c.number_format = QTY_FORMAT
            else:
                _text(c, values.get(key) or '')
            if i % 2 == 0:
                c.fill = STRIPE_FILL
    last = head + max(len(rows), 1)
    total = last + 1
    ws.cell(row=total, column=1, value=f'Total · {len(rows):,} SKUs')
    for col, (_label, _key, _w, number) in enumerate(STOCK_COLUMNS, start=1):
        c = ws.cell(row=total, column=col)
        if number:
            letter = c.column_letter
            c.value = f'=SUBTOTAL(9,{letter}{head + 1}:{letter}{last})'
            c.number_format = QTY_FORMAT
        c.font, c.fill, c.border = Font(bold=True), TOTAL_FILL, Border(top=THIN)
    ws.auto_filter.ref = f'A{head}:{ws.cell(row=last, column=len(labels)).coordinate}'
    ws.freeze_panes = ws.cell(row=head + 1, column=3)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

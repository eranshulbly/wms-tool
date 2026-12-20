# -*- encoding: utf-8 -*-
"""Dealer Slab Tracker export (Analytics → Dealer Slab Tracker → Download Excel): one sheet
per salesperson and one for Unmapped, laid out as the tracker's spec asks.

  Rows 1-5   User | name; Nov / Dec / Jan Net Ordered (₹, pre-GST); Dealers
  Row 7      the column headers (Unmapped adds District and Employee Name after Beat)
  Row 8 on   a dealer each, highest November Net Ordered first

Every value is a number, not a formula. Dealer names are as cleaned (upper case)."""

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from api.modules.sales.dealer_sales import slab as SL

HEAD_FILL = PatternFill('solid', fgColor='1F3A5F')
HEAD_FONT = Font(bold=True, color='FFFFFF')
# Indian grouping (5,13,905 / 1,23,45,678), whole rupees.
INR = r'[>=10000000]##\,##\,##\,##0;[>=100000]##\,##\,##0;##,##0'
_BAD_SHEET_CHARS = '[]:*?/\\'


def _sheet_name(name, taken):
    base = ''.join('-' if c in _BAD_SHEET_CHARS else c for c in name).strip()[:31] or 'Sheet'
    out, n = base, 2
    while out.lower() in taken:
        out = f'{base[:27]} ({n})'
        n += 1
    taken.add(out.lower())
    return out


def _checkpoint_columns(as_of):
    """As at a month's end: the months up to it, the orders so far, and the shortfall to
    every slab at its share."""
    upto = [m for m, _ in SL.MONTHS][:[m for m, _ in SL.MONTHS].index(as_of) + 1]
    mon, pct = SL.MONTH_LABELS[as_of], round(dict(SL.MONTHS)[as_of] * 100)
    cols = [(f'{SL.MONTH_LABELS[m]} Net Ordered', (lambda m: lambda r: r[SL.MONTH_LABELS[m].lower()])(m), 14)
            for m in upto]
    so_far = {SL.NOV: 'nov', SL.DEC: 'to_dec', SL.JAN: 'to_jan'}[as_of]
    if len(upto) > 1:
        cols += [(f'Net Ordered up to {mon}', lambda r: r[so_far], 14)]
    cols += [(f'Shortfall to {lbl} ({pct}%)', (lambda k: lambda r: r['short'][as_of][k])(lbl), 13)
             for lbl in (SL.SLAB_LABELS[s] for s in SL.SLABS)]
    cols += [('Slab', lambda r: r['slab_label'], 13), ('Qualified In', lambda r: r['qualified_in'], 11),
             ('Scheme Status', lambda r: r['status'], 13)]
    return cols


def _columns(unmapped, as_of=None):
    cols = [('Dealer', lambda r: r['dealer'], 38), ('Beat', lambda r: r['beat'], 22)]
    if unmapped:
        cols += [('District', lambda r: r['district'], 18), ('Employee Name', lambda r: r['employee'], 20)]
    if as_of:
        return cols + _checkpoint_columns(as_of)
    cols += [('Nov Net Ordered', lambda r: r['nov'], 14)]
    cols += [(f'Nov Shortfall to {lbl}', (lambda k: lambda r: r['nov_short'][k])(lbl), 13)
             for lbl in (SL.SLAB_LABELS[s] for s in SL.SLABS)]
    cols += [('Slab', lambda r: r['slab_label'], 13), ('Qualified In', lambda r: r['qualified_in'], 11),
             ('Dec Net Ordered', lambda r: r['dec'], 14), ('Nov + Dec Net Ordered', lambda r: r['to_dec'], 14),
             ('Target by Dec (60%)', lambda r: r['dec_target'], 14), ('Shortfall by Dec', lambda r: r['dec_short'], 13),
             ('Jan Net Ordered', lambda r: r['jan'], 14), ('Nov to Jan Net Ordered', lambda r: r['to_jan'], 14),
             ('Target by Jan (100%)', lambda r: r['jan_target'], 14), ('Shortfall by Jan', lambda r: r['jan_short'], 13), ('Scheme Status', lambda r: r['status'], 13)]
    return cols


def _num(v):
    if v is None or v == '':
        return None
    v = round(float(v), 2)
    return int(v) if v.is_integer() else v


def slab_workbook(rep):
    """`rep` is service.slab_report's result. Returns the .xlsx bytes."""
    wb = Workbook()
    wb.remove(wb.active)
    taken = set()
    for sheet in rep['sheets']:
        ws = wb.create_sheet(_sheet_name(sheet['name'], taken))
        totals = sheet['totals']
        top = [('User', sheet['name']),
               ('Nov Net Ordered (₹, pre-GST)', _num(totals[SL.NOV])),
               ('Dec Net Ordered (₹, pre-GST)', _num(totals[SL.DEC])),
               ('Jan Net Ordered (₹, pre-GST)', _num(totals[SL.JAN])),
               ('Dealers', sheet['count'])]
        for i, (label, value) in enumerate(top, start=1):
            ws.cell(row=i, column=1, value=label).font = Font(bold=True)
            c = ws.cell(row=i, column=2, value=value)
            if i in (2, 3, 4):
                c.number_format = INR
        cols = _columns(sheet['unmapped'], rep.get('as_of'))
        head = 7
        for col, (label, _get, width) in enumerate(cols, start=1):
            c = ws.cell(row=head, column=col, value=label)
            c.fill, c.font = HEAD_FILL, HEAD_FONT
            c.alignment = Alignment(wrap_text=True, vertical='center')
            ws.column_dimensions[c.column_letter].width = width
        ws.row_dimensions[head].height = 32
        for n, r in enumerate(sheet['dealers'], start=head + 1):
            for col, (_label, get, _w) in enumerate(cols, start=1):
                v = get(r)
                c = ws.cell(row=n, column=col)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    c.value = _num(v)
                    c.number_format = INR
                else:
                    c.value = v if v not in (None, '') else None
                    if isinstance(c.value, str) and c.value.startswith('='):
                        c.data_type = 's'   # a name from the DMS is never a formula
        last = head + max(len(sheet['dealers']), 1)
        ws.auto_filter.ref = f'A{head}:{ws.cell(row=last, column=len(cols)).coordinate}'
        ws.freeze_panes = ws.cell(row=head + 1, column=2)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Sales Executive Monthly ──────────────────────────────────────────────────

AMT = '#,##,##0.00;-#,##,##0.00'


def executive_monthly_workbook(rep):
    """`rep` is service.executive_monthly(...)['report']. One sheet per executive (and
    Unassigned), as the reference report: title, a Total row (SUBTOTAL, so a filter
    keeps it right), the dealers, then notes. Returns the .xlsx bytes."""
    wb = Workbook()
    wb.remove(wb.active)
    taken = set()
    if rep.get('single', True):
        word = rep['month_label'].split()[0]
        mon, span = word[:3] + ' ', f'in {word}'
    else:
        mon, span = '', f"in {rep['month_label']}"
    ordered, net = f'{mon}Net Ordered (Ordered − Returns)', f'{mon}Net Fulfilled (Fulfilled − Returns)'
    notes = [
        'Notes:',
        f"{ordered}: orders placed {span} (order date), excluding rejected lines and lines of Fulfilled orders "
        "that were not supplied at all; "
        "full order value incl. lines not yet supplied, less the approved sale returns of those orders (matched by "
        "bill no and product, whatever month they were returned in; goods invoiced without an order are not taken "
        "off). GST removed at each product's rate from the SKU master.",
        f"{mon}Net Fulfilled: amount invoiced {span} (Active invoices in the GST Secondary Sales Tax Report, bill "
        "date, taxable value; cancelled invoices left out; a month without that report uses the Order vs "
        "Fulfilment report) minus approved sale returns dated in the same period (pre-GST, whatever month the "
        "original invoice was).",
        'Dealers go to the executive who owns their beat in Executive Beats (the latest beat on their orders, '
        'else their Outlet Master beat), unless moved to another executive by hand.',
        'Source: Bizom Order vs Fulfilment, GST Secondary Sales Tax and Secondary Sale Return reports; '
        f"orders through {rep['orders_through'] or '—'}, invoices through {rep['fulfilled_through'] or '—'}, "
        f"returns through {rep['returns_through'] or '—'}."
        + (f" No GST report for {', '.join(rep['fulfilled_from']['orders'])}: invoiced from the Order vs "
           "Fulfilment report." if rep.get('fulfilled_from', {}).get('orders') else ''),
    ]
    for sheet in rep['sheets']:
        ws = wb.create_sheet(_sheet_name(sheet['name'], taken))
        unassigned = sheet['unassigned']
        cols = [('Dealer', 'dealer', 44)] + ([('Beat', 'beat', 22)] if unassigned else []) + \
               [(ordered, 'ordered', 18), (net, 'net', 22)]
        ws.cell(row=1, column=1, value=f"{sheet['name']} – {rep['month_label']} ({rep['period_label']}), "
                                       'all values pre-GST').font = Font(bold=True, size=12)
        first, last = 6, 5 + max(len(sheet['dealers']), 1)
        for col, (label, key, width) in enumerate(cols, start=1):
            ws.column_dimensions[ws.cell(row=5, column=col).column_letter].width = width
            h = ws.cell(row=5, column=col, value=label)
            h.fill, h.font = HEAD_FILL, HEAD_FONT
            h.alignment = Alignment(wrap_text=True, vertical='center')
            if key in ('ordered', 'net', 'margin'):
                ws.cell(row=2, column=col, value=label).font = Font(bold=True)
                letter = h.column_letter
                t = ws.cell(row=3, column=col, value=f'=SUBTOTAL(109,{letter}{first}:{letter}{last})')
                t.number_format, t.font = AMT, Font(bold=True)
            elif key == 'margin_pct':
                ws.cell(row=2, column=col, value=label).font = Font(bold=True)
                t = ws.cell(row=3, column=col, value=sheet['totals'].get('margin_pct'))
                t.number_format, t.font = '0.00%', Font(bold=True)
        ws.cell(row=3, column=1, value='Total').font = Font(bold=True)
        ws.row_dimensions[5].height = 32
        for n, r in enumerate(sheet['dealers'], start=first):
            for col, (_label, key, _w) in enumerate(cols, start=1):
                c = ws.cell(row=n, column=col)
                if key in ('ordered', 'net', 'margin'):
                    c.value, c.number_format = _num(r[key]) or 0, AMT
                elif key == 'margin_pct':
                    c.value, c.number_format = r.get(key), '0.00%'
                else:
                    c.value = r[key] or None
                    if isinstance(c.value, str) and c.value.startswith('='):
                        c.data_type = 's'   # a name from the DMS is never a formula
        ws.auto_filter.ref = f'A5:{ws.cell(row=last, column=len(cols)).coordinate}'
        ws.freeze_panes = 'B6'
        for i, text in enumerate(notes, start=last + 2):
            ws.cell(row=i, column=1, value=text).font = Font(bold=(i == last + 2), italic=(i > last + 2))
    if not rep['sheets']:
        wb.create_sheet('Report').cell(row=1, column=1, value=f"No data for {rep['month_label']}.")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

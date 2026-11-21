# -*- encoding: utf-8 -*-
"""Scheme Tracker export (Analytics → Scheme Tracker → Export): every dealer against the
scheme, one row each, the same columns as the screen, all statuses."""

import io

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

STATUS_LABEL = {'on_track': 'On track', 'almost': 'Almost there', 'push': 'Push', 'out': 'Missed a month'}
_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def month_label(m):
    return f"{_MON[int(m[5:7]) - 1]}-{m[2:4]}"


def scheme_workbook(rep):
    """`rep` is service.scheme_report's result. Returns the .xlsx bytes."""
    sch = rep['scheme']
    months = [m['month'] for m in sch['months']]
    cur = rep.get('current_month')
    cur_label = month_label(cur) if cur else ''
    wb = Workbook()
    ws = wb.active
    ws.title = 'Scheme Tracker'
    ws.append([sch['name']])
    ws['A1'].font = Font(bold=True, size=13)
    ws.append([f"{sch['start']} to {sch['end']} · monthly share "
               + ', '.join(f"{month_label(m['month'])} {round(m['share'] * 100)}%" for m in sch['months'])
               + f" · billed before GST up to {rep.get('last_billed_date') or '—'}"])
    ws.append([])
    head = (['Dealer', 'Outlet ID', 'District'] + [month_label(m) for m in months]
            + ['Total', 'On track for', 'Reward', 'Next slab', 'Next reward',
               f'Still to bill{" in " + cur_label if cur_label else ""}', 'Share of month',
               'Open orders (before GST)', 'Status'])
    ws.append(head)
    fill = PatternFill('solid', fgColor='E8EEF7')
    for c in ws[4]:
        c.font = Font(bold=True)
        c.fill = fill
    for d in rep['dealers']:
        slab, nxt = d.get('slab'), d.get('next')
        status = STATUS_LABEL.get(d['status'], d['status'])
        if d['status'] == 'out' and d.get('missed'):
            status = f"Missed {month_label(d['missed'])}"
        ws.append([d['outlet_name'], d['outlet_id'], d.get('district') or ''] + list(d['billed'])
                  + [d['total'],
                     slab['amount'] if slab else None, slab['reward'] if slab else None,
                     nxt['amount'] if nxt else None, nxt['reward'] if nxt else None,
                     nxt['need'] if nxt else None, nxt['share'] if nxt else None,
                     d.get('open_orders') or 0, status])
    money_cols = range(4, 4 + len(months) + 1)
    for row in ws.iter_rows(min_row=5):
        for i, c in enumerate(row, 1):
            if i in money_cols or head[i - 1] in ('On track for', 'Next slab', 'Share of month',
                                                   'Open orders (before GST)') or head[i - 1].startswith('Still to bill'):
                c.number_format = '#,##,##0'
    widths = [34, 12, 16] + [12] * len(months) + [13, 13, 30, 13, 30, 16, 14, 16, 16]
    for i, w in enumerate(widths):
        ws.column_dimensions[ws.cell(row=4, column=i + 1).column_letter].width = w
    ws.freeze_panes = 'B5'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

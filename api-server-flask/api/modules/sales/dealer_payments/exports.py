# -*- encoding: utf-8 -*-
"""The Outstanding download: a Tally-style bills-outstanding sheet (pure: data in, bytes out).

Tally's layout — party header, one line per pending bill, the party total — with two more
columns beside Pending Amount, filled on each party's total row: payments received but not
yet in Tally, and PDCs held. Neither is tied to a particular bill, so bill lines leave them
blank. The grand total of Pending Amount equals Tally's.

Amounts are signed (Dr positive, Cr negative) and shown as Tally shows them: 1,234.00 Dr.

The Ageing view (view='ageing') is Tally's Group Outstandings, ageing-wise: one line per party,
its pending bills as Tally lists them (not set against each other), Debit and Credit apart, in
total and by age since the bill date (AGEING). What was received but is not in Tally yet (logged
payments and cleared PDCs, as on the bill-wise file) is taken off the Debit amounts, oldest age
first; more than the Debit is a Credit under '< 30 days'.
"""

import io
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from api.modules.sales.dealer_payments import rules as R
from api.modules.sales.dealer_payments.parser import KIND_BOUNCE, KIND_CREDIT_NOTE, KIND_RECEIPT

DRCR = '#,##0.00 "Dr";#,##0.00 "Cr";0.00'
MONEY = '#,##0.00;-#,##0.00;0.00'
DATE = 'dd-mmm-yy'
BOLD = Font(bold=True)
HEAD = Font(bold=True, color='FFFFFF')
HEAD_FILL = PatternFill('solid', fgColor='1F4E78')
PARTY_FILL = PatternFill('solid', fgColor='DDEBF7')
TOTAL_TOP = Border(top=Side(style='thin'))
SECTION_FILL = PatternFill('solid', fgColor='F2F2F2')
KIND_LABEL = {KIND_BOUNCE: 'Bounced receipt', KIND_CREDIT_NOTE: 'Credit note', 'invoice': 'Invoice',
              KIND_RECEIPT: 'Receipt (on account)', 'other': 'Other'}


# Ageing buckets, by days since the bill date, as Tally ages: (up to and including, title);
# None = no limit. Tally's '< 30 days' holds day 30, '30 to 60 days' days 31-60, and so on
# (checked against Tally's Group Outstandings to the paisa).
AGEING = ((30, '< 30 days'), (60, '30 to 60 days'), (90, '60 to 90 days'), (None, '> 90 days'))
AMT = '#,##0.00;-#,##0.00;""'


def _bucket(age_days):
    """Index into AGEING; a bill with no date is counted oldest, one dated after today newest."""
    if age_days is None:
        return len(AGEING) - 1
    for i, (upto, _t) in enumerate(AGEING):
        if upto is None or age_days <= upto:
            return i
    return len(AGEING) - 1


def _f(v):
    """Decimal -> float for openpyxl; None stays empty."""
    return None if v is None else float(v)


def _header(ws, row, titles, widths):
    for i, (t, w) in enumerate(zip(titles, widths), start=1):
        c = ws.cell(row=row, column=i, value=t)
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def _title(ws, lines):
    for i, line in enumerate(lines, start=1):
        ws.cell(row=i, column=1, value=line).font = Font(bold=(i == 1), size=13 if i == 1 else 10)
    return len(lines) + 2


def dealers_in_file(*, dealers, bills, payments, cheques, cleared=()):
    """The dealer ids the Outstanding file lists: pending bills, PDCs held, payments not in
    Tally or cleared cheques not in Tally."""
    known = {d['dealer_id'] for d in dealers}
    ids = ({b['dealer_id'] for b in bills} | {c['dealer_id'] for c in cheques if c['status'] in R.HELD}
           | {p['dealer_id'] for p in payments if p['status'] == R.OPEN} | {c['dealer_id'] for c in cleared})
    return ids & known


def _inr(v):
    """'₹1,23,456' (Indian grouping, whole rupees; '-₹500' when the dealer is in credit)."""
    n = int(round(float(v or 0)))
    digits = str(abs(n))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ','.join(([head] if head else []) + groups) + ',' + tail
    return ('-' if n < 0 else '') + '₹' + digits


def build_outstanding_xlsx(*, as_of, dealers, bills, payments, cheques, bounced_cheques, cheques_note, today,
                           company='', cleared=(), only_ids=None, heading=None, party_notes=None,
                           sheets=None, view='bills'):
    """`bills` the snapshot of `as_of`; `cheques` mapped cheques (with dealer_id), any status;
    `bounced_cheques` {(cheque_no, bank): boo_ref}; `cheques_note` says where/when they were read;
    `cleared` the cleared cheques Tally has no receipt for yet (rules.cleared_not_in_tally).

    For one executive's file: `only_ids` the dealers to show, `heading` a line under the title
    (whose list this is), `party_notes` {dealer_id: text} beside each party's name. `sheets`
    [{title, only_ids, heading, party_notes}]: one sheet for each, in place of the one.
    `view` 'ageing': each sheet in the Ageing view (fill_ageing) instead of bill by bill."""
    by_id = {d['dealer_id']: d for d in dealers}
    bills_by = defaultdict(list)
    for b in bills:
        bills_by[b['dealer_id']].append(b)
    for v in bills_by.values():
        v.sort(key=lambda b: (b['bill_date'] or as_of, b['ref_no']))

    def fill(ws, only_ids, heading, party_notes):
        # Dealers with anything to show, in ledger-name order as Tally lists them.
        ids = dealers_in_file(dealers=dealers, bills=bills, payments=payments, cheques=cheques, cleared=cleared)
        if only_ids is not None:
            ids &= set(only_ids)
        shown = sorted((by_id[i] for i in ids), key=lambda d: d['tally_ledger_name'].lower())
        summaries = {d['dealer_id']: R.dealer_summary(d, bills_by.get(d['dealer_id'], []), payments, cheques,
                                                      bounced_cheques.keys(), cleared) for d in shown}
        as_of_txt = as_of.strftime('%d-%b-%y') if as_of else 'no Outstanding upload yet'
        subtitle = f'Tally as of {as_of_txt} · PDCs: {cheques_note} · downloaded {today.strftime("%d-%b-%y")}'

        row = _title(ws, [f'{company} — Bills outstanding (dealer-wise)'.lstrip(' —')]
                     + ([heading] if heading else []) + [subtitle])
        titles = ['Date', 'Ref. No.', "Party's Name", 'Type', 'Opening Amount', 'Pending Amount',
                  'Received, not in Tally', 'PDCs held', 'Due on', 'Overdue by days', 'Note']
        ncol = len(titles)
        _header(ws, row, titles, [11, 14, 46, 15, 16, 16, 16, 16, 11, 10, 40])
        row += 1
        grand = {'pending': R.ZERO, 'received': R.ZERO, 'pdc': R.ZERO}
        for d in shown:
            s = summaries[d['dealer_id']]
            # Each bill as it stands once the dealer's credits are set against the oldest bills
            # first (settled_lines): a bill a credit paid off, and a used-up credit, are not listed.
            dbills = R.settled_lines(bills_by.get(d['dealer_id'], []))
            ws.cell(row=row, column=3, value=d['tally_ledger_name']).font = BOLD
            if party_notes and party_notes.get(d['dealer_id']):
                ws.cell(row=row, column=11, value=party_notes[d['dealer_id']]).font = Font(italic=True, color='7A869A')
            for col in range(1, ncol + 1):
                ws.cell(row=row, column=col).fill = PARTY_FILL
            row += 1
            for b in dbills:
                vals = {1: b['bill_date'], 2: b['ref_no'], 4: KIND_LABEL.get(b['kind'], b['kind'] or ''),
                        5: _f(b['opening_amt']), 6: _f(b['pending_amt']), 9: b['due_on'], 10: b['overdue_days'],
                        11: R.BOUNCE_LABEL if b['kind'] == KIND_BOUNCE else None}
                for col, v in vals.items():
                    ws.cell(row=row, column=col, value=v)
                for col in (1, 9):
                    ws.cell(row=row, column=col).number_format = DATE
                for col in (5, 6):
                    ws.cell(row=row, column=col).number_format = DRCR
                row += 1

            # The party total: Tally O/S, and beside it what Tally does not know yet.
            ws.cell(row=row, column=3, value=f'Total ({len(dbills)} bill{"s" if len(dbills) != 1 else ""})').font = BOLD
            for col, v, fmt in ((6, s['tally_os'], DRCR), (7, s['received_not_in_tally'] or None, MONEY),
                                (8, s['pdc_amount'] or None, MONEY)):
                c = ws.cell(row=row, column=col, value=_f(v))
                c.number_format, c.font = fmt, BOLD
            # Effective Outstanding: Pending Amount less what was received but is not in Tally
            # yet. PDCs held are not taken off.
            notes = [f"Effective Outstanding: {_inr(s['tally_os'] - (s['received_not_in_tally'] or R.ZERO))}"]
            if s['cleared_cheques']:
                notes.append(f"{s['cleared_cheques']} cleared cheque{'s' if s['cleared_cheques'] != 1 else ''} not in Tally")
            if s['pdc_count']:
                notes.append(f"{s['pdc_count']} PDC{'s' if s['pdc_count'] != 1 else ''}, next "
                             f"{s['next_pdc_date'].strftime('%d-%b-%y')}")
            if d.get('exclude_from_chase'):
                notes.append('Excluded from chase')
            if notes:
                ws.cell(row=row, column=11, value='; '.join(notes)).font = Font(italic=True)
            for col in range(1, ncol + 1):
                ws.cell(row=row, column=col).border = TOTAL_TOP
            grand['pending'] += s['tally_os']
            grand['received'] += s['received_not_in_tally']
            grand['pdc'] += s['pdc_amount']
            row += 2

        if not shown:
            ws.cell(row=row, column=3, value='No dealer with outstanding.').font = Font(italic=True)
            row += 2
        ws.cell(row=row, column=3, value='Grand Total').font = BOLD
        for col, v, fmt in ((6, grand['pending'], DRCR), (7, grand['received'], MONEY), (8, grand['pdc'], MONEY)):
            c = ws.cell(row=row, column=col, value=_f(v))
            c.number_format, c.font = fmt, BOLD
        for col in range(1, ncol + 1):
            ws.cell(row=row, column=col).border = Border(top=Side(style='thin'), bottom=Side(style='double'))

    def fill_ageing(ws, only_ids, heading, party_notes):
        ids = {b['dealer_id'] for b in bills} & set(by_id)
        if only_ids is not None:
            ids &= set(only_ids)
        shown = sorted((by_id[i] for i in ids), key=lambda d: d['tally_ledger_name'].lower())
        as_of_txt = as_of.strftime('%d-%b-%y') if as_of else 'no Outstanding upload yet'
        row = _title(ws, [f'{company} — Group Outstandings, ageing-wise'.lstrip(' —')]
                     + ([heading] if heading else [])
                     + [f'Tally as of {as_of_txt} · aged by bill date to {today.strftime("%d-%b-%y")} · '
                        f'downloaded {today.strftime("%d-%b-%y")}',
                        'Debit amounts are less what was received but is not in Tally yet (logged payments, '
                        'cleared PDCs), oldest first.'])
        groups = ['Pending Bills'] + [t for _upto, t in AGEING]
        notes = bool(party_notes)
        last = 1 + 2 * len(groups)                     # the last amount column
        ncol = last + (1 if notes else 0)
        # Two heading rows, as Tally: the group over its Debit | Credit.
        top, sub = row, row + 1
        cell = ws.cell(row=top, column=1, value='Particulars')
        ws.merge_cells(start_row=top, start_column=1, end_row=sub, end_column=1)
        for g, title in enumerate(groups):
            col = 2 + 2 * g
            ws.cell(row=top, column=col, value=title)
            ws.merge_cells(start_row=top, start_column=col, end_row=top, end_column=col + 1)
            ws.cell(row=sub, column=col, value='Debit')
            ws.cell(row=sub, column=col + 1, value='Credit')
        if notes:
            ws.cell(row=top, column=ncol, value='Beat / note')
            ws.merge_cells(start_row=top, start_column=ncol, end_row=sub, end_column=ncol)
        for r in (top, sub):
            for col in range(1, ncol + 1):
                cell = ws.cell(row=r, column=col)
                cell.font, cell.fill = HEAD, HEAD_FILL
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions['A'].width = 52
        for col in range(2, last + 1):
            ws.column_dimensions[get_column_letter(col)].width = 14
        if notes:
            ws.column_dimensions[get_column_letter(ncol)].width = 40
        ws.freeze_panes = ws.cell(row=sub + 1, column=2)
        row = sub + 1

        grand = [R.ZERO] * (2 * len(groups))
        for d in shown:
            sums = [R.ZERO] * (2 * len(groups))
            for b in bills_by.get(d['dealer_id'], []):
                amt = b['pending_amt'] or R.ZERO
                if not amt:
                    continue
                side = 0 if amt > 0 else 1
                for g in (0, 1 + _bucket(b.get('age_days'))):
                    sums[2 * g + side] += abs(amt)
            received = R.dealer_summary(d, bills_by.get(d['dealer_id'], []), payments, cheques,
                                        bounced_cheques.keys(), cleared)['received_not_in_tally'] or R.ZERO
            left = received
            for g in range(len(groups) - 1, 0, -1):    # oldest age first
                take = min(left, sums[2 * g])
                sums[2 * g] -= take
                sums[0] -= take
                left -= take
            if left > 0:                               # more than the Debit: a Credit, newest
                sums[1] += left
                sums[3] += left
            ws.cell(row=row, column=1, value=d['tally_ledger_name'])
            for k, v in enumerate(sums):
                c = ws.cell(row=row, column=2 + k, value=_f(v) if v else None)
                c.number_format = AMT
                grand[k] += v
            if notes and party_notes.get(d['dealer_id']):
                ws.cell(row=row, column=ncol, value=party_notes[d['dealer_id']]).font = Font(italic=True, color='7A869A')
            row += 1
        if not shown:
            ws.cell(row=row, column=1, value='No dealer with pending bills.').font = Font(italic=True)
            row += 1
        ws.cell(row=row, column=1, value='Grand Total').font = BOLD
        for k, v in enumerate(grand):
            c = ws.cell(row=row, column=2 + k, value=_f(v))
            c.number_format, c.font = AMT.replace(';""', ';0.00'), BOLD
        for col in range(1, ncol + 1):
            ws.cell(row=row, column=col).border = Border(top=Side(style='thin'), bottom=Side(style='double'))

        # Sections easy to tell apart: a thick line before each (Pending Bills, each age) and
        # after the last, from the heading to the Grand Total; every other one lightly shaded.
        starts = [2 + 2 * g for g in range(len(groups))]
        thick = Side(style='medium')
        for r in range(top, row + 1):
            for g, col in enumerate(starts):
                for k in range(2):
                    c = ws.cell(row=r, column=col + k)
                    b0 = c.border
                    c.border = Border(left=thick if k == 0 else b0.left,
                                      right=thick if col + k == last else b0.right,
                                      top=b0.top, bottom=b0.bottom)
                    if r > sub and g % 2 == 1:
                        c.fill = SECTION_FILL

    wb = Workbook()
    specs = sheets or [{'title': 'Outstanding', 'only_ids': only_ids, 'heading': heading,
                        'party_notes': party_notes}]
    for n, spec in enumerate(specs):
        ws = wb.active if n == 0 else wb.create_sheet()
        ws.title = spec['title'][:31]
        (fill_ageing if view == 'ageing' else fill)(ws, spec.get('only_ids'), spec.get('heading'),
                                                    spec.get('party_notes'))

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

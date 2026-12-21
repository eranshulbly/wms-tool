# -*- encoding: utf-8 -*-
"""The dealer supply sheet: one sheet for the invoices of one dealer, chosen by the user.

After an IRN'd invoice is uploaded its order is Dispatch Ready (irn_close.py). On the
Supply Sheet page the user picks a dealer (only dealers with such invoices not yet on a
sheet), then which of that dealer's invoices go on the sheet with the cases of each,
previews it, and downloads it. Downloading numbers the sheet (SS-nnn, the per-warehouse
counter), records each invoice on it (supply_sheet_issue, one row per invoice sharing the number) and marks
those orders dispatched (Completed, with the dispatch date) — all in one transaction.
A preview changes nothing.

Top left of the sheet is the dealer's town (Outlet Master city, as on the picklist); top
right its title, SUPPLY_SHEET_TITLE in .env (default the company name); "Approved by" is
the user who makes the sheet.
"""

import os
from datetime import datetime
from io import BytesIO

from api.db_manager import mysql_manager
from api.shared.timeutil import now_local
from api.core.logging import get_logger

logger = get_logger(__name__)


class DealerSheetError(Exception):
    """The sheet cannot be made. The message says why, for the user."""


def _in(ids):
    return ','.join(['%s'] * len(ids))


def _dealer_key(row):
    """Which dealer an order belongs to: its dealer record, else the buyer's name."""
    if row.get('dealer_id'):
        return f"d{row['dealer_id']}"
    return f"n{(row.get('purchaser_name') or '').strip().upper()}"


def _pending(company_ids, extra_sql='', extra_params=()):
    """Dispatch Ready orders with their invoice that are on no supply sheet yet — or only
    on sheets they came back from (sheet_return.py)."""
    sql = f"""SELECT po.potential_order_id, po.original_order_id, po.company_id, po.warehouse_id,
                     po.dealer_id, po.purchaser_name, po.purchaser_sap_code, po.order_type,
                     d.name AS dealer_name,
                     i.invoice_number, i.invoice_date, i.invoice_round_off_amount AS invoice_value,
                     i.irn_number, i.ack_number, i.ack_date
                FROM potential_order po
                JOIN invoice i ON i.potential_order_id = po.potential_order_id
                LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
               WHERE po.status = 'Dispatch Ready'
                 AND NOT EXISTS (SELECT 1 FROM supply_sheet_issue s
                                  WHERE s.potential_order_id = po.potential_order_id
                                    AND NOT EXISTS (SELECT 1 FROM supply_sheet_return r
                                                     WHERE r.supply_sheet_id = s.supply_sheet_id))
                 {extra_sql}"""
    params = list(extra_params)
    if company_ids is not None:
        if not company_ids:
            return []
        sql += f" AND po.company_id IN ({_in(company_ids)})"
        params += list(company_ids)
    rows = mysql_manager.execute_query(sql + " ORDER BY i.invoice_date, i.invoice_number",
                                       tuple(params)) or []
    # One row per order (an order re-invoiced keeps its latest invoice row).
    out = {}
    for r in rows:
        out[r['potential_order_id']] = r
    return list(out.values())


def _towns(rows):
    from api.modules.fulfillment.order import picklist
    return picklist._city_by_gstin(rows) if rows else {}


def pending_dealers(company_ids):
    """Dealers with invoices waiting for a supply sheet, by name."""
    rows = _pending(company_ids)
    towns = _towns(rows)
    dealers = {}
    for r in rows:
        k = _dealer_key(r)
        d = dealers.setdefault(k, {
            'dealer_key': k,
            'name': r['dealer_name'] or r['purchaser_name'] or '',
            'town': towns.get(r['potential_order_id'], '') or '',
            'invoice_count': 0,
            'total_value': 0.0,
        })
        d['invoice_count'] += 1
        d['total_value'] += float(r['invoice_value'] or 0)
        if not d['town']:
            d['town'] = towns.get(r['potential_order_id'], '') or ''
    return sorted(dealers.values(), key=lambda d: d['name'].upper())


def pending_invoices(company_ids, dealer_key):
    """That dealer's invoices waiting for a supply sheet, oldest first."""
    from api.modules.logistics.supply_sheet import sheet_return
    rows = [r for r in _pending(company_ids) if _dealer_key(r) == dealer_key]
    back = sheet_return.returned_cases(r['potential_order_id'] for r in rows)
    return [{
        'potential_order_id': r['potential_order_id'],
        # came back undelivered from a sheet: its cases, to fill in, and that sheet's number
        'returned_cases': back.get(r['potential_order_id'], (None, None))[0],
        'returned_from': back.get(r['potential_order_id'], (None, None))[1],
        'invoice_number': r['invoice_number'],
        'order_number': r['original_order_id'],
        'invoice_date': r['invoice_date'].isoformat() if r['invoice_date'] else None,
        'invoice_value': float(r['invoice_value']) if r['invoice_value'] is not None else None,
    } for r in rows]


def _cases_for(rows, cases):
    """{potential_order_id: cases} as the user typed them: a whole number for every invoice."""
    cases = cases or {}
    out, missing = {}, []
    for r in rows:
        pid = r['potential_order_id']
        raw = cases.get(str(pid), cases.get(pid))
        v = '' if raw is None else str(raw).strip()
        if not v.isdigit() or int(v) > 9999:
            missing.append(r['invoice_number'])
            continue
        out[pid] = int(v)
    if missing:
        raise DealerSheetError('Enter the cases (a whole number) for ' + ', '.join(missing) + '.')
    return out


def _selected(company_ids, potential_order_ids):
    """The chosen orders, checked: all still waiting for a sheet, all one dealer."""
    ids = sorted({int(x) for x in (potential_order_ids or [])})
    if not ids:
        raise DealerSheetError('Choose at least one invoice.')
    rows = _pending(company_ids, f"AND po.potential_order_id IN ({_in(ids)})", ids)
    missing = set(ids) - {r['potential_order_id'] for r in rows}
    if missing:
        raise DealerSheetError(f'{len(missing)} of the chosen invoices are already on a supply sheet '
                               f'or no longer Dispatch Ready — refresh and choose again.')
    if len({_dealer_key(r) for r in rows}) != 1:
        raise DealerSheetError('The chosen invoices are for more than one dealer — a supply sheet '
                               'is for one dealer.')
    if len({r['warehouse_id'] for r in rows}) != 1:
        raise DealerSheetError('The chosen invoices are from more than one warehouse.')
    return rows


def _setting(name, default):
    v = (os.environ.get(name) or '').strip()
    return v or default


def _title(rows):
    """The title printed at the top right of the sheet."""
    co = mysql_manager.execute_query("SELECT name FROM company WHERE company_id = %s",
                                     (rows[0]['company_id'],)) or [{}]
    return _setting('SUPPLY_SHEET_TITLE', co[0].get('name') or '')


def _inr(v):
    """Whole rupees with Indian digit grouping: 1234567 -> 12,34,567."""
    n = int(round(float(v or 0)))
    sign, d = ('-' if n < 0 else ''), str(abs(n))
    if len(d) > 3:
        head, tail = d[:-3], d[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        d = ','.join(groups + [tail])
    return sign + d


def _pdf(rows, cases, sheet_id, approver='', sheet_date=None, preview=False):
    """The sheet, laid out as the warehouse's own: A4 portrait, four bordered columns
    (Invoice No. | Order No. | Invoice Value | Cases) under the party's name, all bold,
    the date the largest text; the dealer's town at the top left. Text that does not fit its cell is wrapped, then made smaller.
    Above the table at the top right: a QR code of the sheet's unique id (its SS number),
    with the id printed under it."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    title = _title(rows)
    towns = _towns(rows)
    place = ', '.join(dict.fromkeys(t.strip().upper() for t in towns.values() if t and t.strip()))
    when = sheet_date or now_local().date()        # the day it is made, in India
    party = ', '.join(dict.fromkeys((r['dealer_name'] or r['purchaser_name'] or '').strip()
                                    for r in rows if (r['dealer_name'] or r['purchaser_name'])))

    FONT = 'Helvetica-Bold'
    BASE, BIG = 15, 24                                    # the template's proportions
    page_w, page_h = A4
    left = 11 * mm
    # Column widths in the template's ratio, its Town column taken out and the room given
    # to Account Name, Invoice Value and Cases.
    ratio = [350, 680, 210, 170]
    usable = page_w - 2 * left
    W = [usable * x / sum(ratio) for x in ratio]
    X = [left]
    for w in W:
        X.append(X[-1] + w)

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle('Supply Sheet')

    def text(x0, x1, top, h, value, size=BASE, minsize=7):
        """Centre `value` in the box, wrapping and shrinking until it fits."""
        value = str(value or '')
        if not value:
            return
        pad = 1.5 * mm
        bw, bh = (x1 - x0) - 2 * pad, h - 2 * pad
        sz = size
        while True:
            lines = []
            for part in value.split('\n'):
                lines += simpleSplit(part, FONT, sz, bw) or ['']
            lh = sz * 1.15
            if (all(stringWidth(l, FONT, sz) <= bw for l in lines) and len(lines) * lh <= bh) or sz <= minsize:
                break
            sz -= 0.5
        c.setFont(FONT, sz)
        y = top - h / 2 + (len(lines) * lh) / 2 - sz * 0.85
        for l in lines:
            c.drawCentredString((x0 + x1) / 2, y, l)
            y -= lh

    def box(x0, x1, top, h):
        c.rect(x0, top - h, x1 - x0, h)

    # QR code of the sheet's id, top right, the id printed under it.
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    q = 26 * mm
    qr = QrCodeWidget(sheet_id, barLevel='M')
    x0, y0, x1, y1 = qr.getBounds()
    d = Drawing(q, q, transform=[q / (x1 - x0), 0, 0, q / (y1 - y0), 0, 0])
    d.add(qr)
    top = page_h - 8 * mm
    renderPDF.draw(d, c, X[4] - q, top - q)
    c.setFont(FONT, 11)
    c.drawRightString(X[4], top - q - 4 * mm, f'Sheet ID: {sheet_id}')

    c.setLineWidth(0.8)
    y = top - q - 8 * mm

    # Row 1: dealer's town | title
    h = 11 * mm
    box(X[0], X[1], y, h); text(X[0], X[1], y, h, place)
    box(X[1], X[4], y, h); text(X[1], X[4], y, h, title)
    y -= h
    # Row 2: date | Driver | Approved by
    h = 21 * mm
    box(X[0], X[1], y, h); text(X[0], X[1], y, h, when.strftime('%d.%m.%Y'), BIG)
    box(X[1], X[2], y, h); text(X[1], X[2], y, h, 'Driver')
    box(X[2], X[4], y, h); text(X[2], X[4], y, h, 'Approved by --' + (f'\n{approver}' if approver else ''))
    y -= h
    # Rows 3-4: headings; the party's name above "Order No."
    h3, h4 = 20 * mm, 9 * mm
    box(X[0], X[1], y, h3); text(X[0], X[1], y, h3, 'Invoice No.')
    box(X[1], X[2], y, h3); text(X[1], X[2], y, h3, party)
    box(X[2], X[3], y, h3); text(X[2], X[3], y, h3, 'Invoice\nValue')
    box(X[3], X[4], y, h3); text(X[3], X[4], y, h3, 'Cases')
    y -= h3
    for k in range(4):
        box(X[k], X[k + 1], y, h4)
    text(X[1], X[2], y, h4, 'Order No.')
    y -= h4

    # Data rows (at least five, as on the printed sheet), then the totals
    h = 10 * mm
    total_value, total_cases = 0, 0
    body = []
    for r in rows:
        v = float(r['invoice_value'] or 0)
        n = cases.get(r['potential_order_id'], 0)
        total_value += v
        total_cases += n
        body.append([r['invoice_number'], r['original_order_id'] or '', _inr(v), str(n)])
    body += [[''] * 4] * max(0, 5 - len(body))
    for cells in body:
        if y - h < 15 * mm:
            c.showPage(); c.setLineWidth(0.8); y = page_h - 12 * mm
        for k, val in enumerate(cells):
            box(X[k], X[k + 1], y, h); text(X[k], X[k + 1], y, h, val)
        y -= h
    for k in range(4):
        box(X[k], X[k + 1], y, h)
    text(X[2], X[3], y, h, _inr(total_value))
    text(X[3], X[4], y, h, str(total_cases))

    if preview:
        c.saveState()
        c.setFillGray(0.5, 0.18)
        c.setFont(FONT, 90)
        c.translate(page_w / 2, page_h / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, 'PREVIEW')
        c.restoreState()
    c.save()
    return buf.getvalue()


def _filename(number, rows):
    name = rows[0]['dealer_name'] or rows[0]['purchaser_name'] or 'dealer'
    safe = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in name).strip('_')[:40]
    return f"supply_sheet_{number}_{safe}.pdf"


def preview(company_ids, potential_order_ids, cases, user_name=''):
    """(filename, PDF) of the sheet as it would be made, marked PREVIEW. Changes nothing;
    its id is the next SS number, which the download takes unless another sheet is made
    first."""
    rows = _selected(company_ids, potential_order_ids)
    got = mysql_manager.execute_query(
        "SELECT counter FROM supply_sheet_counter WHERE warehouse_id = %s",
        (rows[0]['warehouse_id'],)) or []
    number = f"SS-{(got[0]['counter'] if got else 0) + 1:03d}"
    return _filename('preview', rows), _pdf(rows, _cases_for(rows, cases), number, user_name, preview=True)


def make(company_ids, potential_order_ids, cases, user_id, user_name=''):
    """Number the sheet, record its invoices, mark their orders dispatched; return
    (filename, PDF, sheet_number). Nothing changes if any invoice was taken meanwhile."""
    from api.modules.fulfillment.order.models import OrderState

    rows = _selected(company_ids, potential_order_ids)
    ids = [r['potential_order_id'] for r in rows]
    cases = _cases_for(rows, cases)
    wh = rows[0]['warehouse_id']
    now = datetime.utcnow()

    st = OrderState.find_by_name('Completed')
    if not st:
        st = OrderState(state_name='Completed', description='Order completed and dispatched')
        st.save()

    with mysql_manager.get_cursor() as c:
        c.execute(f"""UPDATE potential_order SET status = 'Completed', updated_at = %s
                       WHERE potential_order_id IN ({_in(ids)}) AND status = 'Dispatch Ready'""",
                  (now, *ids))
        if c.rowcount != len(ids):
            raise DealerSheetError('Some of these invoices were dispatched by someone else just now '
                                   '— refresh and choose again.')
        c.execute(f"""UPDATE `order` SET status = 'Completed', dispatched_date = %s, updated_at = %s
                       WHERE potential_order_id IN ({_in(ids)})""", (now, now, *ids))
        c.executemany("""INSERT INTO order_state_history (potential_order_id, state_id, changed_by, changed_at)
                         VALUES (%s, %s, %s, %s)""", [(pid, st.state_id, user_id, now) for pid in ids])

        c.execute("""INSERT INTO supply_sheet_counter (warehouse_id, counter) VALUES (%s, 1)
                     ON DUPLICATE KEY UPDATE counter = counter + 1""", (wh,))
        c.execute("SELECT counter FROM supply_sheet_counter WHERE warehouse_id = %s", (wh,))
        number = f"SS-{(c.fetchone() or {}).get('counter', 1):03d}"

        c.executemany(
            """INSERT INTO supply_sheet_issue
                   (sheet_number, potential_order_id, invoice_number, original_order_id,
                    company_id, warehouse_id, invoice_value, invoice_date, irn, ack_number,
                    ack_date, cases, created_by, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(number, r['potential_order_id'], r['invoice_number'], r['original_order_id'],
              r['company_id'], wh, r['invoice_value'], r['invoice_date'], r['irn_number'],
              r['ack_number'] or '', r['ack_date'], cases[r['potential_order_id']], user_id, now)
             for r in rows])

    logger.info('Dealer supply sheet made; orders dispatched', extra={
        'supply_sheet': number, 'potential_order_ids': ids, 'user_id': user_id})
    return _filename(number, rows), _pdf(rows, cases, number, user_name, sheet_date=now_local().date()), number

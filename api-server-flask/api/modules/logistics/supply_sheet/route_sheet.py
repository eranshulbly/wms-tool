# -*- encoding: utf-8 -*-
"""The route supply sheet: one sheet for the invoices of the dealers on one route.

After an IRN'd invoice is uploaded its order is Dispatch Ready (irn_close.py). On the
Supply Sheet page the user picks a route (Supply Sheet → Routes, routes.py); every invoice
of that route's dealers that is Dispatch Ready and on no sheet yet is listed, by dealer.
The user unticks any not going, types the cases of each, previews and downloads.
Downloading numbers the sheet (SS-nnn, the per-warehouse counter, one number for the whole
route), records each invoice on it (supply_sheet_issue, one row per invoice sharing the
number, with the route's id and name as they were), and marks those orders dispatched
(Completed, with the dispatch date) — all in one transaction. A preview changes nothing.

A dealer on no route (or on an inactive one) is on the Unmapped route (UNMAPPED, id 0):
its invoices can go out together on one sheet headed "Unmapped", recorded with no route id.
They are also reported (pending_routes()['unrouted']) so the page can ask for a route.

The sheet: top left the route's name, top right its title (SUPPLY_SHEET_TITLE in .env,
default the company name); one table Party | Town | Invoice No. | Order No. | Invoice Value
| Cases, by party; the totals under it. "Approved by" is the user who makes the sheet.
"""

import os
from datetime import datetime
from io import BytesIO

from api.db_manager import mysql_manager
from api.shared.timeutil import now_local
from api.core.logging import get_logger

logger = get_logger(__name__)


UNMAPPED = 0
UNMAPPED_NAME = 'Unmapped'


class SheetError(Exception):
    """The sheet cannot be made. The message says why, for the user."""


def _in(ids):
    return ','.join(['%s'] * len(ids))


def _pending(company_ids, extra_sql='', extra_params=()):
    """Dispatch Ready orders with their invoice that are on no supply sheet yet — or only on
    sheets they came back from (sheet_return.py) — each with its dealer and the dealer's
    route (route_id None: on no route; such a dealer's invoices go out by dealer instead,
    dealer_sheet.py)."""
    sql = f"""SELECT po.potential_order_id, po.original_order_id, po.company_id, po.warehouse_id,
                     po.dealer_id, po.purchaser_name, po.purchaser_sap_code, po.order_type,
                     d.name AS dealer_name, d.gstin AS dealer_gstin, d.town AS dealer_town,
                     i.invoice_number, i.invoice_date, i.invoice_round_off_amount AS invoice_value,
                     i.irn_number, i.ack_number, i.ack_date
                FROM potential_order po
                JOIN invoice i ON i.potential_order_id = po.potential_order_id
                LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
               WHERE po.status = 'Dispatch Ready'
                 AND NOT EXISTS (SELECT 1 FROM supply_sheet_issue s
                                  WHERE s.potential_order_id = po.potential_order_id
                                    AND NOT EXISTS (SELECT 1 FROM supply_sheet_return x
                                                     WHERE x.supply_sheet_id = s.supply_sheet_id))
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
    rows = list(out.values())
    # Its route: the dealer's own, else its city's (routes.py) — the city as on the sheet.
    from api.modules.logistics.supply_sheet import routes as R
    towns = _towns(rows)
    # an order whose GSTIN gives no city: the dealer's city as on the Routes page
    of_dealer = R.dealer_cities([{'dealer_id': r['dealer_id'], 'name': r['dealer_name'] or r['purchaser_name'] or '',
                                  'gstin': r['dealer_gstin'], 'town': r['dealer_town']}
                                 for r in rows if r['dealer_id'] and not towns.get(r['potential_order_id'])])
    overrides, cities = R.dealer_overrides(), R.city_routes()
    for r in rows:
        city = towns.get(r['potential_order_id']) or of_dealer.get(r['dealer_id'], ('', ''))[0]
        route, via = R.route_of(r['dealer_id'], city, overrides, cities)
        r.update(route_id=route['route_id'] if route else None, route_name=route['name'] if route else None,
                 route_active=route['is_active'] if route else None, route_via=via)
    return rows


def _party(r):
    return (r['dealer_name'] or r['purchaser_name'] or '').strip()


def _towns(rows):
    """{potential_order_id: town}: the Outlet Master city by the order's GSTIN (as on the
    picklist), else the dealer's own town."""
    from api.modules.fulfillment.order import picklist
    by_gst = picklist._city_by_gstin(rows) if rows else {}
    return {r['potential_order_id']: by_gst.get(r['potential_order_id']) or (r.get('dealer_town') or '')
            for r in rows}


def pending_routes(company_ids):
    """{'routes': every active route with its waiting invoices (count, value, dealers),
        'unrouted': dealers with waiting invoices that are on no route}."""
    from api.modules.logistics.supply_sheet import routes as R
    rows = _pending(company_ids)
    routes = {r['route_id']: {'route_id': r['route_id'], 'name': r['name'], 'dealer_count': r['dealer_count'],
                              'cities': r['cities'], 'invoice_count': 0, 'total_value': 0.0, 'waiting_dealers': 0}
              for r in R.list_routes() if r['is_active']}
    waiting_by_route = {}
    unrouted = {}
    towns = None
    for r in rows:
        v = float(r['invoice_value'] or 0)
        if r['route_id'] in routes:
            x = routes[r['route_id']]
            x['invoice_count'] += 1
            x['total_value'] += v
            waiting_by_route.setdefault(r['route_id'], set()).add(r['dealer_id'])
        else:
            if towns is None:
                towns = _towns(rows)
            key = r['dealer_id'] or f"n:{_party(r).upper()}"
            u = unrouted.setdefault(key, {'dealer_id': r['dealer_id'], 'name': _party(r),
                                          'town': towns.get(r['potential_order_id'], ''),
                                          'invoice_count': 0, 'total_value': 0.0,
                                          'invoices': []})
            u['invoice_count'] += 1
            u['total_value'] += v
            u['invoices'].append(r['invoice_number'])
    for rid, dealers in waiting_by_route.items():
        routes[rid]['waiting_dealers'] = len(dealers)
    out = list(routes.values())
    if unrouted:
        out.append({'route_id': UNMAPPED, 'name': UNMAPPED_NAME, 'unmapped': True,
                    'dealer_count': len(unrouted), 'cities': [],
                    'invoice_count': sum(u['invoice_count'] for u in unrouted.values()),
                    'total_value': sum(u['total_value'] for u in unrouted.values()),
                    'waiting_dealers': len(unrouted)})
    return {'routes': out,
            'unrouted': sorted(unrouted.values(), key=lambda u: u['name'].upper())}


def route_invoices(company_ids, route_id):
    """The route's waiting invoices, by party then date. UNMAPPED: those of dealers on no
    active route."""
    _route_row(route_id)
    from api.modules.logistics.supply_sheet import sheet_return
    rows = [r for r in _pending(company_ids) if _on(r, route_id)]
    towns = _towns(rows)
    back = sheet_return.returned_cases(r['potential_order_id'] for r in rows)
    rows.sort(key=lambda r: (_party(r).upper(), r['invoice_date'] or datetime.min.date(), r['invoice_number']))
    return [{
        'potential_order_id': r['potential_order_id'],
        'dealer_id': r['dealer_id'],
        'dealer_name': _party(r),
        'town': towns.get(r['potential_order_id'], ''),
        'invoice_number': r['invoice_number'],
        'order_number': r['original_order_id'],
        'invoice_date': r['invoice_date'].isoformat() if r['invoice_date'] else None,
        'invoice_value': float(r['invoice_value']) if r['invoice_value'] is not None else None,
        # came back undelivered from a sheet: its cases, to fill in, and that sheet's number
        'returned_cases': back.get(r['potential_order_id'], (None, None))[0],
        'returned_from': back.get(r['potential_order_id'], (None, None))[1],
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
        raise SheetError('Enter the cases (a whole number) for ' + ', '.join(missing) + '.')
    return out


def _route_row(route_id):
    """{route_id, name}: the active route, or the Unmapped route (route_id None)."""
    if route_id == UNMAPPED:
        return {'route_id': None, 'name': UNMAPPED_NAME, 'is_active': True}
    route = mysql_manager.execute_query(
        'SELECT route_id, name, is_active FROM delivery_route WHERE route_id = %s', (route_id,)) or []
    if not route or not route[0]['is_active']:
        raise SheetError('That route does not exist or is inactive — refresh.')
    return route[0]


def _on(r, route_id):
    """Is the pending row on this route (UNMAPPED: on no active route)?"""
    if route_id == UNMAPPED:
        return not (r['route_id'] and r['route_active'])
    return r['route_id'] == route_id


def _selected(company_ids, route_id, potential_order_ids):
    """The chosen orders, checked: all still waiting for a sheet, all of dealers on this
    route (as the route is now), one warehouse. With the route row."""
    try:
        route_id = int(route_id)
    except (TypeError, ValueError):
        raise SheetError('Choose a route.')
    route = _route_row(route_id)
    ids = sorted({int(x) for x in (potential_order_ids or [])})
    if not ids:
        raise SheetError('Choose at least one invoice.')
    rows = _pending(company_ids, f"AND po.potential_order_id IN ({_in(ids)})", ids)
    missing = set(ids) - {r['potential_order_id'] for r in rows}
    if missing:
        raise SheetError(f'{len(missing)} of the chosen invoices are already on a supply sheet '
                         f'or no longer Dispatch Ready — refresh and choose again.')
    off = sorted({_party(r) for r in rows if not _on(r, route_id)})
    if off:
        raise SheetError(f"{', '.join(off)} {'is' if len(off) == 1 else 'are'} no longer on route "
                         f"{route['name']} — refresh and choose again.")
    if len({r['warehouse_id'] for r in rows}) != 1:
        raise SheetError('The chosen invoices are from more than one warehouse.')
    rows.sort(key=lambda r: (_party(r).upper(), r['invoice_date'] or datetime.min.date(), r['invoice_number']))
    return route, rows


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


def _pdf(route_name, rows, cases, sheet_id, approver='', sheet_date=None, preview=False):
    """The sheet: A4 portrait, all bold. Above the table at the top right a QR code of the
    sheet's id (its SS number), the id under it. Then: route | title; date | Driver |
    Approved by; one table Party | Town | Route | Invoice No. | Order No. | Invoice Value | Cases,
    one row per invoice (a party's name only on its first row), the totals under it. Text
    that does not fit its cell is wrapped, then made smaller; the table runs on to more
    pages, its heading repeated."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    title = _title(rows)
    towns = _towns(rows)
    when = sheet_date or now_local().date()        # the day it is made, in India

    FONT = 'Helvetica-Bold'
    BASE, BIG = 11, 24
    page_w, page_h = A4
    left = 9 * mm
    ratio = [300, 150, 140, 200, 140, 140, 70]      # Party | Town | Route | Invoice | Order | Value | Cases
    usable = page_w - 2 * left
    W = [usable * x / sum(ratio) for x in ratio]
    X = [left]
    for w in W:
        X.append(X[-1] + w)
    N = len(W)

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f'Supply Sheet {sheet_id} — {route_name}')

    def text(x0, x1, top, h, value, size=BASE, minsize=6):
        """Centre `value` in the box, wrapping and shrinking until it fits."""
        value = str(value or '')
        if not value:
            return
        pad = 1.2 * mm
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

    def watermark():
        if preview:
            c.saveState()
            c.setFillGray(0.5, 0.18)
            c.setFont(FONT, 90)
            c.translate(page_w / 2, page_h / 2)
            c.rotate(35)
            c.drawCentredString(0, 0, 'PREVIEW')
            c.restoreState()

    heads = ['Party', 'Town', 'Route', 'Invoice No.', 'Order No.', 'Invoice\nValue', 'Cases']

    def heading(y):
        h = 10 * mm
        for k in range(N):
            box(X[k], X[k + 1], y, h); text(X[k], X[k + 1], y, h, heads[k])
        return y - h

    # QR code of the sheet's id, top right, the id printed under it.
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    q = 24 * mm
    qr = QrCodeWidget(sheet_id, barLevel='M')
    x0, y0, x1, y1 = qr.getBounds()
    d = Drawing(q, q, transform=[q / (x1 - x0), 0, 0, q / (y1 - y0), 0, 0])
    d.add(qr)
    top = page_h - 8 * mm
    renderPDF.draw(d, c, X[N] - q, top - q)
    c.setFont(FONT, 11)
    c.drawRightString(X[N], top - q - 4 * mm, f'Sheet ID: {sheet_id}')

    c.setLineWidth(0.8)
    y = top - q - 8 * mm
    mid = X[2]
    # Row 1: route | title
    h = 12 * mm
    box(X[0], mid, y, h); text(X[0], mid, y, h, f'Route: {route_name}', 15)
    box(mid, X[N], y, h); text(mid, X[N], y, h, title, 15)
    y -= h
    # Row 2: date | Driver | Approved by
    h = 18 * mm
    box(X[0], mid, y, h); text(X[0], mid, y, h, when.strftime('%d.%m.%Y'), BIG)
    box(mid, X[5], y, h); text(mid, X[5], y, h, 'Driver', 14)
    box(X[5], X[N], y, h); text(X[5], X[N], y, h, 'Approved by --' + (f'\n{approver}' if approver else ''), 12)
    y -= h
    y = heading(y)

    h = 9 * mm
    total_value, total_cases, last = 0, 0, None
    for r in rows:
        if y - h < 22 * mm:
            watermark()
            c.showPage(); c.setLineWidth(0.8)
            y = heading(page_h - 12 * mm)
            last = None
        v = float(r['invoice_value'] or 0)
        n = cases.get(r['potential_order_id'], 0)
        total_value += v
        total_cases += n
        party = _party(r)
        first = party.upper() != last
        last = party.upper()
        cells = [party if first else '', towns.get(r['potential_order_id'], '') if first else '',
                 route_name, r['invoice_number'], r['original_order_id'] or '', _inr(v), str(n)]
        for k, val in enumerate(cells):
            box(X[k], X[k + 1], y, h); text(X[k], X[k + 1], y, h, val)
        y -= h
    if y - h < 22 * mm:                             # the totals, never below the margin
        watermark()
        c.showPage(); c.setLineWidth(0.8)
        y = heading(page_h - 12 * mm)
    box(X[0], X[3], y, h)                           # the count spans Party | Town | Route
    for k in range(3, N):
        box(X[k], X[k + 1], y, h)
    parties = len({_party(r).upper() for r in rows})
    text(X[0], X[3], y, h, f'{parties} part{"y" if parties == 1 else "ies"} · {len(rows)} invoice'
                           f'{"" if len(rows) == 1 else "s"}')
    text(X[4], X[5], y, h, 'Total')
    text(X[5], X[6], y, h, _inr(total_value))
    text(X[6], X[7], y, h, str(total_cases))

    watermark()
    c.save()
    return buf.getvalue()


def _filename(number, route_name):
    safe = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in route_name).strip('_')[:40] or 'route'
    return f"supply_sheet_{number}_{safe}.pdf"


def preview(company_ids, route_id, potential_order_ids, cases, user_name=''):
    """(filename, PDF) of the sheet as it would be made, marked PREVIEW. Changes nothing;
    its id is the next SS number, which the download takes unless another sheet is made
    first."""
    route, rows = _selected(company_ids, route_id, potential_order_ids)
    got = mysql_manager.execute_query(
        "SELECT counter FROM supply_sheet_counter WHERE warehouse_id = %s",
        (rows[0]['warehouse_id'],)) or []
    number = f"SS-{(got[0]['counter'] if got else 0) + 1:03d}"
    return (_filename('preview', route['name']),
            _pdf(route['name'], rows, _cases_for(rows, cases), number, user_name, preview=True))


def make(company_ids, route_id, potential_order_ids, cases, user_id, user_name=''):
    """Number the sheet, record its invoices, mark their orders dispatched; return
    (filename, PDF, sheet_number). Nothing changes if any invoice was taken meanwhile."""
    from api.modules.fulfillment.order.models import OrderState

    route, rows = _selected(company_ids, route_id, potential_order_ids)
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
            raise SheetError('Some of these invoices were dispatched by someone else just now '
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
                    ack_date, cases, created_by, created_at, route_id, route_name)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(number, r['potential_order_id'], r['invoice_number'], r['original_order_id'],
              r['company_id'], wh, r['invoice_value'], r['invoice_date'], r['irn_number'],
              r['ack_number'] or '', r['ack_date'], cases[r['potential_order_id']], user_id, now,
              route['route_id'], route['name'][:100])
             for r in rows])

    logger.info('Route supply sheet made; orders dispatched', extra={
        'supply_sheet': number, 'route_id': route['route_id'], 'potential_order_ids': ids,
        'user_id': user_id})
    return (_filename(number, route['name']),
            _pdf(route['name'], rows, cases, number, user_name, sheet_date=now_local().date()), number)

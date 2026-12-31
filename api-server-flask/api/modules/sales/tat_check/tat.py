# -*- encoding: utf-8 -*-
"""The TAT rules, as pure functions — no database, so they are testable on their own.

A SKU's quantity sits in up to three places, and each place has its own answer:

  In stock     current stock in the latest Inventory Report           -> 'In stock'
  In transit   dispatched by the supplier, GRN not yet approved       -> expected date of
                                                                          arrival: dispatch
                                                                          (billing) date + 5 days
  In PO        on a supplier PO, not yet dispatched (Open Dlv Qty), and -> 'In PO'
               on a DMS primary order not yet on the PENDING sheet
               (not_yet_booked: no PENDING line and no GRN carries its order id)
               less what the DISPATCH sheet shows sent for it (not_dispatched)

The SKU's overall status is the nearest place that has any quantity.
"""

import re
from collections import defaultdict
from datetime import timedelta

TRANSIT_DAYS = 5

STATUS_IN_STOCK = 'In stock'
STATUS_IN_TRANSIT = 'In transit'
STATUS_IN_PO = 'In PO'
STATUS_NONE = 'Not available'

# DMS primary orders still waiting on the supplier, as the Order vs Fulfilment report and
# Order Fulfilment (sales/order_fulfilment/rules.py) count them.
OPEN_ORDER_STATES = ('placed', 'accepted', 'partialfulfilled')


def in_transit(dispatch_lines, approved_grn_lines):
    """Dispatch lines still on the road, each with the quantity not yet received.

    A dispatch line (billing document x SKU) is received by the GRN lines approved
    against the same billing document and SKU. Quantities are netted rather than matched
    by existence, because the DMS can split one invoice into several GRNs (one per DMS
    order) that are approved on different days.
    """
    received = defaultdict(float)
    for g in approved_grn_lines:
        received[(g['billing_doc'], g['sku_code'])] += float(g['qty_uploaded'] or 0)
    out = []
    for d in dispatch_lines:
        key = (d['billing_doc'], d['sku_code'])
        qty = float(d['qty'] or 0)
        taken = min(qty, received[key])
        received[key] -= taken
        if qty - taken > 0:
            out.append({**d, 'qty': qty - taken, 'eta': expected_arrival(d.get('billing_date'))})
    return out


def order_id_of_po(po_number):
    """The DMS order id in the supplier's PO Number: 'Bizom_16466' -> '16466' (also
    'Bizom_17244-'). '' for a PO raised outside the DMS ('e-promotional-25.08.26')."""
    m = re.match(r'\s*bizom[\s_-]*(\d+)', str(po_number or ''), re.IGNORECASE)
    return m.group(1) if m else ''


def order_id_of_bill(bill_no):
    """The DMS order id a GRN's Bill_No carries after the billing document:
    '126023937_16466' -> '16466'. '' when there is none."""
    parts = str(bill_no or '').split('_', 1)
    return parts[1].strip() if len(parts) == 2 and parts[1].strip().isdigit() else ''


def dms_po_number(order_id):
    """How the supplier's PENDING sheet names a DMS order: '21285' -> 'Bizom_21285'."""
    return f'Bizom_{order_id}'


def not_yet_booked(order_lines, pending_po_numbers, grn_bill_nos):
    """DMS primary order lines not yet on the supplier's PENDING sheet, each with the
    quantity still to come (`qty`) — counted In PO alongside the PENDING lines.

    An order counts once its id is on neither a PENDING line (the supplier booked it: the
    PENDING sheet takes over) nor a GRN (it was billed and received). Whole orders, not
    lines: a SKU the supplier dropped from a booked order is not counted here. Only open
    states count (OPEN_ORDER_STATES); quantities already fulfilled in the DMS are netted.
    """
    booked = {order_id_of_po(p) for p in pending_po_numbers} | {order_id_of_bill(b) for b in grn_bill_nos}
    booked.discard('')
    out = []
    for o in order_lines:
        if str(o['order_state']).lower() not in OPEN_ORDER_STATES or str(o['order_id']) in booked:
            continue
        qty = float(o['order_qty'] or 0) - float(o['fulfilled_qty'] or 0)
        if qty > 0:
            out.append({**o, 'qty': qty})
    return out


def grn_tied_docs(grn_rows):
    """Billing documents a GRN ties to a DMS order: Bill_No '126027415_21563' -> 126027415.
    Their dispatch lines are that order's, so not_dispatched leaves them alone."""
    return {str(g['billing_doc']) for g in grn_rows if order_id_of_bill(g.get('bill_no'))}


def not_dispatched(unbooked, dispatch_lines, tied_docs, pending_lines, booked_lines, sheet_start=None):
    """The not-yet-booked DMS order lines (not_yet_booked) less what the supplier has
    already dispatched for them, each with `qty` reduced; lines fully dispatched drop out.

    The supplier can dispatch a DMS order without ever putting it on the PENDING sheet
    (order 23364: on no PENDING line, its GRNs without the order id), and the DISPATCH
    sheet names no order. So a SKU's dispatches are shared out, oldest order first, among
    everything that may have taken them, each order taking only dispatches dated on or
    after its order date:
      - a PENDING line takes what it shows delivered (Delivered Quantity);
      - a DMS order booked on the PENDING sheet takes, for a SKU it has no PENDING line
        for, its open quantity (that SKU was delivered, or dropped, off the sheet);
      - a not-yet-booked DMS order takes up to its quantity — what it gets is dispatched,
        and only the rest stays In PO.
    Dispatches a GRN ties to an order (tied_docs) are that order's and are not shared.
    An order dated before the sheet's first dispatch takes nothing: what it was sent may
    be older than the sheet. sheet_start is the sheet's first dispatch date, over every SKU
    (the lines given may be one SKU's); None = the first of the lines given. One party per company (the DISPATCH sheet's Bill-to Party is
    the distributor), so dispatches are not matched by party.
    """
    pool = defaultdict(list)                    # SKU -> [[date, qty left]], oldest first
    for d in sorted((d for d in dispatch_lines if d.get('billing_date') and str(d['billing_doc']) not in tied_docs),
                    key=lambda d: (d['billing_date'], str(d['billing_doc']))):
        pool[d['sku_code']].append([d['billing_date'], float(d['qty'] or 0)])
    first = sheet_start or min((d['billing_date'] for d in dispatch_lines if d.get('billing_date')), default=None)

    claims = []                                  # (date, tiebreak, sku, qty, index in unbooked or None)
    for p in pending_lines:
        if float(p.get('delivered_qty') or 0) > 0:
            claims.append((p.get('order_date'), str(p.get('po_number')), p['sku_code'], float(p['delivered_qty']), None))
    on_pending = {(order_id_of_po(p.get('po_number')), p['sku_code']) for p in pending_lines}
    for o in booked_lines:
        if (str(o['order_id']), o['sku_code']) not in on_pending:
            claims.append((o.get('order_date'), str(o['order_id']), o['sku_code'],
                           float(o['order_qty'] or 0) - float(o['fulfilled_qty'] or 0), None))
    for i, o in enumerate(unbooked):
        claims.append((o.get('order_date'), str(o['order_id']), o['sku_code'], float(o['qty']), i))

    got = defaultdict(float)
    for when, _, sku, want, i in sorted((c for c in claims if c[0] and first and c[0] >= first and c[3] > 0),
                                        key=lambda c: (c[0], c[1], c[4] is not None)):
        for lot in pool.get(sku, []):
            if want <= 0:
                break
            if lot[0] < when or lot[1] <= 0:
                continue
            take = min(want, lot[1])
            lot[1] -= take
            want -= take
            if i is not None:
                got[i] += take
    out = []
    for i, o in enumerate(unbooked):
        left = round(float(o['qty']) - got[i], 3)
        if left > 0:
            out.append({**o, 'qty': left})
    return out


def expected_arrival(dispatch_date):
    """Expected date of arrival: TRANSIT_DAYS after the supplier's dispatch (billing) date."""
    return dispatch_date + timedelta(days=TRANSIT_DAYS) if dispatch_date else None


def summarize(stock_qty, transit_lines, po_qty):
    """The three buckets and the SKU's overall status.

    The in-transit bucket carries the expected arrival of its earliest and latest lines
    (`eta`, `eta_last`) — one SKU can be on several invoices dispatched on different days.
    """
    transit_qty = sum(float(t['qty']) for t in transit_lines)
    etas = sorted(t['eta'] for t in transit_lines if t.get('eta'))
    buckets = [
        {'key': 'stock', 'label': 'In stock', 'qty': stock_qty, 'status': STATUS_IN_STOCK},
        {'key': 'transit', 'label': 'In transit', 'qty': transit_qty, 'status': STATUS_IN_TRANSIT,
         'eta': etas[0] if etas else None, 'eta_last': etas[-1] if etas else None},
        {'key': 'po', 'label': 'In PO', 'qty': po_qty, 'status': STATUS_IN_PO},
    ]
    nearest = next((b for b in buckets if b['qty'] > 0), None)
    return {'status': nearest['status'] if nearest else STATUS_NONE,
            'eta': nearest.get('eta') if nearest else None,
            'buckets': buckets}


NOT_IN_MASTER = 'Not in SKU master'

# Where this report shows a SKU when it is not where the SKU master files it, as
# (code prefix, master category, category shown). The DMS files the ESmart digital locks
# (ESDL...) under Furniture Locks; they are reported with the digital door locks
# (DHDDL...) under Window, D&G Hardware. Only this report — the SKU master is not changed.
CATEGORY_OVERRIDES = [
    ('ESDL', 'FG-Furniture Locks', 'FG-Window, D&G Hard'),
]


def report_category(sku_code, master_category):
    code = str(sku_code).upper()
    for prefix, frm, to in CATEGORY_OVERRIDES:
        if code.startswith(prefix) and master_category == frm:
            return to
    return master_category


def stock_by_category(inventory, master):
    """The Inventory Report per SKU-master category, largest stock first.

    `inventory` is [{sku_code, sku_name, stock_qty}], `master` is {sku_code: {category,
    description}} from the SKU master. Codes are compared without case, as MySQL compares
    them in lookup(). A code is reported under report_category(). A code the master does not know goes under NOT_IN_MASTER — listed
    last, never dropped, so the category totals always add up to the whole report.

    Per category: `skus` (codes in the report), `skus_in_stock` (stock above zero),
    `stock` (units) and `items` — each in-stock code with its description and qty, A to Z.
    The description is the master's, else the name the Inventory Report gives.
    """
    by_code = {str(c).upper(): m for c, m in master.items()}
    out = defaultdict(lambda: {'skus': 0, 'skus_in_stock': 0, 'stock': 0.0, 'items': []})
    for r in inventory:
        m = by_code.get(str(r['sku_code']).upper()) or {}
        qty = float(r['stock_qty'] or 0)
        c = out[report_category(r['sku_code'], m.get('category')) or NOT_IN_MASTER]
        c['skus'] += 1
        c['stock'] += qty
        if qty > 0:
            c['skus_in_stock'] += 1
            c['items'].append({'sku_code': r['sku_code'],
                               'description': m.get('description') or r.get('sku_name') or '',
                               'qty': round(qty, 3)})
    rows = []
    for k, v in out.items():
        v['items'].sort(key=lambda i: str(i['sku_code']).upper())
        rows.append({'category': k, **v, 'stock': round(v['stock'], 3)})
    rows.sort(key=lambda r: (r['category'] == NOT_IN_MASTER, -r['stock'], r['category']))
    return rows

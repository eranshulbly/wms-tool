# -*- encoding: utf-8 -*-
"""Order Fulfilment (Ebco, Order Tracking): which open DMS orders today's stock can fill.

The rules, as agreed:
  1. An order is open while DMS has it placed, accepted or part-fulfilled. Each of its
     lines still needs what was ordered less what was fulfilled; a line needing nothing
     is done.
  2. Stock is the DMS Inventory Report (TAT Check's upload): Units, in pieces, per SKU
     code. The order report's quantities are in pieces too.
  3. Only an order MARKED to fulfil on the page takes stock: the marked orders, in the
     order they were marked, each line what was marked for it (what the stock gave it when
     it was marked), or less if the stock has less now. It is MARKED. The mark ends when
     DMS shows the order billed (service.py).
  4. Every other open order is checked against the stock the marked orders leave, and
     takes none of it — so two orders may both be FULL on the same stock until one is
     marked. An order every line of which that stock covers is FULL; one some of whose
     lines it covers, in part or whole, is PARTIAL (each line gets what there is, up to
     its need); one none of whose lines it covers at all is NONE.
  5. An order put ON HOLD on the page is HELD and gets nothing. It stays held until
     released.

Nothing here reads the database."""

FULL = 'full'
PARTIAL = 'partial'
NONE = 'none'
HELD = 'held'
MARKED = 'marked'

OPEN_STATES = ('placed', 'accepted', 'partialfulfilled')


def _code(c):
    return (c or '').strip().upper()


def _order_key(o):
    oid = o['order_id']
    return (o['order_date'], (0, int(oid)) if str(oid).isdigit() else (1, str(oid)))


def open_orders(lines):
    """{order_id: order} from order lines (ds_order_line rows): each open order with the
    lines it still needs, in pieces, and their value still to bill (with GST)."""
    orders = {}
    for l in lines:
        if l['order_state'] not in OPEN_STATES:
            continue
        qty = float(l['order_qty'] or 0)
        need = round(qty - float(l['fulfilled_qty'] or 0), 3)
        if need <= 0:
            continue
        o = orders.setdefault(l['order_id'], {
            'order_id': l['order_id'], 'order_date': l['order_date'], 'order_state': l['order_state'],
            'outlet_id': l['outlet_id'], 'outlet_name': l['outlet_name'], 'district': l['district'],
            'lines': []})
        amount = float(l['order_amount'] or 0)
        o['lines'].append({'sku_code': l['sku_code'], 'sku_name': l['sku_name'] or '', 'need': need,
                           'value': round(amount * need / qty, 2) if qty else 0.0})
    return orders


def allocate(orders, stock, held=(), marked=None):
    """Each order with its status and, per line, `fill` (what the stock gives it) and
    `short`; and the stock the marked orders leave (rules 3 and 4). `stock` {sku code:
    pieces}; `held` the order ids on hold, which get nothing; `marked` the orders marked to fulfil, in the order they were
    marked: [(order id, {sku code: pieces marked})], which take their stock first."""
    held = {str(h) for h in held}
    left = {}
    for c, q in stock.items():
        left[_code(c)] = left.get(_code(c), 0.0) + float(q or 0)
    ordered = sorted(orders.values(), key=_order_key)
    by_id = {str(o['order_id']): o for o in ordered}
    for oid, qty in (marked or []):
        o = by_id.get(str(oid))
        if o is None or o.get('status'):
            continue
        qty = {_code(c): float(q or 0) for c, q in (qty or {}).items()}
        o['status'] = MARKED
        for l in o['lines']:
            c = _code(l['sku_code'])
            have = max(0.0, left.get(c, 0.0))
            l['fill'] = min(have, l['need'], qty.get(c, 0.0))
            l['short'] = round(l['need'] - l['fill'], 3)
            left[c] = have - l['fill']
    for o in ordered:
        if o.get('status') == MARKED:
            continue
        if str(o['order_id']) in held:
            o['status'] = HELD
            for l in o['lines']:
                l['fill'], l['short'] = 0.0, l['need']
            continue
        # checked against what the marked orders leave, taking none of it
        for l in o['lines']:
            l['fill'] = min(max(0.0, left.get(_code(l['sku_code']), 0.0)), l['need'])
            l['short'] = round(l['need'] - l['fill'], 3)
        o['status'] = (FULL if all(l['short'] <= 0 for l in o['lines'])
                       else PARTIAL if any(l['fill'] > 0 for l in o['lines']) else NONE)
    for o in ordered:
        o['value'] = round(sum(l['value'] for l in o['lines']), 2)
        o['fill_value'] = round(sum(l['value'] * l['fill'] / l['need'] for l in o['lines']), 2)
        o['lines_full'] = sum(1 for l in o['lines'] if l['short'] == 0)
    return ordered, left

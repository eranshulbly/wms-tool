# -*- encoding: utf-8 -*-
"""The DMS Order vs Fulfilment report (Bizom): one row per order line — an order's SKU —
with the order's state and what was ordered and fulfilled of it (Ebco).

Kept per line: the outlet (dealer), the order and its date and state, the product (SKU
code, name, category) and the quantity ordered and fulfilled, the Order and Fulfilled
amounts as DMS gives them (with GST), and what was billed before GST
(Amount_Without_GST) and when (Fulfilled_Date). Nothing is worked out of the unit price."""

from api.modules.sales.beat_outstanding.parser import ParseError, _date, _require, _s, _table

LABEL = 'DMS Order vs Fulfilment report'

# The columns the page needs; the others are kept when present.
REQUIRED = ['outletid', 'Outlet Name', 'OrderId', 'Order_Date', 'Order_State', 'SKUID',
            'Order Amount', 'Fulfilled Amount', 'Amount_Without_GST', 'Fulfilled_Date']

# Order_State as DMS writes it -> as the page shows it, in the order an order moves.
STATES = {
    'placed': 'Placed',
    'accepted': 'Accepted',
    'partialfulfilled': 'Partly fulfilled',
    'fulfilled': 'Fulfilled',
    'rejected': 'Rejected',
}


def _num(v):
    s = _s(v).replace(',', '')
    if not s:
        return 0.0
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def parse(data, filename):
    """(lines, warnings, (first order date, last order date)). Refuses a file that is not
    this report, or has no order line. A line with no order date or an amount that is
    not a number is skipped with a warning; the same order line twice keeps the last."""
    header, rows = _table(data, filename)
    _require(header, REQUIRED, LABEL)
    lines, warnings = {}, []
    for n, r in enumerate(rows, start=2):
        order_id, sku_id = _s(r.get('OrderId')), _s(r.get('SKUID'))
        order_date = _date(r.get('Order_Date'))
        ordered, fulfilled = _num(r.get('Order Amount')), _num(r.get('Fulfilled Amount'))
        ex_gst, gst = _num(r.get('Amount_Without_GST')), _num(r.get('GST'))
        qty, fqty = _num(r.get('Order_Quantity')), _num(r.get('Fulfilled_Quantity'))
        if not order_id or not order_date or None in (ordered, fulfilled, ex_gst, gst, qty, fqty):
            warnings.append(f'Row {n}: no order id / order date, or an amount that is not a number — skipped.')
            continue
        state = _s(r.get('Order_State')).lower()
        if state not in STATES:
            warnings.append(f'Row {n}: order {order_id} has state "{_s(r.get("Order_State"))}", not one this '
                            'page knows — kept under that name.')
        key = (order_id, sku_id)
        if key in lines:
            warnings.append(f'Row {n}: order {order_id}, SKU {sku_id} is in the file twice — the last row kept.')
        lines[key] = {
            'order_id': order_id[:32], 'sku_id': sku_id[:32],
            'order_date': order_date, 'order_state': state[:32],
            'outlet_id': _s(r.get('outletid'))[:32],
            'outlet_name': _s(r.get('Outlet Name'))[:255],
            'district': _s(r.get('District'))[:128],
            'beat': _s(r.get('Beat'))[:255],
            'employee': _s(r.get('Employee Name'))[:255],
            'sku_code': _s(r.get('Sku_Code'))[:64],
            'category': _s(r.get('Category'))[:128],
            'sku_name': _s(r.get('SKU'))[:255],
            'order_qty': qty, 'fulfilled_qty': fqty,
            'order_amount': ordered, 'fulfilled_amount': fulfilled,
            # what was billed, before GST, and when (the scheme counts these)
            'fulfilled_ex_gst': ex_gst, 'gst_pct': gst,
            'fulfilled_date': _date(r.get('Fulfilled_Date')),
            'bill_no': _s(r.get('Bill No'))[:64],
        }
    if not lines:
        raise ParseError(f'No order line in this file — nothing was changed.')
    out = list(lines.values())
    dates = [l['order_date'] for l in out]
    return out, warnings, (min(dates), max(dates))

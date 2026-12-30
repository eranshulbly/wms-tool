# -*- encoding: utf-8 -*-
"""Our cost of what was sold, oldest stock first (FIFO) — pure rules, no database.

Stock comes in on GRNs (DMS GRN Approved Status Report, TAT Check): each GRN line is a lot
of a product — its approved quantity at its value per unit. The report's value includes
GST (it is Ebco's Net Amount × (1 + GST)), so the GST is taken off at the product's rate
in the SKU master (else 18%). A lot is in stock from its GRN's Uploaded_Date (the day the
stock was taken in; else its Approved_Date). A GRN not approved yet is not stock.

Sales (invoiced order lines, Order vs Fulfilment) are costed in the order they were
invoiced: each unit uses up the oldest lot of its product in stock on that day that is
not used up yet. A unit no lot covers — stock from before the GRNs uploaded, or a product
never on a GRN — is costed at the fallback: the latest Ebco invoice rate in PO Check, else
the standard price (MRP less PO Builder's base and standard discounts). Without either it
has no cost.

The report's quantities are not always what was billed: DMS adds a bill and its duplicate
together, and some lines carry more than the invoice does. So where the GST report has the
invoice, a line uses up only its share of what the invoice billed — its units × the
invoice's taxable value ÷ the value of its order lines, when the lines come to more — and
a line whose bill was cancelled uses up nothing.

Freight: what we pay to bring the stock in (FREIGHT_PCT of its cost) is part of its cost,
so every unit's cost — GRN lot or fallback — is taken with it added.

An approved return puts its units back into stock on its return date, as a lot at what
they cost when sold (the order line billed on that bill for that product; else the
fallback).
"""

from collections import defaultdict
from datetime import date

DEFAULT_GST = 18.0
FREIGHT_PCT = 3.0       # freight we pay on purchases, % of their cost
APPROVED = 'approved'


def _key(v):
    return str(v or '').strip().upper()


def lots(grn_rows, rates):
    """{SKU: [[in stock from, units left, cost per unit before GST], ...]} oldest first.

    grn_rows  tat_grn rows: sku_code, qty_approved, stock_value, uploaded_date,
              approved_date, bill_no
    rates     {SKU: GST %}
    """
    out = defaultdict(list)
    for g in grn_rows:
        qty, value = float(g.get('qty_approved') or 0), g.get('stock_value')
        if qty <= 0 or value is None or float(value) <= 0 or not g.get('approved_date'):
            continue
        sku = _key(g['sku_code'])
        gst = float(rates.get(sku) or DEFAULT_GST)
        on = g.get('uploaded_date') or g['approved_date']
        out[sku].append((on, str(g.get('bill_no') or ''), qty, float(value) / qty / (1 + gst / 100)))
    return defaultdict(list, {sku: [[on, qty, unit] for on, _b, qty, unit in sorted(rows, key=lambda r: r[:2])]
                              for sku, rows in out.items()})


def billed_share(lines, invoices):
    """{bill: share of its order lines' units the invoice billed}: 0 for a cancelled bill,
    taxable value ÷ the lines' value (at most 1) for an active one. Bills not in the GST
    report are not in it (all their units count)."""
    status = {}
    for i in invoices:
        b = _key(i.get('bill_no'))
        if b:
            active = str(i.get('status') or '').lower() == 'active'
            status[b] = max(status.get(b, -1.0), float(i.get('taxable_value') or 0) if active else -1.0)
    value = defaultdict(float)
    for l in lines:
        b = _key(l.get('bill_no'))
        if b in status and l.get('fulfilled_date'):
            value[b] += float(l.get('fulfilled_ex_gst') or 0)
    return {b: (0.0 if v < 0 else (min(1.0, v / value[b]) if value[b] > 0 else 1.0)) for b, v in status.items()}


GST_ORDER = 'gst:'      # a GST Report line stands in for an order line: order id 'gst:<bill>'


def gst_report_lines(rows):
    """The GST Report's lines (ds_invoice_line: bill_no, bill_date, sku_code, qty,
    taxable_value) as cost_lines takes sales: one per bill and product, order id
    'gst:<bill>', SKU id its code, sold on its bill date."""
    out = []
    for r in rows:
        bill, sku = _key(r.get('bill_no')), _key(r.get('sku_code'))
        if not bill or not sku:
            continue
        out.append({'order_id': GST_ORDER + bill, 'sku_id': sku, 'sku_code': sku, 'bill_no': bill,
                    'order_date': r['bill_date'], 'fulfilled_date': r['bill_date'],
                    'fulfilled_qty': float(r.get('qty') or 0),
                    'fulfilled_ex_gst': float(r.get('taxable_value') or 0)})
    return out


def _insert(q, lot):
    i = len(q)
    while i and q[i - 1][0] > lot[0]:
        i -= 1
    q.insert(i, lot)


def cost_lines(lines, grn_rows, rates, fallback, invoices=(), returns=(), freight_pct=0.0):
    """Our costs, for Margin:

      {(order id, SKU id): (cost of all the line's invoiced units, {source: units})}
      {('return', return line id): (cost per returned unit, source)}

    The first is the cost of the line's units at the rate of those it used up (a line
    using up half its units — billed_share — costs the other half at the same rate).
    Sources: 'grn' | 'invoice' | 'standard' | 'none' (no cost).

    lines     ds_order_line rows: order_id, sku_id, sku_code, fulfilled_qty, fulfilled_ex_gst,
              fulfilled_date, bill_no, order_date
    fallback  {SKU: (cost per unit, 'invoice' | 'standard')}
    invoices  ds_invoice rows: bill_no, status, taxable_value
    returns   ds_return_line rows: line_id, return_date, return_state, return_qty, bill_no,
              sku_code
    freight_pct  added to every unit's cost (GRN lot and fallback) — FREIGHT_PCT for Margin
    """
    stock = lots(grn_rows, rates)
    up = 1 + float(freight_pct or 0) / 100
    if up != 1:
        for q in stock.values():
            for lot in q:
                lot[2] *= up
        fallback = {sku: (c * up, src) for sku, (c, src) in fallback.items()}
    share = billed_share(lines, invoices)
    line_of = {}                                       # (bill, SKU) -> latest order line key
    events = []
    for l in lines:
        key = (str(l.get('order_id')), str(l.get('sku_id')))
        bill, sku = _key(l.get('bill_no')), _key(l.get('sku_code'))
        if bill and sku:
            at = (l.get('order_date') or date.min, key)
            if at >= line_of.get((bill, sku), (date.min, ('', ''))):
                line_of[(bill, sku)] = at
        on = l.get('fulfilled_date')
        if isinstance(on, date) and float(l.get('fulfilled_qty') or 0) > 0:
            events.append((on, 0, str(l.get('bill_no') or ''), key, l))
    for r in returns:
        on = r.get('return_date')
        if (isinstance(on, date) and str(r.get('return_state') or '').lower() == APPROVED
                and float(r.get('return_qty') or 0) > 0):
            events.append((on, 1, str(r.get('line_id') or ''), ('return', str(r.get('line_id'))), r))
    events.sort(key=lambda e: e[:4])

    out = {}
    for on, kind, _ref, key, row in events:
        sku = _key(row.get('sku_code'))
        fb = fallback.get(sku)
        if kind == 1:                                  # a return: units back into stock
            sold = line_of.get((_key(row.get('bill_no')), sku))
            cost, units = out.get(sold[1], (0.0, {})) if sold else (0.0, {})
            n = sum(units.values())
            if n and not units.get('none'):
                unit = (cost / n, max(units, key=units.get))
            else:
                unit = (fb[0], fb[1]) if fb else None
            if unit:
                out[key] = unit
                _insert(stock[sku], [on, float(row['return_qty']), unit[0]])
            continue
        qty = float(row['fulfilled_qty'])
        part = share.get(_key(row.get('bill_no')), 1.0)
        need = qty * part
        if need <= 1e-9:
            out[key] = (0.0, {'none': qty})
            continue
        cost, units = 0.0, defaultdict(float)
        q = stock.get(sku) or []
        while need > 1e-9 and q and q[0][0] <= on:
            lot = q[0]
            take = min(need, lot[1])
            cost += take * lot[2]
            units['grn'] += take
            lot[1] -= take
            need -= take
            if lot[1] <= 1e-9:
                q.pop(0)
        if need > 1e-9:
            if fb:
                cost += need * fb[0]
                units[fb[1]] += need
            else:
                units['none'] += need
        out[key] = (cost / part, {s: u / part for s, u in units.items()})
    return out

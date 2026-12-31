# -*- encoding: utf-8 -*-
"""Sales Executive Monthly (Analytics, Ebco) — pure rules, no database.

Per sales executive, each dealer's month — or several months, or all, added together —
all values before GST:

  Ordered        orders placed in the month (Order_Date), rejected lines left out, and
                 lines of a Fulfilled order that were not supplied at all (the order is
                 closed, they never will be); the full order value, lines of open orders
                 not yet supplied included, less the approved
                 returns of those orders (whatever month they were returned in). GST is
                 taken off at each product's rate in the SKU master (else the rate its
                 billed lines show in the report, else 5% for a plain dowel and 18% for
                 the rest). A return line finds its order by its Bill No and product.
                 Where that order line was supplied more than ordered (DMS adds up a
                 bill and its duplicate, later reversed by a return), the return first
                 uses up the excess; only the rest of it is taken off Ordered.
                 One whose product is on no order line of that bill was invoiced without
                 an order (DMS lets an invoice carry items no order asked for), so it is
                 not taken off Ordered — only off Net Fulfilled (counted in
                 unlinked_returns).
  Fulfilled      invoiced in the month, pre-GST, whatever month the order was placed in:
                 the Active invoices of the GST Secondary Sales Tax Report (Bill_Date,
                 the taxable value), which has every invoice, those with no order behind
                 them too; cancelled ones are left out. A month with no invoice in that
                 report falls back to the Order vs Fulfilment report (Fulfilled_Date,
                 Amount_Without_GST), which counts only invoiced order lines.
  Returns        approved sale returns dated in the month (Sale_Return_Date), pre-GST
                 (Total_Taxable_Value), whatever month the original invoice was.
  Net Fulfilled  Fulfilled − Returns.
  Margin         Fulfilled − our cost of what was invoiced, less the margin of the returns
                 dated in the months. Each invoice of the GST report is costed by its
                 products. On a day an uploaded DMS GST Report (product-wise) covers, those
                 are the bill's own lines in it, and only those (a bill not in it is
                 uncosted). On other days they are the Order vs Fulfilment lines billed on it
                 (same Bill No). Either way at our
                 cost of their units (dealer_sales/fifo.py: the oldest GRN stock first, else
                 the latest Ebco invoice rate in PO Check, else the standard price; 3% freight
                 added to each). Where
                 those lines come to more than the invoice's taxable value (DMS adds a bill
                 and its duplicate together), they are scaled down to it; where they come to
                 less, the rest of the invoice has no known products and is uncosted, as is
                 an invoice with no order lines and a unit with no cost. A return takes off
                 its value less its units at what they cost when sold. Margin % is the
                 margin over the costed value (uncosted value left out). A month with no
                 GST report costs the Order vs Fulfilment lines themselves.

A dealer is its cleaned name (one dealer can have several DMS outlet ids, as on the Dealer
Slab Tracker). It is placed on the latest beat its order lines carry, else on its beat in
the Outlet Master, and goes to the executive who owns that beat in Executive Beats —
unless one of its outlet ids has been given by hand to another executive (dealer_execs),
who then has it. A dealer on no owned beat goes to Unassigned. A return finds its dealer by outlet id, else
by name.
"""

import calendar
from collections import defaultdict
from datetime import date

from api.modules.sales.beat_outstanding.parser import is_cash
from api.modules.sales.dealer_sales import slab as SL

UNASSIGNED = 'Unassigned'
APPROVED = 'approved'


# A dealer's uncosted value below this (₹) is rounding, not a missing cost.
UNCOSTED_ROUNDING = 1.0


def month_key(d):
    return f'{d.year:04d}-{d.month:02d}'


def month_label(month):
    y, m = (int(x) for x in month.split('-'))
    return f'{calendar.month_name[m]} {y}'


def months_with_data(lines, returns, invoices=()):
    """Every month that has an order, an invoice or a return, newest first."""
    out = {month_key(i['bill_date']) for i in invoices}
    for l in lines:
        out.add(month_key(l['order_date']))
        if l.get('fulfilled_date'):
            out.add(month_key(l['fulfilled_date']))
    for r in returns:
        out.add(month_key(r['return_date']))
    return sorted(out, reverse=True)


def _in(d, months):
    return bool(d) and month_key(d) in months


def months_between(start, end):
    """['2026-11', '2026-12'] — every month from `start` to `end` (dates), oldest first."""
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f'{y:04d}-{m:02d}')
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def month_span(month):
    """(first day, last day) of '2026-12'."""
    y, m = (int(x) for x in month.split('-'))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def day_label(d):
    return f'{d.day} {calendar.month_abbr[d.month]} {d.year}'


def span_label(start, end):
    """'3 to 18 Dec 2026'; '28 Nov to 18 Dec 2026'; '28 Dec 2026 to 5 Jan 2027'; one day: '18 Dec 2026'."""
    if start == end:
        return day_label(start)
    if (start.year, start.month) == (end.year, end.month):
        return f'{start.day} to {day_label(end)}'
    if start.year == end.year:
        return f'{start.day} {calendar.month_abbr[start.month]} to {day_label(end)}'
    return f'{day_label(start)} to {day_label(end)}'


def period_label(months):
    """'December 2026'; 'October to December 2026' (months in a row); 'Oct 2026, Dec 2026'."""
    ms = sorted(months)
    if len(ms) == 1:
        return month_label(ms[0])
    keys = [int(m[:4]) * 12 + int(m[5:]) for m in ms]
    if keys == list(range(keys[0], keys[0] + len(keys))):
        first, last = month_label(ms[0]), month_label(ms[-1])
        if ms[0][:4] == ms[-1][:4]:
            first = first.split()[0]
        return f'{first} to {last}'
    return ', '.join(f"{calendar.month_abbr[int(m[5:])]} {m[:4]}" for m in ms)


FULFILLED = 'fulfilled'
CLOSED = 'orderclosed'          # closed in DMS before all of it was supplied
DONE = (FULFILLED, CLOSED)      # no more will be supplied on these orders


def _left_out(line):
    """Not in Ordered: a rejected line, or one of a Fulfilled or Closed order with nothing
    supplied (it never will be)."""
    state = str(line.get('order_state') or '').lower()
    return state == SL.REJECTED or (state in DONE and not float(line.get('fulfilled_qty') or 0)
                                    and not float(line.get('fulfilled_amount') or 0))


def _rate_factor(line, rates, factors):
    """(1 + GST) for the line's product: SKU master rate, else slab.gst_factor."""
    pct = rates.get(str(line.get('sku_code') or '').strip().upper())
    if pct:
        return 1 + float(pct) / 100
    return SL.gst_factor(line, factors)[0]


def _cost_into(into, cost_from, value, parts):
    """Margin, costed and uncosted of `value` (an invoice's, or a line's own) from the order
    lines billed on it, parts [(their value, their cost, {source: units})]: scaled down to
    value when they come to more; when to less, the rest of value is uncosted."""
    total = sum(p[0] for p in parts)
    scale = min(1.0, value / total) if total > 0 else 1.0
    rest = value - total * scale
    if rest > 0.005:
        into['uncosted'] += rest
        cost_from['none'] += rest
    for ex, cost, units in parts:
        n = sum(units.values()) or 1.0
        known = ex * (1 - units.get('none', 0) / n) * scale
        into['margin'] += known - cost * scale
        into['costed'] += known
        into['uncosted'] += ex * scale - known
        for src, u in units.items():
            cost_from[src] += ex * scale * u / n


def build(lines, returns, exec_beats, outlet_beats, rates, months, costs=None, dealer_execs=None, invoices=None,
          span=None, invoice_parts=None, covered=None):
    """The report for `months` (['2026-11', '2026-12'], or one), added together — or, with
    `span` (first day, last day), for those days only (`months` is then ignored).

    lines    ds_order_line rows: order_id, order_date, order_state, outlet_id, outlet_name,
             beat, sku_id, sku_code, sku_name, order_amount, fulfilled_amount,
             fulfilled_ex_gst, fulfilled_date — all of them (the beat is the latest one)
    returns  ds_return_line rows: outlet_id, outlet_name, return_date, return_state,
             taxable_value, bill_no, sku_code
    exec_beats   [{se_name, beat_name}] (Executive Beats)
    outlet_beats {outlet_id: beat_name} (Outlet Master)
    rates        {SKU CODE: GST %} (SKU master)
    costs        {(order id, SKU id): (cost of the line's invoiced units, {source: units}),
                  ('return', return line id): (cost per returned unit, source)}
                 — fifo.cost_lines, for Margin
    dealer_execs {outlet_id: se_name} — dealers given by hand to another executive
    invoices     ds_invoice rows (GST report): bill_no, bill_date, outlet_id, outlet_name,
                 status, taxable_value — Fulfilled in every month they cover
    invoice_parts {BILL: [(taxable value, cost, {source: units})]} — the GST Report's
                 lines of each bill, costed (service._line_costs): Margin costs a bill
                 from these
    covered      covered(day): True on a day a GST Report covers — a bill that day with
                 no GST Report lines is uncosted (its order lines are not used)
    """
    invoices = invoices or []
    gst_months = {month_key(i['bill_date']) for i in invoices}
    costs = costs or {}
    dealer_execs = dealer_execs or {}
    if span:
        months = months_between(*span)
    months = sorted(set([months] if isinstance(months, str) else months))

    def inside(d):
        if not d:
            return False
        return span[0] <= d <= span[1] if span else month_key(d) in months
    factors = SL.gst_factors(lines)
    owners, clashes = SL.beat_owners(exec_beats)

    name_of, ids_of = {}, defaultdict(set)
    beat, seen_at = {}, {}
    vals = defaultdict(lambda: {'ordered': 0.0, 'fulfilled': 0.0, 'returns': 0.0, 'margin': 0.0,
                                'costed': 0.0, 'uncosted': 0.0, 'ordered_returns': 0.0})
    order_of_bill_sku = {}                         # (bill, SKU) -> (order date, order id, SKU id)
    excess = defaultdict(float)                    # (order id, SKU id) -> units supplied over the order
    cost_from = defaultdict(float)                # 'grn' / 'invoice' / 'standard' / 'none' -> fulfilled value
    on_bill = defaultdict(list)                    # bill -> [(fulfilled ex GST, cost, {source: units})]
    orders_to = fulfilled_to = returns_to = None
    for l in lines:
        name = SL.clean_name(l['outlet_name'])
        if not name:
            continue
        oid = str(l.get('outlet_id') or '').strip()
        if oid:
            name_of.setdefault(oid, name)
            ids_of[name].add(oid)
        b = ' '.join(str(l.get('beat') or '').split())
        at = (l['order_date'], SL._order_no(l['order_id']))
        if b and at >= seen_at.get(name, (date.min, -1)):
            seen_at[name], beat[name] = at, SL.clean_beat(b)
        bill = str(l.get('bill_no') or '').strip().upper()
        sku = str(l.get('sku_code') or '').strip().upper()
        line_key = (str(l.get('order_id')), str(l.get('sku_id')))
        if bill and sku:
            k = (bill, sku)
            at_line = (l['order_date'], *line_key)
            order_of_bill_sku[k] = max(order_of_bill_sku.get(k, at_line), at_line)
        over = (float(l.get('fulfilled_qty') or 0) - float(l['order_qty'])) if l.get('order_qty') else 0
        if over > 0:
            excess[line_key] = over
        if inside(l['order_date']):
            orders_to = max(orders_to or l['order_date'], l['order_date'])
            if not _left_out(l):
                vals[name]['ordered'] += float(l.get('order_amount') or 0) / _rate_factor(l, rates, factors)
        ex = float(l.get('fulfilled_ex_gst') or 0)
        cost = costs.get(line_key)
        if bill and l.get('fulfilled_date') and ex:
            on_bill[bill].append((ex, *(cost or (0.0, {'none': 1.0}))))
        if inside(l.get('fulfilled_date')) and month_key(l['fulfilled_date']) not in gst_months:
            fulfilled_to = max(fulfilled_to or l['fulfilled_date'], l['fulfilled_date'])
            vals[name]['fulfilled'] += ex
            if ex:
                _cost_into(vals[name], cost_from, ex, [(ex, *(cost or (0.0, {'none': 1.0})))])
    for i in invoices:
        if str(i.get('status') or '').lower() != 'active' or not inside(i['bill_date']):
            continue
        oid = str(i.get('outlet_id') or '').strip()
        name = name_of.get(oid) or SL.clean_name(i['outlet_name'])
        if not name:
            continue
        if oid:
            ids_of[name].add(oid)
        fulfilled_to = max(fulfilled_to or i['bill_date'], i['bill_date'])
        v = float(i.get('taxable_value') or 0)
        vals[name]['fulfilled'] += v
        bill = str(i.get('bill_no') or '').strip().upper()
        if invoice_parts and bill in invoice_parts:
            parts = invoice_parts[bill]
        elif covered and covered(i['bill_date']):
            parts = []                                 # on a GST Report day only its lines are used
        else:
            parts = on_bill.get(bill, [])
        _cost_into(vals[name], cost_from, v, parts)
    unlinked = 0.0
    for r in sorted(returns, key=lambda r: (r['return_date'], str(r.get('return_no') or ''), str(r.get('line_id') or ''))):
        if str(r.get('return_state') or '').lower() != APPROVED:
            continue
        oid = str(r.get('outlet_id') or '').strip()
        name = name_of.get(oid) or SL.clean_name(r['outlet_name'])
        if not name:
            continue
        bill = str(r.get('bill_no') or '').strip().upper()
        sku = str(r.get('sku_code') or '').strip().upper()
        hit = order_of_bill_sku.get((bill, sku)) if bill else None
        ordered_on = hit[0] if hit else None
        v = float(r.get('taxable_value') or 0)
        off_order = v                               # the part of the return taken off Ordered
        if hit and excess.get(hit[1:]):
            qty = float(r.get('return_qty') or 0)
            used = min(qty, excess[hit[1:]])
            excess[hit[1:]] -= used
            off_order = v * (qty - used) / qty if qty else 0.0
        in_returns, in_orders = inside(r['return_date']), inside(ordered_on)
        if not ordered_on and in_returns:
            unlinked += float(r.get('taxable_value') or 0)
        if not in_returns and not in_orders:
            continue
        if oid:
            ids_of[name].add(oid)
        if in_returns:
            returns_to = max(returns_to or r['return_date'], r['return_date'])
            vals[name]['returns'] += v
            unit = costs.get(('return', str(r.get('line_id'))))
            if unit:
                vals[name]['margin'] -= v - float(r.get('return_qty') or 0) * unit[0]
                vals[name]['costed'] -= v
            else:
                vals[name]['uncosted'] -= v
        if in_orders:
            vals[name]['ordered_returns'] += off_order

    groups = defaultdict(list)
    for name, v in vals.items():
        row = {k: round(x, 2) for k, x in v.items()}
        # Scaling an invoice's lines to its taxable value leaves paise over; under a rupee
        # a dealer is not uncosted, it is rounding (counted as costed).
        if abs(row['uncosted']) < UNCOSTED_ROUNDING:
            row['costed'] = round(row['costed'] + row['uncosted'], 2)
            row['uncosted'] = 0.0
        row['ordered_gross'] = row['ordered']
        row['ordered'] = round(v['ordered'] - v['ordered_returns'], 2)
        row['net'] = round(v['fulfilled'] - v['returns'], 2)
        row['margin_pct'] = round(v['margin'] / v['costed'], 4) if v['costed'] > 0 else None
        if not row['ordered_gross'] and not row['fulfilled'] and not row['returns'] and not row['ordered_returns']:
            continue
        b = beat.get(name) or next((SL.clean_beat(outlet_beats[i]) for i in sorted(ids_of[name])
                                    if outlet_beats.get(i)), '')
        moved = next((dealer_execs[i] for i in sorted(ids_of[name]) if i in dealer_execs), None)
        se = None if is_cash(name) else moved or (owners.get(b.casefold()) if b else None)
        groups[se or UNASSIGNED].append({'dealer': name, 'beat': b, 'moved': bool(moved), **row})

    def total(rows, key):
        return round(sum(r[key] for r in rows), 2)

    def totals(rows):
        t = {k: total(rows, k) for k in ('ordered', 'ordered_gross', 'ordered_returns', 'fulfilled', 'returns',
                                         'net', 'margin', 'costed', 'uncosted')}
        t['margin_pct'] = round(t['margin'] / t['costed'], 4) if t['costed'] > 0 else None
        return t

    sheets = []
    for se in sorted(set(owners.values()) | set(groups), key=lambda s: (s == UNASSIGNED, s.casefold())):
        rows = sorted(groups.get(se, []), key=lambda r: (-r['ordered'], -r['net'], r['dealer']))
        if se == UNASSIGNED and not rows:
            continue
        sheets.append({'name': se, 'unassigned': se == UNASSIGNED, 'dealers': rows, 'count': len(rows),
                       'totals': totals(rows)})

    single = len(months) == 1 and (not span or span == month_span(months[0]))
    if span and not single:
        period = f'{(span[1] - span[0]).days + 1} days'
    elif single:
        y, m = (int(x) for x in months[0].split('-'))
        through = orders_to.day if orders_to else calendar.monthrange(y, m)[1]
        period = f'1 to {through} {calendar.month_abbr[m]}'
    else:
        period = f'{len(months)} months'
    return {
        'month': months[0] if single else None,
        'months': months,
        'single': single,
        'month_label': span_label(*span) if span and not single else period_label(months),
        'period_label': period,
        'from': (span[0] if span else month_span(months[0])[0]).isoformat() if months else None,
        'to': (span[1] if span else month_span(months[-1])[1]).isoformat() if months else None,
        'orders_through': orders_to.isoformat() if orders_to else None,
        'fulfilled_through': fulfilled_to.isoformat() if fulfilled_to else None,
        'returns_through': returns_to.isoformat() if returns_to else None,
        'sheets': sheets,
        'totals': totals([d for s in sheets for d in s['dealers']]),
        'cost_from': {k: round(v, 2) for k, v in cost_from.items()},
        'unlinked_returns': round(unlinked, 2),
        'fulfilled_from': {'gst': [m for m in months if m in gst_months],
                           'orders': [m for m in months if m not in gst_months]},
        'beat_clashes': clashes,
    }

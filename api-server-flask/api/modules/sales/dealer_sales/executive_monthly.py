# -*- encoding: utf-8 -*-
"""Sales Executive Monthly (Analytics, Ebco) — pure rules, no database.

Per sales executive, each dealer's month, all values before GST:

  Ordered        orders placed in the month (Order_Date), rejected lines left out; the
                 full order value, lines not yet supplied included. GST is taken off at
                 each product's rate in the SKU master (else the rate its billed lines
                 show in the report, else 5% for a plain dowel and 18% for the rest).
  Fulfilled      invoiced in the month (Fulfilled_Date), pre-GST (Amount_Without_GST),
                 whatever month the order was placed in.
  Returns        approved sale returns dated in the month (Sale_Return_Date), pre-GST
                 (Total_Taxable_Value), whatever month the original invoice was.
  Net Fulfilled  Fulfilled − Returns.

A dealer is its cleaned name (one dealer can have several DMS outlet ids, as on the Dealer
Slab Tracker). It is placed on the latest beat its order lines carry, else on its beat in
the Outlet Master, and goes to the executive who owns that beat in Executive Beats. A
dealer on no owned beat goes to Unassigned. A return finds its dealer by outlet id, else
by name.
"""

import calendar
from collections import defaultdict
from datetime import date

from api.modules.sales.dealer_sales import slab as SL

UNASSIGNED = 'Unassigned'
APPROVED = 'approved'


def month_key(d):
    return f'{d.year:04d}-{d.month:02d}'


def month_label(month):
    y, m = (int(x) for x in month.split('-'))
    return f'{calendar.month_name[m]} {y}'


def months_with_data(lines, returns):
    """Every month that has an order, an invoice or a return, newest first."""
    out = set()
    for l in lines:
        out.add(month_key(l['order_date']))
        if l.get('fulfilled_date'):
            out.add(month_key(l['fulfilled_date']))
    for r in returns:
        out.add(month_key(r['return_date']))
    return sorted(out, reverse=True)


def _in(d, month):
    return bool(d) and month_key(d) == month


def _rate_factor(line, rates, factors):
    """(1 + GST) for the line's product: SKU master rate, else slab.gst_factor."""
    pct = rates.get(str(line.get('sku_code') or '').strip().upper())
    if pct:
        return 1 + float(pct) / 100
    return SL.gst_factor(line, factors)[0]


def build(lines, returns, exec_beats, outlet_beats, rates, month):
    """The report for `month` ('2026-12').

    lines    ds_order_line rows: order_id, order_date, order_state, outlet_id, outlet_name,
             beat, sku_id, sku_code, sku_name, order_amount, fulfilled_amount,
             fulfilled_ex_gst, fulfilled_date — all of them (the beat is the latest one)
    returns  ds_return_line rows: outlet_id, outlet_name, return_date, return_state,
             taxable_value
    exec_beats   [{se_name, beat_name}] (Executive Beats)
    outlet_beats {outlet_id: beat_name} (Outlet Master)
    rates        {SKU CODE: GST %} (SKU master)
    """
    factors = SL.gst_factors(lines)
    owners, clashes = SL.beat_owners(exec_beats)

    name_of, ids_of = {}, defaultdict(set)
    beat, seen_at = {}, {}
    vals = defaultdict(lambda: {'ordered': 0.0, 'fulfilled': 0.0, 'returns': 0.0})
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
        if _in(l['order_date'], month):
            orders_to = max(orders_to or l['order_date'], l['order_date'])
            if str(l.get('order_state') or '').lower() != SL.REJECTED:
                vals[name]['ordered'] += float(l.get('order_amount') or 0) / _rate_factor(l, rates, factors)
        if _in(l.get('fulfilled_date'), month):
            fulfilled_to = max(fulfilled_to or l['fulfilled_date'], l['fulfilled_date'])
            vals[name]['fulfilled'] += float(l.get('fulfilled_ex_gst') or 0)
    for r in returns:
        if not _in(r['return_date'], month) or str(r.get('return_state') or '').lower() != APPROVED:
            continue
        returns_to = max(returns_to or r['return_date'], r['return_date'])
        oid = str(r.get('outlet_id') or '').strip()
        name = name_of.get(oid) or SL.clean_name(r['outlet_name'])
        if not name:
            continue
        if oid:
            ids_of[name].add(oid)
        vals[name]['returns'] += float(r.get('taxable_value') or 0)

    groups = defaultdict(list)
    for name, v in vals.items():
        row = {k: round(x, 2) for k, x in v.items()}
        row['net'] = round(v['fulfilled'] - v['returns'], 2)
        if not row['ordered'] and not row['fulfilled'] and not row['returns']:
            continue
        b = beat.get(name) or next((SL.clean_beat(outlet_beats[i]) for i in sorted(ids_of[name])
                                    if outlet_beats.get(i)), '')
        se = owners.get(b.casefold()) if b else None
        groups[se or UNASSIGNED].append({'dealer': name, 'beat': b, **row})

    def total(rows, key):
        return round(sum(r[key] for r in rows), 2)

    sheets = []
    for se in sorted(set(owners.values()) | set(groups), key=lambda s: (s == UNASSIGNED, s.casefold())):
        rows = sorted(groups.get(se, []), key=lambda r: (-r['ordered'], -r['net'], r['dealer']))
        if se == UNASSIGNED and not rows:
            continue
        sheets.append({'name': se, 'unassigned': se == UNASSIGNED, 'dealers': rows, 'count': len(rows),
                       'totals': {k: total(rows, k) for k in ('ordered', 'fulfilled', 'returns', 'net')}})

    y, m = (int(x) for x in month.split('-'))
    last_day = calendar.monthrange(y, m)[1]
    through = orders_to.day if orders_to else last_day
    return {
        'month': month,
        'month_label': month_label(month),
        'through_day': through,
        'period_label': f'1 to {through} {calendar.month_abbr[m]}',
        'orders_through': orders_to.isoformat() if orders_to else None,
        'fulfilled_through': fulfilled_to.isoformat() if fulfilled_to else None,
        'returns_through': returns_to.isoformat() if returns_to else None,
        'sheets': sheets,
        'totals': {k: round(sum(s['totals'][k] for s in sheets), 2) for k in ('ordered', 'fulfilled', 'returns', 'net')},
        'beat_clashes': clashes,
    }

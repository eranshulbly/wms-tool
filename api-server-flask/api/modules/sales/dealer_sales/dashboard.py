# -*- encoding: utf-8 -*-
"""Master Dashboard (admin, Ebco) — pure rules, no database.

Puts together one executive_monthly.build() report per month into a dashboard: the totals
of the months chosen, the trend month by month, and per dealer the same
numbers (each dealer with its own month by month; the page adds dealers up per DSR). Every value is the DSR Sale Summary's
for that month, before GST:

  Ordered    orders placed in the month, less the approved returns of those orders
  Fulfilled  invoiced in the month
  Returns    approved sale returns dated in the month
  Net        Fulfilled − Returns
  Margin     Fulfilled − our cost of what was invoiced, less the returns' margin (each
             GST-report invoice costed by its Order vs Fulfilment lines, oldest GRN stock
             first — executive_monthly.py); Margin % is on the costed value only (the rest
             is shown as uncosted)

A dealer is placed with the executive it is under in the latest month it appears in.
"""

from api.modules.sales.dealer_sales import executive_monthly as EM

KEYS = ('ordered', 'fulfilled', 'returns', 'net', 'margin', 'costed', 'uncosted')


def _zero():
    return {k: 0.0 for k in KEYS}


def _add(into, row):
    for k in KEYS:
        into[k] += float(row.get(k) or 0)


def _done(v):
    out = {k: round(x, 2) for k, x in v.items()}
    out['margin_pct'] = round(v['margin'] / v['costed'], 4) if v['costed'] > 0 else None
    return out


def combine(months, reports, labels=None):
    """months ['2026-07', ...] oldest first; reports the build() report of each, in order;
    `labels` {month: label} for a month only part of which is in (From / To dates)."""
    labels = labels or {}
    trend, total = [], _zero()
    dealers = {}
    for m, rep in zip(months, reports):
        month = _zero()
        for sheet in rep['sheets']:
            se = sheet['name']
            for row in sheet['dealers']:
                _add(month, row)
                d = dealers.get(row['dealer'])
                if d is None:
                    d = dealers[row['dealer']] = {'dealer': row['dealer'], 'by_month': {}, **_zero()}
                d['executive'], d['beat'] = se, row.get('beat') or ''
                _add(d, row)
                d['by_month'][m] = _done({k: float(row.get(k) or 0) for k in KEYS})
        _add(total, month)
        trend.append({'month': m, 'label': labels.get(m) or EM.month_label(m), **_done(month)})

    dealer_rows = []
    for d in dealers.values():
        row = _done({k: d[k] for k in KEYS})
        row.update(dealer=d['dealer'], executive=d['executive'], beat=d['beat'],
                   months=[{'month': m, **d['by_month'].get(m, _done(_zero()))} for m in months])
        dealer_rows.append(row)
    dealer_rows.sort(key=lambda r: (-r['net'], r['dealer']))
    return {
        'months': list(months),
        'period_label': EM.period_label(months),
        'totals': _done(total),
        'trend': trend,
        'dealers': dealer_rows,
        'through': {
            'orders': max((r['orders_through'] for r in reports if r['orders_through']), default=None),
            'fulfilled': max((r['fulfilled_through'] for r in reports if r['fulfilled_through']), default=None),
            'returns': max((r['returns_through'] for r in reports if r['returns_through']), default=None),
        },
    }

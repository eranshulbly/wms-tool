# -*- encoding: utf-8 -*-
"""Ebco Dealer Slab Tracker (Analytics, Ebco) — pure rules, no database.

From the DMS Order vs Fulfilment report: each dealer's ORDER value before GST in each
scheme month (by order date, rejected lines left out), tracked against the slab scheme:

  November  a dealer qualifies for a slab when its November orders reach 30% of it; it
            is tracked at the highest slab it reaches.
  December  the same dealer must order 30% of that slab in December,
  January   and 40% of it in January.

Dealers are grouped by cleaned name (one dealer can have several DMS outlet ids), placed
on their latest beat, and each beat on the salesperson who owns it in Executive Beats
(beat_outstanding's bo_exec_beat). Dealers on no owned beat go to Unmapped.

Pre-GST: the report's Order Amount includes GST. Each SKU's GST factor is the median of
Fulfilled Amount / Amount_Without_GST over its billed lines in the whole report; a SKU
never billed is taken at 5% if it is a plain wooden dowel ("Dowel ..."), else 18%.
"""

import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

SLABS = (500000, 750000, 1000000, 2500000)
SLAB_LABELS = {500000: '5L', 750000: '7.5L', 1000000: '10L', 2500000: '25L'}
NOV, DEC, JAN = '2026-11', '2026-12', '2027-01'
MONTHS = ((NOV, 0.30), (DEC, 0.30), (JAN, 0.40))
MONTH_LABELS = {NOV: 'Nov', DEC: 'Dec', JAN: 'Jan'}
# Left out of every sheet and every total; their values are reported on their own.
EXCLUDED_DEALERS = ('TALAN MODULARS',)

REJECTED = 'rejected'
GST_DEFAULT, GST_DOWEL = 1.18, 1.05
NOT_QUALIFIED = 'Not qualified'
ACHIEVED, ON_TRACK, MISSED = 'Achieved', 'On track', 'Missed'
UNMAPPED = 'Unmapped'


# ── Step 1, 5: names and beats ───────────────────────────────────────────────

def clean_name(name):
    """'  Ganpati  Plywood ' -> 'GANPATI PLYWOOD': the dealer, whatever its outlet id."""
    return ' '.join(str(name or '').split()).upper()


def clean_beat(beat):
    """'Anmol_BAREILLY' -> 'Bareilly', 'Anmol_Haldwani/Kicha' -> 'Haldwani/Kicha'."""
    b = ' '.join(str(beat or '').split())
    b = re.sub(r'^anmol[_ ]', '', b, flags=re.IGNORECASE).strip()
    return b.title() if b.isupper() else b


# ── Step 3: pre-GST ──────────────────────────────────────────────────────────

def gst_factors(lines):
    """{sku_id: median of Fulfilled Amount / Amount_Without_GST} over billed lines."""
    ratios = defaultdict(list)
    for l in lines:
        ex = float(l.get('fulfilled_ex_gst') or 0)
        if ex > 0:
            ratios[str(l['sku_id'])].append(float(l.get('fulfilled_amount') or 0) / ex)
    return {k: median(v) for k, v in ratios.items()}


def gst_factor(line, factors):
    """(factor, assumed): the SKU's factor, else 5% for a plain dowel and 18% for the rest."""
    f = factors.get(str(line['sku_id']))
    if f:
        return f, False
    return (GST_DOWEL if str(line.get('sku_name') or '').startswith('Dowel ') else GST_DEFAULT), True


# ── Steps 7, 8: slabs ────────────────────────────────────────────────────────

def month_of(d):
    return f'{d.year:04d}-{d.month:02d}'


def month_end(month):
    y, m = int(month[:4]), int(month[5:7])
    return (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)


def qualified_slab(nov_value):
    """The highest slab whose 30% November share is reached, else None."""
    hit = [s for s in SLABS if nov_value >= 0.30 * s]
    return max(hit) if hit else None


def status(slab, dec_short, jan_short, latest):
    """Achieved / On track / Missed, for a qualified dealer, by the months finished by
    `latest` (the report's last order date)."""
    if slab is None:
        return ''
    finished = [(m, short) for m, short in ((DEC, dec_short), (JAN, jan_short)) if latest > month_end(m)]
    if any(short > 0 for _m, short in finished):
        return MISSED
    if len(finished) == 2:
        return ACHIEVED
    return ON_TRACK


def dealer_row(name, values, info):
    """One dealer's row: the month values, the November shortfalls, the slab and the
    December / January targets. `values` is {month: pre-GST value}."""
    nov, dec, jan = (round(values.get(m, 0.0), 2) for m in (NOV, DEC, JAN))
    slab = qualified_slab(nov)
    row = {'dealer': name, 'beat': info.get('beat', ''), 'district': info.get('district', ''),
           'employee': info.get('employee', ''),
           'nov': nov, 'dec': dec, 'jan': jan,
           'nov_short': {SLAB_LABELS[s]: round(max(0.30 * s - nov, 0), 2) for s in SLABS},
           'slab': slab, 'slab_label': SLAB_LABELS[slab] if slab else NOT_QUALIFIED,
           'dec_target': None, 'dec_short': None, 'jan_target': None, 'jan_short': None, 'status': ''}
    if slab:
        row['dec_target'], row['jan_target'] = round(0.30 * slab, 2), round(0.40 * slab, 2)
        row['dec_short'] = round(max(row['dec_target'] - dec, 0), 2)
        row['jan_short'] = round(max(row['jan_target'] - jan, 0), 2)
    return row


# ── Steps 2-9 ────────────────────────────────────────────────────────────────

def _order_no(order_id):
    s = str(order_id or '')
    return int(s) if s.isdigit() else 0


def beat_owners(exec_beats):
    """{cleaned beat (casefold): salesperson} from Executive Beats rows [{se_name,
    beat_name}], and the beats owned by more than one (kept on the first)."""
    owners, clashes = {}, []
    for r in exec_beats:
        key, se = clean_beat(r['beat_name']).casefold(), ' '.join(str(r['se_name'] or '').split())
        if not key or not se:
            continue
        if key in owners and owners[key] != se:
            clashes.append({'beat': clean_beat(r['beat_name']), 'kept': owners[key], 'also': se})
            continue
        owners.setdefault(key, se)
    return owners, clashes


def build(lines, exec_beats, excluded=EXCLUDED_DEALERS):
    """The tracker from every stored report line ([{order_id, order_date, order_state,
    outlet_name, beat, district, employee, sku_id, sku_name, order_amount,
    fulfilled_amount, fulfilled_ex_gst}]) and the Executive Beats rows."""
    excluded = {clean_name(x) for x in excluded}
    months = [m for m, _ in MONTHS]
    factors = gst_factors(lines)
    latest = max((l['order_date'] for l in lines), default=None)

    values = defaultdict(lambda: defaultdict(float))       # dealer -> month -> pre-GST
    with_gst = defaultdict(float)                         # month -> incl. GST (counted lines)
    counted_lines = defaultdict(lambda: defaultdict(int))  # dealer -> month -> counted lines
    rejected = defaultdict(lambda: defaultdict(float))     # dealer -> month -> rejected pre-GST
    info, seen_at = {}, {}
    assumed = 0
    for l in lines:
        name = clean_name(l['outlet_name'])
        if not name:
            continue
        # Step 5: the latest non-blank beat, district and employee, by order date then order no.
        at = (l['order_date'], _order_no(l['order_id']))
        d = info.setdefault(name, {'beat': '', 'district': '', 'employee': ''})
        for key in ('beat', 'district', 'employee'):
            v = ' '.join(str(l.get(key) or '').split())
            if v and at >= seen_at.get((name, key), (date.min, -1)):
                seen_at[(name, key)] = at
                d[key] = clean_beat(v) if key == 'beat' else v
        month = month_of(l['order_date'])
        if month not in months:
            continue
        factor, guessed = gst_factor(l, factors)
        pre = float(l.get('order_amount') or 0) / factor
        if str(l.get('order_state') or '').lower() == REJECTED:
            rejected[name][month] += pre
            continue
        values[name][month] += pre
        counted_lines[name][month] += 1
        if name not in excluded:
            with_gst[month] += float(l.get('order_amount') or 0)
        assumed += guessed

    owners, clashes = beat_owners(exec_beats)
    salespeople = sorted(set(owners.values()), key=str.casefold)
    sheets = {se: [] for se in salespeople}
    sheets[UNMAPPED] = []
    excluded_values = {}
    for name in set(values) | set(rejected):
        if name in excluded:
            excluded_values[name] = {m: round(values[name].get(m, 0.0), 2) for m in months}
            continue
        if not any(round(values[name].get(m, 0.0), 2) for m in months):
            continue
        row = dealer_row(name, values[name], info.get(name, {}))
        row['status'] = status(row['slab'], row['dec_short'], row['jan_short'], latest) if latest else ''
        se = owners.get(row['beat'].casefold()) if row['beat'] else None
        sheets[se or UNMAPPED].append(row)
    out_sheets = []
    for se in salespeople + [UNMAPPED]:
        rows = sorted(sheets[se], key=lambda r: (-r['nov'], r['dealer']))
        out_sheets.append({'name': se, 'unmapped': se == UNMAPPED, 'dealers': rows,
                           'totals': {m: round(sum(r[MONTH_LABELS[m].lower()] for r in rows), 2) for m in months},
                           'count': len(rows)})

    # Step 10: the run report, and the checks.
    all_rows = [r for s in out_sheets for r in s['dealers']]
    slab_counts = {SLAB_LABELS[s]: sum(1 for r in all_rows if r['slab'] == s) for s in SLABS}
    slab_counts[NOT_QUALIFIED] = sum(1 for r in all_rows if not r['slab'])
    all_rejected = [{'dealer': n, 'month': m, 'value': round(v, 2)}
                    for n in sorted(rejected) for m, v in sorted(rejected[n].items())
                    if v and not counted_lines[n].get(m) and n not in excluded]
    pre_total = {m: round(sum(v.get(m, 0.0) for v in values.values()), 2) for m in months}
    sheet_total = {m: round(sum(s['totals'][m] for s in out_sheets), 2) for m in months}
    excl_total = {m: round(sum(v[m] for v in excluded_values.values()), 2) for m in months}
    checks = [{'month': m, 'sheets': sheet_total[m], 'excluded': excl_total[m], 'all_lines': pre_total[m],
               'ok': abs(sheet_total[m] + excl_total[m] - pre_total[m]) < 1} for m in months]
    return {
        'months': [{'month': m, 'label': MONTH_LABELS[m], 'share': s, 'finished': bool(latest and latest > month_end(m))}
                   for m, s in MONTHS],
        'slabs': [{'amount': s, 'label': SLAB_LABELS[s]} for s in SLABS],
        'latest_order_date': latest.isoformat() if latest else None,
        'sheets': out_sheets,
        'report': {
            'totals_pre_gst': sheet_total,
            'totals_with_gst': {m: round(with_gst[m], 2) for m in months},
            'excluded': [{'dealer': n, **v} for n, v in sorted(excluded_values.items())],
            'slab_counts': slab_counts,
            'all_rejected': all_rejected,
            'assumed_gst_lines': assumed,
            'beat_clashes': clashes,
            'checks': checks,
            'billed_spot_check': billed_spot_check(lines, factors),
        },
    }


def billed_spot_check(lines, factors):
    """Fully billed orders whose pre-GST order value is more than ₹1 off the sum of their
    Amount_Without_GST: {orders checked, orders off, the largest gap}."""
    orders = defaultdict(list)
    for l in lines:
        if str(l.get('order_state') or '').lower() == 'fulfilled':
            orders[l['order_id']].append(l)
    checked, off, worst = 0, 0, 0.0
    for ls in orders.values():
        if not all(float(l.get('fulfilled_ex_gst') or 0) > 0 and
                   abs(float(l.get('fulfilled_amount') or 0) - float(l.get('order_amount') or 0)) < 0.5 for l in ls):
            continue    # not billed in full: the two values are not meant to agree
        checked += 1
        pre = sum(float(l.get('order_amount') or 0) / gst_factor(l, factors)[0] for l in ls)
        gap = abs(pre - sum(float(l.get('fulfilled_ex_gst') or 0) for l in ls))
        worst = max(worst, gap)
        off += gap > 1
    return {'orders': checked, 'off_by_more_than_1': off, 'largest_gap': round(worst, 2)}

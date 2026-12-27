# -*- encoding: utf-8 -*-
"""The Beat Outstanding rules, as pure functions — no database, so they are testable on
their own.

  1. A Tally party is placed on a beat when its name (parser.name_key) is the name of
     exactly one beat in the Outlet Master. A name on two beats (two shops with one name
     in different towns) is settled by the party's Tally town ('Name | Ebco | Town') when
     exactly one of those outlets is in that city; otherwise it is ambiguous and placed on
     neither — guessing would send one dealer's dues to the wrong executive.
  2. An executive's dealers on a date are the placed parties on the beats the beat plan
     gives them that date.
  3. Days overdue are counted from the bill's due date to `today`, not taken from the
     report, so an older report still shows today's age.
  4. Cash discount lapses CD_DAYS after the bill date. An executive's CD sheet lists the
     unpaid bills CD_DAYS or more old on every beat mapped to them (bo_exec_beat), not
     only the day's beats.
  5. A dealer no executive covers — its beat is in nobody's Executive Beats, or it could
     not be placed on a beat at all (rule 1) — goes on the unassigned list, so its
     outstanding still reaches someone.
  6. A party's credits (Cr lines) are set against its oldest bills first (settled), so each
     bill shows only what is still unpaid of it; a bill paid off and a used-up credit are
     not listed.

Parties that cannot be placed are returned too (`unplaced`), with the reason, so no
outstanding silently drops out of what is handed to the field.
"""

from collections import defaultdict

from api.modules.sales.beat_outstanding.parser import OUTLET_ALIASES, WHY_CASH, is_cash, name_key

REASON_NOT_IN_MASTER = 'Not in the Outlet Master'
REASON_NO_BEAT = 'In the Outlet Master but on no beat'
REASON_AMBIGUOUS = 'Name is on more than one beat'

CD_DAYS = 20


def place_parties(bills, outlets):
    """({name_key: placement}, [unplaced party]) for every party that has bills.

    placement = {'beat_id', 'beat_name', 'city', 'outlet_name'}.
    """
    beats = defaultdict(dict)  # name_key -> {beat_id: outlet}
    on_no_beat = set()
    for o in outlets:
        if o['beat_id']:
            beats[o['name_key']].setdefault(o['beat_id'], o)
        else:
            on_no_beat.add(o['name_key'])

    placed, unplaced = {}, []
    for key, party in _parties(bills).items():
        if is_cash(key):
            unplaced.append({**party, 'reason': WHY_CASH})
            continue
        found = beats.get(key) or beats.get(OUTLET_ALIASES.get(key)) or {}
        town = name_key(party.get('town'))
        if len(found) > 1 and town:
            in_town = {i: o for i, o in found.items() if name_key(o.get('city')) == town}
            found = in_town if len(in_town) == 1 else found
        if len(found) == 1:
            o = next(iter(found.values()))
            placed[key] = {'beat_id': o['beat_id'], 'beat_name': o['beat_name'],
                           'city': o.get('city') or '', 'outlet_name': o['outlet_name']}
            continue
        if found:
            reason = REASON_AMBIGUOUS
            party['beats'] = sorted(o['beat_name'] for o in found.values())
        elif key in on_no_beat:
            reason = REASON_NO_BEAT
        else:
            reason = REASON_NOT_IN_MASTER
        unplaced.append({**party, 'reason': reason})
    unplaced.sort(key=lambda p: -p['amount'])
    return placed, unplaced


def _parties(bills):
    out = {}
    for b in bills:
        p = out.setdefault(b['name_key'], {'party_name': b['party_name'], 'name_key': b['name_key'],
                                           'distributor': b.get('distributor') or '',
                                           'town': b.get('town') or '',
                                           'bill_count': 0, 'amount': 0.0})
        p['bill_count'] += 1
        p['amount'] = round(p['amount'] + float(b['amount']), 2)
    return out


def settle_oldest_first(bills):
    """`bills` (one party's) with `left`: what is still unpaid of each Dr bill once the Cr
    lines (on-account receipts, credit notes) are set against the bills oldest first, by
    bill date then reference — as Tally would show them had each credit been allocated
    Agst Ref. The credits' own dates do not matter. Cr lines get `left` 0."""
    pool = -sum(b['amount'] for b in bills if b['amount'] < 0)
    out = [{**b, 'left': 0.0} for b in bills]
    for b in sorted((b for b in out if b['amount'] > 0), key=lambda b: (b['bill_date'], str(b['ref_no']))):
        used = min(pool, b['amount']) if pool > 0 else 0.0
        pool -= used
        b['left'] = round(b['amount'] - used, 2)
    return out


def settled(bills):
    """One party's bills as they stand once its Cr lines (on-account receipts, credit notes)
    are set against its Dr bills, both oldest first by bill date then reference: each line's
    `amount` is what is left of it, and a line with nothing left is dropped. A credit larger
    than the bills stays, as what is left of the newest credits. The total is unchanged;
    Opening, Due on and days are Tally's. Order kept."""
    def key(b):
        return (b['bill_date'], str(b['ref_no']))
    out = [dict(b) for b in bills]
    drs = sorted((b for b in out if b['amount'] > 0), key=key)
    i = 0
    for c in sorted((b for b in out if b['amount'] < 0), key=key):
        left = -c['amount']
        while left > 0.005 and i < len(drs):
            used = min(left, drs[i]['amount'])
            drs[i]['amount'] = round(drs[i]['amount'] - used, 2)
            left = round(left - used, 2)
            if drs[i]['amount'] <= 0:
                i += 1
        c['amount'] = -left
    return [b for b in out if abs(b['amount']) >= 0.005]


def _max_days_overdue(bills):
    """Days overdue of the oldest bill still unpaid once credits are set against the oldest
    bills (settle_oldest_first); None when nothing is left to pay. A credit's own age is not
    something to chase a dealer over."""
    days = [b['days_overdue'] for b in settle_oldest_first(bills) if b['left'] > 0]
    return max(0, max(days)) if days else None


def dealers_on(beat_ids, bills, placed, today):
    """Dealers on `beat_ids` that owe something, each with its bills — worst first:
    the oldest overdue money, then the largest amount."""
    beat_ids = set(beat_ids)
    dealers = {}
    for b in bills:
        where = placed.get(b['name_key'])
        if not where or where['beat_id'] not in beat_ids:
            continue
        # One dealer per Tally party, under the name exactly as Tally prints it.
        d = dealers.setdefault((b['name_key'], b['party_name']), {
            'party_name': b['party_name'], 'beat_id': where['beat_id'],
            'beat_name': where['beat_name'], 'city': where['city'],
            'bills': [], 'amount': 0.0, 'max_days_overdue': None})
        days = (today - b['due_on']).days
        opening = b.get('opening')
        d['bills'].append({'bill_date': b['bill_date'], 'ref_no': b['ref_no'],
                           'due_on': b['due_on'], 'days_overdue': days,
                           'amount': float(b['amount']),
                           # no Opening column in the report: it is the pending amount
                           'opening': float(opening) if opening is not None else float(b['amount'])})
        d['amount'] = round(d['amount'] + float(b['amount']), 2)
    out = list(dealers.values())
    for d in out:
        # each bill as it stands once the party's credits are set against the oldest bills
        d['bills'] = settled(sorted(d['bills'], key=lambda x: x['due_on']))
        d['bill_count'] = len(d['bills'])
        d['max_days_overdue'] = _max_days_overdue(d['bills'])
    out.sort(key=lambda d: (-(d['max_days_overdue'] if d['max_days_overdue'] is not None else -1),
                            -d['amount']))
    return out


def executives_on(plan_rows):
    """The beat plan for one date grouped by executive, in the plan's own order."""
    execs = {}
    for r in plan_rows:
        e = execs.setdefault((r['user_id'], r['se_name']), {
            'user_id': r['user_id'], 'se_name': r['se_name'], 'beats': []})
        if r['beat_id'] not in {b['beat_id'] for b in e['beats']}:
            e['beats'].append({'beat_id': r['beat_id'], 'beat_name': r['beat_name']})
    return list(execs.values())


def name_match(s):
    """Executive and beat names are typed by hand on the page, so they are compared
    without case or surrounding spaces."""
    return ' '.join((s or '').split()).casefold()


def beat_ids_named(beat_names, outlets):
    """The Outlet Master beat ids whose name is one of `beat_names`."""
    wanted = {name_match(n) for n in beat_names}
    return {o['beat_id'] for o in outlets if o['beat_id'] and name_match(o['beat_name']) in wanted}


def cd_lapsed(dealers, today, cd_days=CD_DAYS):
    """`dealers` (from dealers_on) cut to the unpaid bills `cd_days` or more old from
    the bill date, each bill with its `days_since_bill`; dealers left with none dropped.
    Oldest first. The dealer's credits (Cr lines) are first set against its oldest bills
    (settle_oldest_first), so each bill shows only what is still unpaid of it and a bill
    paid off by a credit is not listed."""
    out = []
    for d in dealers:
        bills = []
        for b in settle_oldest_first(d['bills']):
            age = (today - b['bill_date']).days
            if b['left'] > 0 and age >= cd_days:
                left = b.pop('left')
                bills.append({**b, 'amount': left, 'days_since_bill': age})
        if bills:
            out.append({**d, 'bills': bills, 'bill_count': len(bills),
                        'amount': round(sum(b['amount'] for b in bills), 2),
                        'max_days_since_bill': max(b['days_since_bill'] for b in bills)})
    out.sort(key=lambda d: (-d['max_days_since_bill'], -d['amount']))
    return out


REASON_BEAT_UNOWNED = 'Beat not in any executive\'s beats'


def unassigned_dealers(bills, placed, unplaced, owned_beat_ids, today):
    """Every party with bills that no executive covers, each with its bills and why:
    placed on a beat outside `owned_beat_ids`, or not placed on a beat at all. A to Z."""
    why = {p['name_key']: p['reason'] for p in unplaced}
    dealers = {}
    for b in bills:
        where = placed.get(b['name_key'])
        if where and where['beat_id'] in owned_beat_ids:
            continue
        d = dealers.setdefault((b['name_key'], b['party_name']), {
            'party_name': b['party_name'],
            'beat_name': where['beat_name'] if where else '',
            'reason': REASON_BEAT_UNOWNED if where else why.get(b['name_key'], REASON_NOT_IN_MASTER),
            'city': where['city'] if where else '',
            'bills': [], 'amount': 0.0, 'max_days_overdue': None})
        opening = b.get('opening')
        d['bills'].append({'bill_date': b['bill_date'], 'ref_no': b['ref_no'], 'due_on': b['due_on'],
                           'days_overdue': (today - b['due_on']).days, 'amount': float(b['amount']),
                           'opening': float(opening) if opening is not None else float(b['amount'])})
        d['amount'] = round(d['amount'] + float(b['amount']), 2)
    out = list(dealers.values())
    for d in out:
        # each bill as it stands once the party's credits are set against the oldest bills
        d['bills'] = settled(sorted(d['bills'], key=lambda x: x['due_on']))
        d['bill_count'] = len(d['bills'])
        d['max_days_overdue'] = _max_days_overdue(d['bills'])
    out.sort(key=lambda d: d['party_name'].lower())
    return out

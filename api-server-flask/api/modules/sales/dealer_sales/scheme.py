# -*- encoding: utf-8 -*-
"""Dealer schemes (Analytics → Scheme Tracker, Ebco): which dealers a scheme's slabs
already cover, and which are a little short — so they can be pushed to buy more.

The rules, as agreed for the Ebco / Anmol Associates Dealer Scheme:
  1. A dealer qualifies on what it is billed (no sign-up): the DMS Order vs Fulfilment
     report's billed amount before GST (Amount_Without_GST), by billing date
     (Fulfilled_Date) within the scheme period.
  2. Each month of the period must reach its share of the slab on its own (November 30%,
     December 30%, January 40%; October billing is not counted): a slab is reached only when every
     month reached its share of it. A month is short of a slab once it is over and its
     share was not billed; the month under way still has time.
  3. Payment terms are not checked (for now).

Nothing here reads the database: `progress` takes each dealer's billing by month.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Scheme:
    key: str
    name: str
    start: date
    end: date
    # (month 'YYYY-MM', share of the slab, as a fraction) — the shares add up to 1
    months: tuple
    # (amount before GST, reward), lowest first
    slabs: tuple


SCHEMES = [
    Scheme(
        key='ebco-dealer-2026-27',
        name='Ebco Dealer Scheme (Anmol Associates)',
        start=date(2026, 11, 1), end=date(2027, 1, 31),
        months=(('2026-11', 0.30), ('2026-12', 0.30), ('2027-01', 0.40)),
        slabs=((500000, 'Gold Coin'),
               (750000, '43" Smart LED TV / 1.5 T Split AC'),
               (1000000, 'Foreign Travel (Malaysia)'),
               (2500000, 'iPhone 18 Pro')),
    ),
]

# A dealer this close to its next slab's share for the month under way is "almost there".
ALMOST_SHARE = 0.25

ON_TRACK = 'on_track'      # every month so far has reached its share of the slab
ALMOST = 'almost'          # past months fine; this month short by ALMOST_SHARE or less of its share
PUSH = 'push'              # past months fine; this month short by more
OUT = 'out'                # a month that is over missed its share of even the lowest slab


def scheme_by_key(key):
    return next((s for s in SCHEMES if s.key == key), None)


def current_month(scheme, today):
    """The index of the scheme month under way; None before the start, len(months) once
    the period is over (every month is then final)."""
    if today < scheme.start:
        return None
    if today > scheme.end:
        return len(scheme.months)
    ym = today.strftime('%Y-%m')
    return next((i for i, (m, _) in enumerate(scheme.months) if m == ym), len(scheme.months))


def progress(scheme, billed, today):
    """One dealer against the scheme. `billed` {month: amount before GST}.

    Returns {
      'billed': [amount per scheme month], 'total',
      'slab': the highest slab every month so far reached its share of (None if none)
              — for the month under way, only if it already reached it,
      'reached': True once the period is over and `slab` is final,
      'next': the slab to push for, the lowest above `slab` that no month that is over
              has ruled out, with `need` (still to bill this month for it) and `share`
              (this month's share of it) — None when no such slab or the period is over,
      'status': ON_TRACK / ALMOST / PUSH / OUT,
      'missed': the first month that is over and short of even the lowest slab's share,
    }"""
    amounts = [round(float(billed.get(m, 0) or 0), 2) for m, _ in scheme.months]
    cur = current_month(scheme, today)
    done = 0 if cur is None else cur              # months that are over
    over = scheme.months[:done]

    def past_ok(slab):
        return all(amounts[i] >= share * slab for i, (_, share) in enumerate(over))

    def now_ok(slab):
        return cur is None or cur >= len(scheme.months) or amounts[cur] >= scheme.months[cur][1] * slab

    slab = next((s for s in reversed(scheme.slabs) if past_ok(s[0]) and now_ok(s[0])), None)
    nxt = None
    if cur is not None and cur < len(scheme.months):
        share_frac = scheme.months[cur][1]
        for amount, reward in scheme.slabs:
            if slab and amount <= slab[0]:
                continue
            if past_ok(amount):
                share = round(share_frac * amount, 2)
                nxt = {'amount': amount, 'reward': reward, 'share': share,
                       'need': round(max(0.0, share - amounts[cur]), 2)}
            break
    missed = None
    lowest = scheme.slabs[0][0]
    for i, (m, share) in enumerate(over):
        if amounts[i] < share * lowest:
            missed = m
            break

    if slab:
        status = ON_TRACK
    elif nxt is None:
        status = OUT
    elif nxt['need'] <= ALMOST_SHARE * nxt['share']:
        status = ALMOST
    else:
        status = PUSH
    return {
        'billed': amounts,
        'total': round(sum(amounts), 2),
        'slab': {'amount': slab[0], 'reward': slab[1]} if slab else None,
        'reached': bool(slab) and cur is not None and cur >= len(scheme.months),
        'next': nxt,
        'status': status,
        'missed': missed,
    }

# -*- encoding: utf-8 -*-
"""Which sales executive each dealer belongs to (pure: data in, data out).

The beats come from Beat Outstanding: the Outlet Master (`bo_outlet`, outlet -> beat and
city) and Executive Beats (`bo_exec_beat`, executive -> beats, the User Beats list — one
list, edited from either tab). A dealer is placed on a beat, then handed to whoever owns that beat:

  1. by name — the dealer's name (Tally's ledger name without " | Ebco | Town") is an
     outlet's name, compared as Beat Outstanding compares them (parser.name_key). An outlet
     listed on two beats is settled by the dealer's town when only one of the two is in it.
  2. by town — otherwise, when every outlet in the dealer's town is on beats one executive
     owns, the dealer is that executive's. A town split between executives is not guessed.

A dealer found by name on an outlet given by hand to another executive (Beat Outstanding's
bo_dealer_exec) goes to that executive instead of its beat's owner.

Everything else is unassigned, with the reason. No fuzzy matching: a near miss would send
one dealer's dues to another executive.
"""

from collections import defaultdict

from api.modules.sales.beat_outstanding.parser import OUTLET_ALIASES, WHY_CASH, is_cash, name_key

BY_NAME, BY_TOWN = 'name', 'town'
WHY_NOT_IN_MASTER = 'Not in the Outlet Master, and its town is not a city there'
WHY_TOWN_SPLIT = 'Not in the Outlet Master by name, and its town is on more than one executive\'s beats'
WHY_TWO_BEATS = 'In the Outlet Master on more than one beat'
WHY_BEAT_UNOWNED = 'Its beat is in nobody\'s Executive Beats'


def _names(dealer):
    """The names the dealer may go by in the Outlet Master: its dealer name, and the first
    part of the Tally ledger name ('Bharat Timber Store | Ebco | Meerut')."""
    out = []
    for n in (dealer.get('dealer_name'), (dealer.get('tally_ledger_name') or '').split('|')[0]):
        k = name_key(n)
        if k and k not in out:
            out.append(k)
    return out


def assign(dealers, outlets, exec_beats, dealer_execs=None):
    """({dealer_id: placement}, {dealer_id: reason}).

    placement = {'executives': [se_name, …], 'beat_name', 'how': BY_NAME | BY_TOWN}. A beat
    two executives own puts the dealer in both their files. `outlets` rows carry outlet_name,
    beat_id, beat_name and city (and outlet_id); `exec_beats` rows se_name and beat_name;
    `dealer_execs` {outlet_id: se_name}, outlets given by hand to another executive.
    """
    dealer_execs = dealer_execs or {}
    owners = defaultdict(list)                    # beat name key -> executives, in list order
    for e in exec_beats:
        k = name_key(e['beat_name'])
        if e['se_name'] not in owners[k]:
            owners[k].append(e['se_name'])

    on_beats = defaultdict(dict)                  # outlet name key -> {beat_id: outlet}
    town_execs = defaultdict(set)                 # city key -> executives owning its outlets' beats
    for o in outlets:
        if not o.get('beat_id'):
            continue
        on_beats[name_key(o['outlet_name'])].setdefault(o['beat_id'], o)
        city = name_key(o.get('city'))
        if city:
            town_execs[city].update(owners.get(name_key(o['beat_name'])) or ['—'])

    placed, unassigned = {}, {}
    for d in dealers:
        if any(is_cash(n) for n in _names(d)):
            unassigned[d['dealer_id']] = WHY_CASH
            continue
        town = name_key(d.get('town'))
        found = {}
        names = _names(d)
        for k in names + [OUTLET_ALIASES[k] for k in names if k in OUTLET_ALIASES]:
            found = on_beats.get(k) or {}
            if found:
                break
        if len(found) > 1:
            in_town = {i: o for i, o in found.items() if town and name_key(o.get('city')) == town}
            found = in_town if len(in_town) == 1 else found
        if len(found) == 1:
            o = next(iter(found.values()))
            beat = o['beat_name']
            moved = dealer_execs.get(str(o.get('outlet_id') or ''))
            execs = [moved] if moved else owners.get(name_key(beat))
            if execs:
                placed[d['dealer_id']] = {'executives': list(execs), 'beat_name': beat, 'how': BY_NAME}
            else:
                unassigned[d['dealer_id']] = f'{WHY_BEAT_UNOWNED} ({beat})'
            continue
        execs = town_execs.get(town) or set()
        if len(execs) == 1 and '—' not in execs:
            placed[d['dealer_id']] = {'executives': sorted(execs), 'beat_name': '', 'how': BY_TOWN}
        elif found:
            unassigned[d['dealer_id']] = WHY_TWO_BEATS + ' (' + ', '.join(
                sorted(o['beat_name'] for o in found.values())) + ')'
        elif execs == {'—'}:
            unassigned[d['dealer_id']] = 'Not in the Outlet Master by name, and its town\'s beats are in ' \
                                         'nobody\'s Executive Beats'
        elif execs:
            unassigned[d['dealer_id']] = WHY_TOWN_SPLIT
        else:
            unassigned[d['dealer_id']] = WHY_NOT_IN_MASTER
    return placed, unassigned


def on_day(placed, dealers, outlets, day_beats):
    """{se_name: {dealer_id}} — each executive's dealers on the beats they cover that day
    (`day_beats` {se_name: [beat]}, Beat Outstanding's day plan). A dealer placed by name is
    in when its beat is one of them; one placed by town when any of the day's beats has
    outlets in its town. An executive with no beats that day has no dealers."""
    town_beats = defaultdict(set)                 # city key -> beat name keys with outlets there
    for o in outlets:
        if o.get('beat_id') and name_key(o.get('city')):
            town_beats[name_key(o['city'])].add(name_key(o['beat_name']))
    town_of = {d['dealer_id']: name_key(d.get('town')) for d in dealers}
    out = {}
    for se, beats in day_beats.items():
        keys = {name_key(b) for b in beats}
        out[se] = {i for i, p in placed.items() if se in p['executives'] and (
            name_key(p['beat_name']) in keys if p['how'] == BY_NAME
            else bool(town_beats.get(town_of.get(i), set()) & keys))}
    return out


def executives(exec_beats):
    """{se_name: [beat_name, …]} in the order Executive Beats lists them."""
    out = {}
    for e in exec_beats:
        beats = out.setdefault(e['se_name'], [])
        if e['beat_name'] not in beats:
            beats.append(e['beat_name'])
    return out


def note_for(placement):
    """The line beside a dealer in an executive's file: how it was placed."""
    if placement['how'] == BY_NAME:
        return f"Beat: {placement['beat_name']}"
    return 'Placed by town (not in the Outlet Master by name)'

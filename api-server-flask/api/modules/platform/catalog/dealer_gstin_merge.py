# -*- encoding: utf-8 -*-
"""One-time cleanup: give each dealer its GSTIN, and merge dealers that are one shop.

Until order uploads looked dealers up by GSTIN (dealer_business.get_or_create_dealer), a
dealer was found by its exact name — and Bizom's invoices cut the party name short at
varying lengths, so one shop became two dealers ('SHIV SHAKTI PLYWOOD & HARDWA' and
'… HARDW'). Delivery routes map dealers, so a shop split in two is half on no route.

What it does, in one transaction:
  1. Each dealer with no GSTIN gets the one on its orders (potential_order.purchaser_sap_code).
     A dealer whose orders carry two GSTINs is left alone and listed.
  2. Dealers sharing a GSTIN are merged into one: the one with the most orders is kept,
     every row pointing at the others is moved onto it (MOVE_TABLES), the others deleted.
     The kept dealer takes the Outlet Master's name for that GSTIN when there is exactly
     one (the full name, not the cut one), else the longest of the merged names.

Dry run by default: prints what it would do. --apply does it, after writing every row it
changes to a JSON backup (--backup, default ~/backups/dealer_gstin_merge_<time>.json).

    python -m api.modules.platform.catalog.dealer_gstin_merge            # dry run
    python -m api.modules.platform.catalog.dealer_gstin_merge --apply
"""

import argparse
import json
import os
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from api.shared.db_manager import mysql_manager
from api.modules.platform.catalog.dealer_business import normalize_gstin, clear_dealer_cache

# Tables whose dealer_id is a dealer.dealer_id (Dealer Payments' dpt_* tables use their
# own dealer codes and are not touched). Those absent from a database are skipped.
MOVE_TABLES = ('potential_order', 'invoice', 'deleted_order_log', 'submitted_orders',
               'dealer_target', 'dealer_visits', 'dealer_location_submissions',
               'delivery_route_dealer')


def _tables_present():
    rows = mysql_manager.execute_query(
        f"""SELECT TABLE_NAME FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'dealer_id'
               AND TABLE_NAME IN ({','.join(['%s'] * len(MOVE_TABLES))})""", MOVE_TABLES) or []
    have = {r['TABLE_NAME'] for r in rows}
    return [t for t in MOVE_TABLES if t in have]


def plan():
    """What the cleanup would do: {'set_gstin': [...], 'conflicts': [...], 'merges': [...]}."""
    dealers = {r['dealer_id']: r for r in mysql_manager.execute_query(
        'SELECT dealer_id, name, gstin FROM dealer') or []}
    counts = defaultdict(int)
    gst_of = defaultdict(set)
    for r in mysql_manager.execute_query(
            """SELECT dealer_id, purchaser_sap_code AS g, COUNT(*) AS n FROM potential_order
                WHERE dealer_id IS NOT NULL GROUP BY dealer_id, purchaser_sap_code""") or []:
        counts[r['dealer_id']] += int(r['n'])
        g = normalize_gstin(r['g'])
        if g:
            gst_of[r['dealer_id']].add(g)

    set_gstin, conflicts = [], []
    gstin = {}
    for did, d in dealers.items():
        own = normalize_gstin(d['gstin'])
        seen = gst_of.get(did, set())
        if own:
            gstin[did] = own
        elif len(seen) == 1:
            gstin[did] = next(iter(seen))
            set_gstin.append({'dealer_id': did, 'name': d['name'], 'gstin': gstin[did]})
        elif len(seen) > 1:
            conflicts.append({'dealer_id': did, 'name': d['name'], 'gstins': sorted(seen)})

    outlet_names = defaultdict(set)
    for r in mysql_manager.execute_query(
            "SELECT gstin, outlet_name FROM bo_outlet WHERE gstin IS NOT NULL AND gstin <> ''") or []:
        g = normalize_gstin(r['gstin'])
        if g and (r['outlet_name'] or '').strip():
            outlet_names[g].add(r['outlet_name'].strip())

    groups = defaultdict(list)
    for did, g in gstin.items():
        groups[g].append(did)
    merges = []
    for g, ids in sorted(groups.items()):
        if len(ids) < 2:
            continue
        keep = max(ids, key=lambda i: (counts.get(i, 0), -i))
        names = [dealers[i]['name'] for i in ids]
        full = next(iter(outlet_names[g])) if len(outlet_names[g]) == 1 else max(names, key=len)
        merges.append({'gstin': g, 'keep': keep, 'keep_name': full,
                       'merge': sorted(i for i in ids if i != keep),
                       'names': {i: dealers[i]['name'] for i in ids},
                       'orders': {i: counts.get(i, 0) for i in ids}})
    return {'set_gstin': set_gstin, 'conflicts': conflicts, 'merges': merges}


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    return v


def apply(p, backup_path):
    """Do plan `p` in one transaction, after writing what it changes to `backup_path`."""
    tables = _tables_present()
    gone = [i for m in p['merges'] for i in m['merge']]
    touched = sorted({x['dealer_id'] for x in p['set_gstin']} | {m['keep'] for m in p['merges']} | set(gone))
    backup = {'made_at': datetime.utcnow().isoformat(), 'plan': p, 'dealer': [], 'moved': {}}
    if touched:
        marks = ','.join(['%s'] * len(touched))
        backup['dealer'] = [{k: _jsonable(v) for k, v in r.items()} for r in mysql_manager.execute_query(
            f'SELECT * FROM dealer WHERE dealer_id IN ({marks})', tuple(touched)) or []]
    for t in tables:
        if gone:
            marks = ','.join(['%s'] * len(gone))
            pk = mysql_manager.execute_query(
                """SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND CONSTRAINT_NAME = 'PRIMARY'
                    ORDER BY ORDINAL_POSITION LIMIT 1""", (t,)) or []
            col = pk[0]['COLUMN_NAME'] if pk else None
            rows = mysql_manager.execute_query(
                f'SELECT {("`" + col + "`, ") if col else ""}dealer_id FROM `{t}` WHERE dealer_id IN ({marks})',
                tuple(gone)) or []
            backup['moved'][t] = {'key': col, 'rows': [{k: _jsonable(v) for k, v in r.items()} for r in rows]}
    os.makedirs(os.path.dirname(backup_path) or '.', exist_ok=True)
    with open(backup_path, 'w') as f:
        json.dump(backup, f, indent=1, default=str)

    now = datetime.utcnow()
    with mysql_manager.get_cursor() as c:
        for x in p['set_gstin']:
            c.execute("UPDATE dealer SET gstin = %s, updated_at = %s WHERE dealer_id = %s",
                      (x['gstin'], now, x['dealer_id']))
        for m in p['merges']:
            marks = ','.join(['%s'] * len(m['merge']))
            for t in tables:
                c.execute(f'UPDATE `{t}` SET dealer_id = %s WHERE dealer_id IN ({marks})',
                          (m['keep'], *m['merge']))
            c.execute(f'DELETE FROM dealer WHERE dealer_id IN ({marks})', tuple(m['merge']))
            c.execute('UPDATE dealer SET name = %s, gstin = %s, updated_at = %s WHERE dealer_id = %s',
                      (m['keep_name'][:255], m['gstin'], now, m['keep']))
    clear_dealer_cache()
    return backup_path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--apply', action='store_true', help='do it (default: dry run)')
    ap.add_argument('--backup', default=os.path.expanduser(
        f"~/backups/dealer_gstin_merge_{datetime.now():%Y%m%d_%H%M%S}.json"))
    a = ap.parse_args()
    p = plan()
    print(f"GSTIN to save on {len(p['set_gstin'])} dealers; {len(p['merges'])} shops to merge "
          f"({sum(len(m['merge']) for m in p['merges'])} dealer rows go); "
          f"{len(p['conflicts'])} dealers with two GSTINs left alone.")
    for m in p['merges']:
        print(f"  {m['gstin']}: keep {m['keep']} as {m['keep_name']!r} <- "
              + ', '.join(f"{i} {m['names'][i]!r} ({m['orders'][i]} orders)" for i in m['merge']))
    for x in p['conflicts']:
        print(f"  two GSTINs, left alone: {x['dealer_id']} {x['name']!r} {x['gstins']}")
    if a.apply:
        print('backup:', apply(p, a.backup))
        print('applied.')
    else:
        print('dry run — nothing changed (use --apply).')


if __name__ == '__main__':
    main()

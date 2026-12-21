# -*- encoding: utf-8 -*-
"""Supply Sheet → Return: invoices on a supply sheet that were not delivered that day.

The user picks the supply sheet (SS-nnn), the party on it, the invoices that came back and
the cases of each. Recording the return, in one transaction:
  - records it (supply_sheet_return, one row per sheet row);
  - puts the order back to Dispatch Ready (dispatch date cleared), so the invoice is listed
    again on the Supply Sheet page for a later sheet, its cases filled in with the cases
    that came back.
The sheet it came back from is not changed. An invoice can come back once from each sheet
it goes out on; only an invoice whose order is still Completed (dispatched) can come back.
"""

from datetime import datetime, timedelta

from api.db_manager import mysql_manager
from api.core.logging import get_logger

logger = get_logger(__name__)

RECENT_DAYS = 60          # sheets made within this many days can take a return


class SheetReturnError(Exception):
    """The return cannot be recorded. The message says why, for the user."""


def _in(ids):
    return ','.join(['%s'] * len(ids))


def _scope(company_ids, alias='s'):
    if company_ids is None:
        return '', []
    return f' AND {alias}.company_id IN ({_in(company_ids)})', list(company_ids)


def _party(r):
    return (r.get('dealer_name') or r.get('purchaser_name') or '').strip()


def _returnable(company_ids, extra_sql='', extra_params=()):
    """Sheet rows that can still come back: not returned, order still Completed."""
    if company_ids is not None and not company_ids:
        return []
    scope, params = _scope(company_ids)
    since = datetime.utcnow() - timedelta(days=RECENT_DAYS)
    return mysql_manager.execute_query(
        f"""SELECT s.supply_sheet_id, s.sheet_number, s.potential_order_id, s.invoice_number,
                   s.original_order_id, s.invoice_value, s.invoice_date, s.cases, s.company_id,
                   s.warehouse_id, s.created_at, s.route_name, po.purchaser_name, d.name AS dealer_name
              FROM supply_sheet_issue s
              JOIN potential_order po ON po.potential_order_id = s.potential_order_id
              LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
             WHERE po.status = 'Completed'
               AND s.created_at >= %s
               AND NOT EXISTS (SELECT 1 FROM supply_sheet_return r
                                WHERE r.supply_sheet_id = s.supply_sheet_id)
               {scope} {extra_sql}
             ORDER BY s.supply_sheet_id DESC""",
        (since, *params, *extra_params)) or []


def sheets(company_ids):
    """The recent supply sheets with invoices that can come back, newest first: each with
    its parties and their invoices."""
    out = {}
    for r in _returnable(company_ids):
        key = (r['warehouse_id'], r['sheet_number'])
        sh = out.setdefault(key, {'key': f"{r['warehouse_id']}:{r['sheet_number']}",
                                  'sheet_number': r['sheet_number'],
                                  'made_at': r['created_at'].isoformat() + 'Z' if r['created_at'] else None,
                                  'route_name': r.get('route_name') or '',     # a route's sheet
                                  'parties': {}})
        p = sh['parties'].setdefault(_party(r), [])
        p.append({'supply_sheet_id': r['supply_sheet_id'], 'invoice_number': r['invoice_number'],
                  'order_number': r['original_order_id'] or '',
                  'invoice_date': r['invoice_date'].isoformat() if r['invoice_date'] else None,
                  'invoice_value': float(r['invoice_value']) if r['invoice_value'] is not None else None,
                  'cases': r['cases']})
    result = []
    for sh in out.values():
        sh['parties'] = [{'name': n, 'invoices': sorted(inv, key=lambda i: i['invoice_number'])}
                         for n, inv in sorted(sh['parties'].items())]
        result.append(sh)
    return result


def _cases(items, rows):
    """{supply_sheet_id: cases} — a whole number from 1 to the cases on the sheet."""
    by_id = {r['supply_sheet_id']: r for r in rows}
    out, bad = {}, []
    for it in items:
        sid = int(it.get('supply_sheet_id'))
        raw = str(it.get('cases') if it.get('cases') is not None else '').strip()
        r = by_id[sid]
        top = r['cases'] if r['cases'] is not None else 9999
        if not raw.isdigit() or not 1 <= int(raw) <= top:
            bad.append(f"{r['invoice_number']} (1 to {top})" if r['cases'] is not None else r['invoice_number'])
            continue
        out[sid] = int(raw)
    if bad:
        raise SheetReturnError('Enter the cases that came back for ' + ', '.join(bad) + '.')
    return out


def record(company_ids, items, user_id, user_name=''):
    """Record the return of `items` [{supply_sheet_id, cases}] — all from one sheet — and
    put their orders back to Dispatch Ready. Returns what was recorded."""
    from api.modules.fulfillment.order.models import OrderState

    ids = sorted({int(it.get('supply_sheet_id')) for it in (items or [])})
    if not ids:
        raise SheetReturnError('Choose at least one invoice that came back.')
    rows = _returnable(company_ids, f'AND s.supply_sheet_id IN ({_in(ids)})', ids)
    if len(rows) != len(ids):
        raise SheetReturnError('Some of the chosen invoices have already come back or are no longer '
                               'dispatched — refresh and choose again.')
    if len({(r['warehouse_id'], r['sheet_number']) for r in rows}) != 1:
        raise SheetReturnError('The chosen invoices are on more than one supply sheet — record one '
                               'sheet at a time.')
    cases = _cases(items, rows)
    pids = [r['potential_order_id'] for r in rows]
    if len(set(pids)) != len(pids):
        raise SheetReturnError('An invoice is chosen twice.')
    now = datetime.utcnow()

    st = OrderState.find_by_name('Dispatch Ready')
    if not st:
        st = OrderState(state_name='Dispatch Ready', description='Order is ready for dispatch')
        st.save()

    with mysql_manager.get_cursor() as c:
        c.execute(f"""UPDATE potential_order SET status = 'Dispatch Ready', updated_at = %s
                       WHERE potential_order_id IN ({_in(pids)}) AND status = 'Completed'""",
                  (now, *pids))
        if c.rowcount != len(pids):
            raise SheetReturnError('Some of these invoices were changed by someone else just now — '
                                   'refresh and choose again.')
        c.execute(f"""UPDATE `order` SET status = 'Dispatch Ready', dispatched_date = NULL, updated_at = %s
                       WHERE potential_order_id IN ({_in(pids)})""", (now, *pids))
        c.executemany("""INSERT INTO order_state_history (potential_order_id, state_id, changed_by, changed_at)
                         VALUES (%s, %s, %s, %s)""", [(pid, st.state_id, user_id, now) for pid in pids])
        c.executemany(
            """INSERT INTO supply_sheet_return
                   (supply_sheet_id, sheet_number, potential_order_id, invoice_number, company_id,
                    warehouse_id, cases, returned_by, returned_by_name, returned_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(r['supply_sheet_id'], r['sheet_number'], r['potential_order_id'], r['invoice_number'],
              r['company_id'], r['warehouse_id'], cases[r['supply_sheet_id']], user_id,
              (user_name or '')[:100], now) for r in rows])

    logger.info('Supply sheet return recorded; orders back to Dispatch Ready', extra={
        'supply_sheet': rows[0]['sheet_number'], 'potential_order_ids': pids, 'user_id': user_id})
    return {'sheet_number': rows[0]['sheet_number'],
            'invoices': [{'invoice_number': r['invoice_number'], 'cases': cases[r['supply_sheet_id']]}
                         for r in rows]}


def recent(company_ids, limit=50):
    """The latest returns recorded, newest first."""
    if company_ids is not None and not company_ids:
        return []
    scope, params = _scope(company_ids, 'r')
    rows = mysql_manager.execute_query(
        f"""SELECT r.return_id, r.sheet_number, r.invoice_number, r.cases, r.returned_by_name,
                   r.returned_at, s.cases AS sheet_cases, po.purchaser_name, d.name AS dealer_name
              FROM supply_sheet_return r
              JOIN supply_sheet_issue s ON s.supply_sheet_id = r.supply_sheet_id
              JOIN potential_order po ON po.potential_order_id = r.potential_order_id
              LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
             WHERE 1=1 {scope}
             ORDER BY r.return_id DESC LIMIT %s""", (*params, int(limit))) or []
    return [{'return_id': r['return_id'], 'sheet_number': r['sheet_number'], 'party': _party(r),
             'invoice_number': r['invoice_number'], 'cases': r['cases'], 'sheet_cases': r['sheet_cases'],
             'returned_by': r['returned_by_name'],
             'returned_at': r['returned_at'].isoformat() + 'Z' if r['returned_at'] else None}
            for r in rows]


def returned_cases(potential_order_ids):
    """{potential_order_id: (cases, sheet_number)} — each order's latest return."""
    ids = list(potential_order_ids)
    if not ids:
        return {}
    rows = mysql_manager.execute_query(
        f"""SELECT potential_order_id, cases, sheet_number FROM supply_sheet_return
             WHERE potential_order_id IN ({_in(ids)}) ORDER BY return_id""", tuple(ids)) or []
    return {r['potential_order_id']: (r['cases'], r['sheet_number']) for r in rows}

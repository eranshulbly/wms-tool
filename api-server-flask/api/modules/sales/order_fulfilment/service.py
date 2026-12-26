# -*- encoding: utf-8 -*-
"""Order Fulfilment service (Ebco): the open DMS orders, from the Order vs Fulfilment
report (Dealer Monthly Sales' upload, ds_order_line), against the stock in the DMS
Inventory Report (TAT Check's upload, tat_inventory). The rules are in rules.py.

  of_order_hold   orders put on hold on the page: they take no stock until released
  of_order_mark   orders marked to fulfil on the page: they take their stock first (what
                  the stock gave them when marked) until DMS shows them billed — the next
                  Order vs Fulfilment upload has the order fulfilled, or more of it
                  fulfilled than when it was marked — or they are unmarked
"""

import json

from api.core.logging import get_logger
from api.shared.db_manager import mysql_manager
from api.modules.sales.dealer_sales.schema import ensure_tables
from api.modules.sales.order_fulfilment import rules as R


logger = get_logger(__name__)


class OrderFulfilmentError(Exception):
    pass


HOLD_DDL = """
CREATE TABLE IF NOT EXISTS of_order_hold (
    company_id   INT NOT NULL,
    order_id     VARCHAR(32)  NOT NULL,
    held_by      VARCHAR(100) NOT NULL DEFAULT '',
    held_on      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (company_id, order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""
_HOLD_READY = False


def _ensure_hold_table():
    global _HOLD_READY
    if not _HOLD_READY:
        mysql_manager.execute_query(HOLD_DDL, fetch=False)
        _HOLD_READY = True


def holds(company_id):
    """{order_id: {held_by, held_on}} for the orders on hold."""
    _ensure_hold_table()
    rows = mysql_manager.execute_query(
        'SELECT order_id, held_by, held_on FROM of_order_hold WHERE company_id = %s', (company_id,)) or []
    return {str(r['order_id']): {'held_by': r['held_by'],
                                 # MySQL CURRENT_TIMESTAMP is UTC: sent marked as UTC
                                 'held_on': r['held_on'].isoformat() + 'Z' if r['held_on'] else None}
            for r in rows}


def set_hold(company_id, order_id, hold, user):
    """Put an order on hold (it takes no stock) or release it."""
    order_id = str(order_id or '').strip()
    if not order_id:
        raise OrderFulfilmentError('No order given.')
    _ensure_hold_table()
    if hold:
        mysql_manager.execute_query(
            """INSERT INTO of_order_hold (company_id, order_id, held_by) VALUES (%s, %s, %s)
               ON DUPLICATE KEY UPDATE held_by = VALUES(held_by), held_on = CURRENT_TIMESTAMP""",
            (company_id, order_id, (user or '')[:100]), fetch=False)
    else:
        mysql_manager.execute_query('DELETE FROM of_order_hold WHERE company_id = %s AND order_id = %s',
                                    (company_id, order_id), fetch=False)
    return {'order_id': order_id, 'held': bool(hold)}


MARK_DDL = """
CREATE TABLE IF NOT EXISTS of_order_mark (
    company_id        INT NOT NULL,
    order_id          VARCHAR(32)  NOT NULL,
    quantities        TEXT NOT NULL,
    fulfilled_at_mark DECIMAL(14,2) NOT NULL DEFAULT 0,
    marked_by         VARCHAR(100) NOT NULL DEFAULT '',
    marked_on         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (company_id, order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""
_MARK_READY = False


def _ensure_mark_table():
    global _MARK_READY
    if not _MARK_READY:
        mysql_manager.execute_query(MARK_DDL, fetch=False)
        _MARK_READY = True


def _iso(ts):
    # MySQL CURRENT_TIMESTAMP is UTC: sent marked as UTC
    return ts.isoformat() + 'Z' if ts else None


def _fulfilled(company_id, order_ids):
    """{order_id: (fulfilled pieces of all its lines, open?)} as the last upload has them."""
    if not order_ids:
        return {}
    rows = mysql_manager.execute_query(
        f"""SELECT order_id, SUM(fulfilled_qty) AS f,
                   MAX(order_state IN ({', '.join(['%s'] * len(R.OPEN_STATES))})) AS is_open
            FROM ds_order_line WHERE company_id = %s
              AND order_id IN ({', '.join(['%s'] * len(order_ids))}) GROUP BY order_id""",
        (*R.OPEN_STATES, company_id, *order_ids)) or []
    return {str(r['order_id']): (float(r['f'] or 0), bool(r['is_open'])) for r in rows}


def marks(company_id):
    """The orders marked to fulfil, in the order they were marked: [{order_id, quantities
    {sku code: pieces}, marked_by, marked_on}]. A mark DMS has since billed is cleared here
    first: its order is no longer open, or more of it is fulfilled than when it was marked
    (the uploads then show that stock gone, so keeping the mark would count it twice)."""
    _ensure_mark_table()
    rows = mysql_manager.execute_query(
        """SELECT order_id, quantities, fulfilled_at_mark, marked_by, marked_on FROM of_order_mark
           WHERE company_id = %s ORDER BY marked_on, order_id""", (company_id,)) or []
    now = _fulfilled(company_id, [str(r['order_id']) for r in rows])
    out, billed = [], []
    for r in rows:
        oid = str(r['order_id'])
        fulfilled, is_open = now.get(oid, (0.0, False))
        if not is_open or fulfilled > float(r['fulfilled_at_mark'] or 0) + 1e-6:
            billed.append(oid)
            continue
        out.append({'order_id': oid, 'quantities': json.loads(r['quantities'] or '{}'),
                    'marked_by': r['marked_by'], 'marked_on': _iso(r['marked_on'])})
    if billed:
        mysql_manager.execute_query(
            f"DELETE FROM of_order_mark WHERE company_id = %s AND order_id IN ({', '.join(['%s'] * len(billed))})",
            (company_id, *billed), fetch=False)
    return out


def set_mark(company_id, order_id, mark, user):
    """Mark an order to fulfil — it keeps what the stock gives it now, ahead of every other
    order — or unmark it. Only an order the stock can fill, completely or in part."""
    order_id = str(order_id or '').strip()
    if not order_id:
        raise OrderFulfilmentError('No order given.')
    _ensure_mark_table()
    if not mark:
        mysql_manager.execute_query('DELETE FROM of_order_mark WHERE company_id = %s AND order_id = %s',
                                    (company_id, order_id), fetch=False)
        return {'order_id': order_id, 'marked': False}
    lines, stock = _inputs(company_id)
    current = marks(company_id)
    if any(m['order_id'] == order_id for m in current):
        return {'order_id': order_id, 'marked': True}
    orders, _ = R.allocate(R.open_orders(lines), stock, holds(company_id),
                           [(m['order_id'], m['quantities']) for m in current])
    o = next((o for o in orders if str(o['order_id']) == order_id), None)
    if o is None:
        raise OrderFulfilmentError(f'Order {order_id} is not open.')
    if o['status'] not in (R.FULL, R.PARTIAL):
        raise OrderFulfilmentError(f'Order {order_id} has nothing in stock to fulfil'
                                   + (' (it is on hold)' if o['status'] == R.HELD else '') + '.')
    qty = {}
    for l in o['lines']:
        if l['fill'] > 0:
            qty[l['sku_code']] = qty.get(l['sku_code'], 0.0) + l['fill']
    fulfilled, _open = _fulfilled(company_id, [order_id]).get(order_id, (0.0, True))
    mysql_manager.execute_query(
        """INSERT INTO of_order_mark (company_id, order_id, quantities, fulfilled_at_mark, marked_by)
           VALUES (%s, %s, %s, %s, %s)""",
        (company_id, order_id, json.dumps(qty), fulfilled, (user or '')[:100]), fetch=False)
    return {'order_id': order_id, 'marked': True, 'quantities': qty}


def ebco_company_id():
    from api.modules.procurement.po_builder import service as pob
    try:
        return pob.ebco_company_id()
    except pob.PoBuilderError as e:
        raise OrderFulfilmentError(str(e))


def _inputs(company_id):
    """(open order lines, {sku code: pieces in stock}) as the last uploads have them."""
    ensure_tables()
    lines = mysql_manager.execute_query(
        f"""SELECT order_id, order_date, order_state, outlet_id, outlet_name, district, sku_code, sku_name,
                   order_qty, fulfilled_qty, order_amount
            FROM ds_order_line WHERE company_id = %s
              AND order_state IN ({', '.join(['%s'] * len(R.OPEN_STATES))})""",
        (company_id, *R.OPEN_STATES)) or []
    # Orders stored before the report's quantities were kept have none: they cannot be
    # checked against stock until the report is uploaded again.
    if lines and not any(float(l['order_qty'] or 0) for l in lines):
        raise OrderFulfilmentError('The open orders here were uploaded before quantities were kept — upload '
                                   'the Order vs Fulfilment report again.')
    # The town shown is the outlet's city in the Outlet Master; DMS's district is the order's
    # beat's (an outlet ordered on the Bareilly beat says BAREILLY whatever its own town).
    # Kept only for an outlet not in the Outlet Master.
    cities = {str(r['outlet_id']): r['city'] for r in mysql_manager.execute_query(
        """SELECT outlet_id, MIN(city) AS city FROM bo_outlet
            WHERE company_id = %s AND outlet_id <> '' AND city IS NOT NULL AND city <> ''
            GROUP BY outlet_id""", (company_id,)) or []}
    for l in lines:
        city = cities.get(str(l['outlet_id'] or ''))
        if city:
            l['district'] = ' '.join(city.split()).upper()
    stock_rows = mysql_manager.execute_query(
        'SELECT sku_code, SUM(stock_qty) AS qty FROM tat_inventory WHERE company_id = %s GROUP BY sku_code',
        (company_id,)) or []
    return lines, {r['sku_code']: float(r['qty'] or 0) for r in stock_rows}


def _outstanding():
    """Dealer Payments' outstanding of each dealer by DMS name key, and the Tally
    Outstanding's date (({}, None) when it cannot be worked out: the page still shows the
    orders, without the line)."""
    try:
        from api.modules.sales.dealer_payments import service as dp
        return dp.outstanding_names(dp.company_id())
    except Exception:
        logger.exception('order-fulfilment: dealer outstanding could not be read')
        return {}, None


def _executives(company_id):
    """{cleaned dealer name: DSR} as DSR Sale Summary places dealers ({} when it cannot be
    worked out: the page still shows the orders, without the name)."""
    try:
        from api.modules.sales.dealer_sales import service as ds
        return ds.dealer_executives(company_id)
    except Exception:
        logger.exception('order-fulfilment: dealer executives could not be read')
        return {}


def report(company_id):
    lines, stock = _inputs(company_id)
    outstanding, as_of = _outstanding()
    rep = build(lines, stock, holds(company_id), marks(company_id), outstanding)
    from api.modules.sales.dealer_sales import slab as SL
    execs = _executives(company_id)
    for d in rep['dealers']:
        d['dsr'] = execs.get(SL.clean_name(d['outlet_name']), '')
    return {**rep, 'outstanding_as_of': as_of.isoformat() if as_of else None}


def build(lines, stock, held=None, marked=None, outstanding=None):
    """The page's report: each dealer with its open orders, the stock check of each.
    `held` {order_id: {held_by, held_on}}: orders on hold, which take no stock; `marked`
    (marks()) the orders marked to fulfil, which take their stock first; `outstanding`
    {outlet name key: {total, over_days, oldest_days, pdcs}} (dealer_payments.service.
    outstanding_names): a dealer among them gets `outstanding` — its total outstanding,
    what is unpaid over 30 days and its credit cap and cap status (None: no bills in the
    Tally Outstanding and no cap), and `note` its Warning Dealers note (None: none)."""
    from api.modules.sales.beat_outstanding.parser import name_key
    outstanding = outstanding or {}
    held = held or {}
    marked = marked or []
    mark_of = {m['order_id']: m for m in marked}
    orders, _ = R.allocate(R.open_orders(lines), stock, held,
                           [(m['order_id'], m['quantities']) for m in marked])
    # The whole stock of each SKU, shown beside what this order gets of it (older and
    # marked orders take theirs first, so the two differ when they share a SKU).
    total = {}
    for c, q in stock.items():
        total[R._code(c)] = total.get(R._code(c), 0.0) + float(q or 0)
    # What the orders marked to fulfil take of each SKU: shown as gone from the stock at once
    # (an order's "available" is the stock less the marked orders' — less the OTHER marked
    # orders' for a marked order itself).
    taken = {}
    for o in orders:
        if o['status'] == R.MARKED:
            for l in o['lines']:
                c = R._code(l['sku_code'])
                taken[c] = taken.get(c, 0.0) + float(l['fill'] or 0)
    dealers = {}
    for o in orders:
        d = dealers.get(o['outlet_id'])
        if d is None:
            k = name_key(o['outlet_name'])
            w = outstanding.get(k)
            d = dealers[o['outlet_id']] = {
                'outlet_id': o['outlet_id'], 'outlet_name': o['outlet_name'], 'district': o['district'],
                'orders': [],
                'outstanding': {'total': float(w['total']), 'over_30': float(w['over_days']),
                                'oldest_days': w['oldest_days'],
                                'cap': float(w['cap']) if w.get('cap') is not None else None,
                                'cap_status': w.get('cap_status'),
                                'dms_only': bool(w.get('dms_only')),
                                'pdcs': [{'cheque_date': str(c['cheque_date']), 'amount': float(c['amount'])}
                                     for c in w['pdcs']]} if w and not w.get('note_only') else None,
                'note': ({'note': w['note'], 'note_by': w.get('note_by') or '',
                          'note_on': w['note_on'].isoformat() if w.get('note_on') else None}
                         if w and w.get('note') else None)}
        d['orders'].append({
            'order_id': o['order_id'], 'order_date': o['order_date'].isoformat(),
            'order_state': o['order_state'], 'status': o['status'], 'value': o['value'],
            'fill_value': o['fill_value'], 'line_count': len(o['lines']), 'lines_full': o['lines_full'],
            'hold': held.get(str(o['order_id'])),
            'mark': ({'marked_by': mark_of[str(o['order_id'])]['marked_by'],
                      'marked_on': mark_of[str(o['order_id'])]['marked_on'],
                      'position': marked.index(mark_of[str(o['order_id'])]) + 1}
                     if o['status'] == R.MARKED else None),
            'lines': [{'sku_code': l['sku_code'], 'sku_name': l['sku_name'], 'need': l['need'],
                       'fill': l['fill'], 'short': l['short'], 'in_stock': max(0.0, round(
                           total.get(R._code(l['sku_code']), 0.0) - taken.get(R._code(l['sku_code']), 0.0)
                           + (float(l['fill'] or 0) if o['status'] == R.MARKED else 0.0), 3))}
                      for l in o['lines']]})
    for d in dealers.values():
        d['full'] = sum(1 for o in d['orders'] if o['status'] == R.FULL)
        d['partial'] = sum(1 for o in d['orders'] if o['status'] == R.PARTIAL)
        d['full_value'] = round(sum(o['value'] for o in d['orders'] if o['status'] == R.FULL), 2)
    out = sorted(dealers.values(), key=lambda d: (-d['full'], -d['full_value'], -d['partial'],
                                                  d['outlet_name'].lower()))
    count = lambda s: sum(1 for o in orders if o['status'] == s)  # noqa: E731
    return {'dealers': out, 'stock_skus': sum(1 for q in stock.values() if q > 0),
            'counts': {R.FULL: count(R.FULL), R.PARTIAL: count(R.PARTIAL), R.NONE: count(R.NONE),
                       R.HELD: count(R.HELD), R.MARKED: count(R.MARKED)},
            'marked_value': round(sum(o['fill_value'] for o in orders if o['status'] == R.MARKED), 2),
            'full_value': round(sum(o['value'] for o in orders if o['status'] == R.FULL), 2)}


# -*- encoding: utf-8 -*-
"""Order Fulfilment service (Ebco): the open DMS orders, from the Order vs Fulfilment
report (Dealer Monthly Sales' upload, ds_order_line), against the stock in the DMS
Inventory Report (TAT Check's upload, tat_inventory). The rules are in rules.py.

  of_order_hold   orders put on hold on the page: they take no stock until released
"""

from api.shared.db_manager import mysql_manager
from api.modules.sales.dealer_sales.schema import ensure_tables
from api.modules.sales.order_fulfilment import rules as R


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


def ebco_company_id():
    from api.modules.procurement.po_builder import service as pob
    try:
        return pob.ebco_company_id()
    except pob.PoBuilderError as e:
        raise OrderFulfilmentError(str(e))


def report(company_id):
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
    stock_rows = mysql_manager.execute_query(
        'SELECT sku_code, SUM(stock_qty) AS qty FROM tat_inventory WHERE company_id = %s GROUP BY sku_code',
        (company_id,)) or []
    return build(lines, {r['sku_code']: float(r['qty'] or 0) for r in stock_rows}, holds(company_id))


def build(lines, stock, held=None):
    """The page's report: each dealer with its open orders, the stock check of each.
    `held` {order_id: {held_by, held_on}}: orders on hold, which take no stock."""
    held = held or {}
    orders, _ = R.allocate(R.open_orders(lines), stock, held)
    dealers = {}
    for o in orders:
        d = dealers.setdefault(o['outlet_id'], {'outlet_id': o['outlet_id'], 'outlet_name': o['outlet_name'],
                                                'district': o['district'], 'orders': []})
        d['orders'].append({
            'order_id': o['order_id'], 'order_date': o['order_date'].isoformat(),
            'order_state': o['order_state'], 'status': o['status'], 'value': o['value'],
            'fill_value': o['fill_value'], 'line_count': len(o['lines']), 'lines_full': o['lines_full'],
            'hold': held.get(str(o['order_id'])),
            'lines': [{'sku_code': l['sku_code'], 'sku_name': l['sku_name'], 'need': l['need'],
                       'fill': l['fill'], 'short': l['short']}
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
                       R.HELD: count(R.HELD)},
            'full_value': round(sum(o['value'] for o in orders if o['status'] == R.FULL), 2)}


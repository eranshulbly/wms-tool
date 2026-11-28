# -*- encoding: utf-8 -*-
"""Order Fulfilment service (Ebco): the open DMS orders, from the Order vs Fulfilment
report (Dealer Monthly Sales' upload, ds_order_line), against the stock in the DMS
Inventory Report (TAT Check's upload, tat_inventory). The rules are in rules.py."""

from api.shared.db_manager import mysql_manager
from api.modules.sales.dealer_sales.schema import ensure_tables
from api.modules.sales.order_fulfilment import rules as R


class OrderFulfilmentError(Exception):
    pass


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
    return build(lines, {r['sku_code']: float(r['qty'] or 0) for r in stock_rows})


def build(lines, stock):
    """The page's report: each dealer with its open orders, the stock check of each."""
    orders, _ = R.allocate(R.open_orders(lines), stock)
    dealers = {}
    for o in orders:
        d = dealers.setdefault(o['outlet_id'], {'outlet_id': o['outlet_id'], 'outlet_name': o['outlet_name'],
                                                'district': o['district'], 'orders': []})
        d['orders'].append({
            'order_id': o['order_id'], 'order_date': o['order_date'].isoformat(),
            'order_state': o['order_state'], 'status': o['status'], 'value': o['value'],
            'fill_value': o['fill_value'], 'line_count': len(o['lines']), 'lines_full': o['lines_full'],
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
            'counts': {R.FULL: count(R.FULL), R.PARTIAL: count(R.PARTIAL), R.NONE: count(R.NONE)},
            'full_value': round(sum(o['value'] for o in orders if o['status'] == R.FULL), 2)}


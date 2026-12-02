# -*- encoding: utf-8 -*-
"""Order Fulfilment rules (rules.py). The sample reports are data files, not in git:
their test skips without them (OF_INVENTORY, OF_ORDERS = paths to the two .csv)."""

import csv
import io
import os
from datetime import date

import pytest

from api.modules.sales.order_fulfilment import rules as R


def _line(oid, d, code, qty, done=0, state='accepted', outlet='1', amount=None):
    return {'order_id': oid, 'order_date': d, 'order_state': state, 'outlet_id': outlet,
            'outlet_name': f'Dealer {outlet}', 'district': 'X', 'sku_code': code, 'sku_name': '',
            'order_qty': qty, 'fulfilled_qty': done, 'order_amount': qty if amount is None else amount}


D1, D2, D3 = date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 3)


def test_only_open_orders_and_what_they_still_need():
    orders = R.open_orders([
        _line('1', D1, 'A', 10, 4, 'partialfulfilled', amount=1180),
        _line('1', D1, 'B', 5, 5, 'partialfulfilled'),       # done
        _line('2', D1, 'A', 3, state='fulfilled'),
        _line('3', D1, 'A', 3, state='rejected'),
    ])
    assert list(orders) == ['1']
    assert orders['1']['lines'] == [{'sku_code': 'A', 'sku_name': '', 'need': 6.0, 'value': 708.0}]


def test_oldest_full_order_takes_the_stock_first():
    orders = R.open_orders([_line('11', D2, 'A', 5), _line('10', D1, 'A', 5), _line('10', D1, 'B', 1)])
    out, left = R.allocate(orders, {'a': 6, 'B': 1})
    assert [(o['order_id'], o['status']) for o in out] == [('10', R.FULL), ('11', R.PARTIAL)]
    assert out[1]['lines'][0]['fill'] == 1 and out[1]['lines'][0]['short'] == 4
    assert left == {'A': 0, 'B': 0}


def test_a_later_order_is_full_when_an_older_one_cannot_be():
    # the older order is short of B, so it does not hold A back from the later one
    orders = R.open_orders([_line('1', D1, 'A', 5), _line('1', D1, 'B', 2), _line('2', D2, 'A', 5)])
    out, _ = R.allocate(orders, {'A': 5, 'B': 1})
    assert [(o['order_id'], o['status']) for o in out] == [('1', R.PARTIAL), ('2', R.FULL)]
    a, b = out[0]['lines']
    assert (a['fill'], a['short'], b['fill'], b['short']) == (0, 5, 1, 1)


def test_an_order_on_hold_takes_nothing_and_frees_its_stock():
    # order 10 would take all of A; on hold, order 11 gets it instead
    orders = R.open_orders([_line('10', D1, 'A', 5), _line('11', D2, 'A', 5)])
    out, left = R.allocate(orders, {'A': 5}, held={'10'})
    assert [(o['order_id'], o['status']) for o in out] == [('10', R.HELD), ('11', R.FULL)]
    assert (out[0]['lines'][0]['fill'], out[0]['lines'][0]['short']) == (0.0, 5.0)
    assert out[0]['fill_value'] == 0 and left == {'A': 0}


def test_nothing_in_stock_and_order_numbers_sort_as_numbers():
    orders = R.open_orders([_line('9', D3, 'Z', 1), _line('10', D3, 'Z', 1)])
    out, _ = R.allocate(orders, {})
    assert [(o['order_id'], o['status']) for o in out] == [('9', R.NONE), ('10', R.NONE)]


@pytest.mark.skipif(not (os.path.exists(os.environ.get('OF_INVENTORY', '')) and
                         os.path.exists(os.environ.get('OF_ORDERS', ''))), reason='sample reports not available')
def test_sample_reports():
    from api.modules.sales.dealer_sales import parser as DP
    from api.modules.sales.tat_check import parser as TP
    with open(os.environ['OF_ORDERS'], 'rb') as f:
        lines, _, _ = DP.parse(f.read(), 'orders.csv')
    with open(os.environ['OF_INVENTORY'], 'rb') as f:
        inv, _ = TP.parse_inventory(f.read(), 'inventory.csv')
    out, _ = R.allocate(R.open_orders(lines), {r['sku_code']: r['stock_qty'] for r in inv['inventory']})
    status = [o['status'] for o in out]
    assert len(out) == 91 and status.count(R.FULL) == 5
    assert {o['order_id'] for o in out if o['status'] == R.FULL} == {'14730', '18516', '19500', '20471', '20623'}

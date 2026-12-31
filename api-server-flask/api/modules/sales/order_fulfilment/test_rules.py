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


def test_unmarked_orders_take_no_stock_so_both_can_be_full():
    # 22735 / 25199: 8 in stock; the older order needs 8, the newer 2 — both can be filled
    orders = R.open_orders([_line('11', D2, 'A', 2), _line('11', D2, 'B', 1), _line('10', D1, 'A', 8)])
    out, left = R.allocate(orders, {'a': 8, 'B': 1})
    assert [(o['order_id'], o['status']) for o in out] == [('10', R.FULL), ('11', R.FULL)]
    assert out[1]['lines'][0]['fill'] == 2 and out[1]['lines'][0]['short'] == 0
    assert left == {'A': 8, 'B': 1}                  # nothing taken


def test_partial_and_none_against_the_stock():
    orders = R.open_orders([_line('1', D1, 'A', 5), _line('1', D1, 'B', 2), _line('2', D2, 'C', 5)])
    out, _ = R.allocate(orders, {'A': 5, 'B': 1})
    assert [(o['order_id'], o['status']) for o in out] == [('1', R.PARTIAL), ('2', R.NONE)]
    a, b = out[0]['lines']
    assert (a['fill'], a['short'], b['fill'], b['short']) == (5, 0, 1, 1)
    assert out[0]['lines_full'] == 1


def test_an_order_on_hold_gets_nothing():
    orders = R.open_orders([_line('10', D1, 'A', 5), _line('11', D2, 'A', 5)])
    out, left = R.allocate(orders, {'A': 5}, held={'10'})
    assert [(o['order_id'], o['status']) for o in out] == [('10', R.HELD), ('11', R.FULL)]
    assert (out[0]['lines'][0]['fill'], out[0]['lines'][0]['short']) == (0.0, 5.0)
    assert out[0]['fill_value'] == 0 and left == {'A': 5}


def test_a_marked_order_takes_its_marked_stock_first_in_mark_order():
    # 19598 / 20986: the older order would take 20 of A; marked, the newer one gets 42
    orders = R.open_orders([_line('1', D1, 'A', 20), _line('1', D1, 'B', 3),
                            _line('2', D2, 'A', 80), _line('2', D2, 'C', 6), _line('3', D3, 'C', 6)])
    out, left = R.allocate(orders, {'A': 42, 'C': 6}, marked=[('2', {'A': 42, 'C': 6})])
    st = {o['order_id']: o for o in out}
    assert {k: o['status'] for k, o in st.items()} == {'1': R.NONE, '2': R.MARKED, '3': R.NONE}
    assert [(l['fill'], l['short']) for l in st['2']['lines']] == [(42, 38), (6, 0)]
    assert left == {'A': 0, 'C': 0}                 # the mark takes it: nothing left for the others


def test_a_mark_takes_no_more_than_marked_nor_than_the_stock_has_now():
    orders = R.open_orders([_line('1', D1, 'A', 10), _line('2', D2, 'A', 10)])
    # marked when 4 were in stock: 10 in stock now, it still takes 4, the rest go on
    out, left = R.allocate(orders, {'A': 10}, marked=[('2', {'a': 4})])
    st = {o['order_id']: o for o in out}
    assert (st['2']['status'], st['2']['lines'][0]['fill']) == (R.MARKED, 4)
    assert (st['1']['status'], st['1']['lines'][0]['fill']) == (R.PARTIAL, 6)     # what the mark leaves
    # two marks, the first marked first: with 5 in stock the second gets what is left
    out, _ = R.allocate(R.open_orders([_line('1', D1, 'A', 10), _line('2', D2, 'A', 10)]), {'A': 5},
                        marked=[('2', {'A': 4}), ('1', {'A': 4})])
    st = {o['order_id']: o for o in out}
    assert (st['2']['lines'][0]['fill'], st['1']['lines'][0]['fill']) == (4, 1)


def test_a_mark_for_an_order_no_longer_open_is_ignored():
    out, left = R.allocate(R.open_orders([_line('1', D1, 'A', 5)]), {'A': 5}, marked=[('9', {'A': 5})])
    assert out[0]['status'] == R.FULL and left == {'A': 5}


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

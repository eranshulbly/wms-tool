# -*- encoding: utf-8 -*-
"""FIFO cost of sales (fifo.py) and the invoice margin it feeds (executive_monthly._cost_into)."""

from collections import defaultdict
from datetime import date

import pytest

from api.modules.sales.dealer_sales import executive_monthly as EM
from api.modules.sales.dealer_sales import fifo


def grn(sku, qty, value, on, bill='B1', approved=True):
    return {'sku_code': sku, 'qty_approved': qty, 'stock_value': value, 'uploaded_date': on,
            'approved_date': on if approved else None, 'bill_no': bill}


def sale(oid, sku, qty, on, bill='INV-1'):
    return {'order_id': oid, 'sku_id': sku, 'sku_code': sku, 'fulfilled_qty': qty, 'fulfilled_date': on,
            'bill_no': bill}


RATES = {'A': 18.0}


def test_oldest_lot_first_then_next_gst_taken_off():
    lots = [grn('A', 10, 1180, date(2026, 10, 1)), grn('A', 10, 2360, date(2026, 10, 5), 'B2')]
    out = fifo.cost_lines([sale('1', 'A', 15, date(2026, 10, 9))], lots, RATES, {})
    cost, units = out[('1', 'A')]
    assert cost == pytest.approx(10 * 100 + 5 * 200)       # 1180/10/1.18 = 100, then 200
    assert units == {'grn': 15}


def test_sales_in_invoice_order_use_up_lots():
    lots = [grn('A', 10, 1180, date(2026, 10, 1)), grn('A', 10, 2360, date(2026, 10, 5), 'B2')]
    out = fifo.cost_lines([sale('2', 'A', 5, date(2026, 10, 9)), sale('1', 'A', 8, date(2026, 10, 8))],
                          lots, RATES, {})
    assert out[('1', 'A')][0] == pytest.approx(800)
    assert out[('2', 'A')][0] == pytest.approx(2 * 100 + 3 * 200)


def test_lot_not_in_stock_yet_or_unapproved_uses_fallback():
    lots = [grn('A', 10, 1180, date(2026, 10, 20)), grn('A', 10, 1180, date(2026, 10, 1), approved=False)]
    out = fifo.cost_lines([sale('1', 'A', 4, date(2026, 10, 9))], lots, RATES, {'A': (90.0, 'invoice')})
    assert out[('1', 'A')] == (pytest.approx(360), {'invoice': 4})


def test_no_lot_no_fallback_is_uncosted():
    out = fifo.cost_lines([sale('1', 'Z', 3, date(2026, 10, 9))], [], RATES, {})
    assert out[('1', 'Z')] == (0.0, {'none': 3})


def test_lines_worth_more_than_invoice_scaled_down():
    into, src = defaultdict(float), defaultdict(float)
    # the order lines say 2000 (cost 1200) — a bill and its duplicate added together
    EM._cost_into(into, src, 1000, [(2000, 1200, {'grn': 20})])
    assert into['margin'] == pytest.approx(1000 - 600)
    assert into['costed'] == pytest.approx(1000)
    assert into['uncosted'] == pytest.approx(0)


def test_invoice_bigger_than_its_lines_rest_uncosted():
    into, src = defaultdict(float), defaultdict(float)
    EM._cost_into(into, src, 1000, [(400, 300, {'grn': 4})])
    assert into['margin'] == pytest.approx(100)
    assert into['costed'] == pytest.approx(400)
    assert into['uncosted'] == pytest.approx(600)
    assert src['none'] == pytest.approx(600)


def test_invoice_without_order_lines_is_uncosted():
    into, src = defaultdict(float), defaultdict(float)
    EM._cost_into(into, src, 500, [])
    assert (into['margin'], into['costed'], into['uncosted']) == (0, 0, 500)


def _line(oid, sku, qty, value, on, bill):
    return {**sale(oid, sku, qty, on, bill), 'fulfilled_ex_gst': value, 'order_date': on}


def test_duplicated_quantity_uses_up_only_what_the_invoice_billed():
    lots = [grn('A', 10, 1180, date(2026, 10, 1)), grn('A', 10, 2360, date(2026, 10, 2), 'B2')]
    lines = [_line('1', 'A', 20, 3000, date(2026, 10, 9), 'INV-1'),     # really 10 units: 1500
             _line('2', 'A', 5, 750, date(2026, 10, 10), 'INV-2')]
    invoices = [{'bill_no': 'INV-1', 'status': 'Active', 'taxable_value': 1500},
                {'bill_no': 'INV-2', 'status': 'Active', 'taxable_value': 750}]
    out = fifo.cost_lines(lines, lots, RATES, {}, invoices)
    assert out[('1', 'A')][0] == pytest.approx(2000)    # 10 units at 100, for all 20 of the line
    assert out[('2', 'A')][0] == pytest.approx(1000)    # next lot: 5 at 200


def test_cancelled_bill_uses_up_nothing():
    lots = [grn('A', 10, 1180, date(2026, 10, 1))]
    lines = [_line('1', 'A', 10, 1500, date(2026, 10, 9), 'INV-1'), _line('2', 'A', 10, 1500, date(2026, 10, 9), 'INV-2')]
    invoices = [{'bill_no': 'INV-1', 'status': 'Cancelled', 'taxable_value': 1500},
                {'bill_no': 'INV-2', 'status': 'Active', 'taxable_value': 1500}]
    out = fifo.cost_lines(lines, lots, RATES, {}, invoices)
    assert out[('1', 'A')] == (0.0, {'none': 10})
    assert out[('2', 'A')] == (pytest.approx(1000), {'grn': 10})


def test_return_goes_back_at_its_sale_cost():
    lots = [grn('A', 5, 590, date(2026, 10, 1)), grn('A', 10, 2360, date(2026, 10, 2), 'B2')]
    lines = [_line('1', 'A', 5, 750, date(2026, 10, 3), 'INV-1'), _line('2', 'A', 2, 300, date(2026, 10, 9), 'INV-2')]
    returns = [{'line_id': 'R1', 'return_date': date(2026, 10, 5), 'return_state': 'Approved', 'return_qty': 2,
                'bill_no': 'INV-1', 'sku_code': 'A'}]
    out = fifo.cost_lines(lines, lots, RATES, {}, (), returns)
    assert out[('return', 'R1')] == (pytest.approx(100), 'grn')
    # the returned units (5 Oct, at 100) come after the 2 Oct lot (200), oldest first
    assert out[('2', 'A')][0] == pytest.approx(400)


def test_return_takes_its_margin_off():
    on = date(2026, 10, 3)
    lines = [{'order_id': '1', 'order_date': on, 'order_state': 'fulfilled', 'outlet_id': 'O1',
              'outlet_name': 'Dealer', 'beat': '', 'sku_id': 'A', 'sku_code': 'A', 'sku_name': '',
              'order_amount': 1180, 'order_qty': 10, 'fulfilled_qty': 10, 'fulfilled_amount': 1180,
              'fulfilled_ex_gst': 1000, 'fulfilled_date': on, 'bill_no': 'INV-1'}]
    returns = [{'return_no': 'R', 'line_id': 'R1', 'outlet_id': 'O1', 'outlet_name': 'Dealer',
                'return_date': date(2026, 10, 20), 'return_state': 'Approved', 'return_qty': 2,
                'taxable_value': 200, 'bill_no': 'INV-1', 'sku_code': 'A'}]
    costs = {('1', 'A'): (700.0, {'grn': 10}), ('return', 'R1'): (70.0, 'grn')}
    rep = EM.build(lines, returns, [], {}, {'A': 18}, ['2026-10'], costs)
    t = rep['totals']
    assert t['margin'] == pytest.approx(300 - (200 - 140))
    assert t['costed'] == pytest.approx(800)


def test_freight_added_to_grn_and_fallback_cost():
    lots = [grn('A', 10, 1180, date(2026, 10, 1))]
    out = fifo.cost_lines([sale('1', 'A', 12, date(2026, 10, 9))], lots, RATES, {'A': (90.0, 'invoice')},
                          freight_pct=3.0)
    cost, units = out[('1', 'A')]
    assert cost == pytest.approx((10 * 100 + 2 * 90) * 1.03)
    assert units == {'grn': 10, 'invoice': 2}

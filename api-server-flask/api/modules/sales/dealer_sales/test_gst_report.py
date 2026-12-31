# -*- encoding: utf-8 -*-
"""The DMS GST Report (product-wise: each invoice's products) — parser.parse_invoice_lines —
and how Margin costs a bill from it (fifo.gst_report_lines, executive_monthly.build's
invoice_parts / covered)."""

from datetime import date

import pytest

from api.modules.sales.beat_outstanding.parser import ParseError
from api.modules.sales.dealer_sales import executive_monthly as EM
from api.modules.sales.dealer_sales import fifo
from api.modules.sales.dealer_sales import parser as P

HEAD = ('"Invoice_No","Type_Of_Sale","BillNo","Bill_Date","Retailer_Name","Reatiler_GST_No","Product_Name",'
        '"Product_Code","Billed_Qty","Selling_Rate","Net_Amt","IGST","IGST_Amt","CGST","CGST_Amt","SGST","SGST_Amt"\n')


def _csv(*rows):
    return ('﻿' + HEAD + ''.join(r + '\n' for r in rows)).encode('utf-8')


def test_taxable_value_is_net_amount_less_its_taxes():
    data = _csv(
        '"9950","Secondary","INV-763","2026-12-29","M/S PLY MAHAL","09DSB","Pro-Lift","PLBF-75C-AT","2","534.65",'
        '"1069.31","0.00","0.00","9.00","81.56","9.00","81.56"',
        '"9950","Secondary","INV-763","2026-12-29","M/S PLY MAHAL","09DSB","Pro-Lift","plbf-75c-at","1","534.65",'
        '"534.65","0.00","0.00","9.00","40.78","9.00","40.78"',
        '"3161","Secondary","INV-766","2026-12-28","CHALO","05AAG","Lift","WLSM-12-AT","1","3790.31",'
        '"3790.31","18.00","578.18","0.00","0.00","0.00","0.00"',
        '"","","","","","","","","82","52188.36","133600.43","108","4248.75","135","8065.47","135","8065.47"')
    lines, warnings, span = P.parse_invoice_lines(data, 'GSTReport.csv')
    by = {(l['bill_no'], l['sku_code']): l for l in lines}
    assert by[('INV-763', 'PLBF-75C-AT')]['qty'] == 3                       # the product's two rows added
    assert by[('INV-763', 'PLBF-75C-AT')]['taxable_value'] == pytest.approx(906.19 + 453.09)
    assert by[('INV-766', 'WLSM-12-AT')]['taxable_value'] == pytest.approx(3212.13)   # IGST taken off
    assert by[('INV-763', 'PLBF-75C-AT')]['gstin'] == '09DSB'
    assert warnings == []                                                    # the total row is passed over
    assert [d.isoformat() for d in span] == ['2026-12-28', '2026-12-29']


def test_a_row_with_no_product_is_skipped_with_a_warning():
    data = _csv('"1","Secondary","INV-1","2026-12-29","A","G","P","","1","1","1","0","0","0","0","0","0"',
                '"1","Secondary","INV-1","2026-12-29","A","G","P","X","1","1","118","0","0","9","9","9","9"')
    lines, warnings, _ = P.parse_invoice_lines(data, 'g.csv')
    assert [(l['sku_code'], l['taxable_value']) for l in lines] == [('X', 100.0)] and len(warnings) == 1


def test_another_report_is_refused():
    with pytest.raises(ParseError, match='GST Report'):
        P.parse_invoice_lines(b'Bill_No,Bill_Date\n1,2\n', 'g.csv')


EB = [{'se_name': 'S', 'beat_name': 'B1'}]
DAY = date(2026, 11, 2)


def _order_line(**k):
    base = dict(order_id='1', order_date=date(2026, 11, 1), order_state='fulfilled', outlet_id='7',
                outlet_name='A TRADERS', beat='B1', sku_id='9', sku_code='X', order_amount=118, fulfilled_amount=118,
                fulfilled_ex_gst=100, order_qty=1, fulfilled_qty=1, fulfilled_date=DAY, bill_no='INV-1')
    return {**base, **k}


def _invoice(bill, value, on=DAY):
    return dict(bill_no=bill, bill_date=on, outlet_id='7', outlet_name='A TRADERS', status='active',
                taxable_value=value)


def test_gst_report_lines_become_sales_on_their_bill_date():
    out = fifo.gst_report_lines([{'bill_no': 'inv-1', 'bill_date': DAY, 'sku_code': 'x', 'qty': 2,
                                  'taxable_value': 50}])
    assert out == [{'order_id': 'gst:INV-1', 'sku_id': 'X', 'sku_code': 'X', 'bill_no': 'INV-1',
                    'order_date': DAY, 'fulfilled_date': DAY, 'fulfilled_qty': 2.0, 'fulfilled_ex_gst': 50.0}]


def test_a_bill_in_the_gst_report_is_costed_from_its_lines_only():
    # INV-1 is ₹500; its order line is ₹100 (cost 60) — the GST Report has all ₹500 (cost 300)
    costs = {('1', '9'): (60.0, {'grn': 1.0})}
    parts = {'INV-1': [(500.0, 300.0, {'grn': 5.0})]}
    d = EM.build([_order_line()], [], EB, {}, {'X': 18}, '2026-11', costs, None, [_invoice('INV-1', 500)],
                 invoice_parts=parts, covered=lambda day: True)['sheets'][0]['dealers'][0]
    assert (d['fulfilled'], d['margin'], d['costed'], d['uncosted']) == (500, 200, 500, 0)
    # without the GST Report: its order line, the rest uncosted (as before)
    d = EM.build([_order_line()], [], EB, {}, {'X': 18}, '2026-11', costs, None,
                 [_invoice('INV-1', 500)])['sheets'][0]['dealers'][0]
    assert (d['margin'], d['costed'], d['uncosted']) == (40, 100, 400)


def test_on_a_gst_report_day_a_bill_missing_from_it_is_uncosted():
    costs = {('1', '9'): (60.0, {'grn': 1.0})}
    d = EM.build([_order_line()], [], EB, {}, {'X': 18}, '2026-11', costs, None, [_invoice('INV-1', 100)],
                 invoice_parts={}, covered=lambda day: day == DAY)['sheets'][0]['dealers'][0]
    assert (d['margin'], d['costed'], d['uncosted']) == (0, 0, 100)
    # a day the GST Report does not cover still uses the order lines
    d = EM.build([_order_line()], [], EB, {}, {'X': 18}, '2026-11', costs, None, [_invoice('INV-1', 100)],
                 invoice_parts={}, covered=lambda day: False)['sheets'][0]['dealers'][0]
    assert (d['margin'], d['costed'], d['uncosted']) == (40, 100, 0)


def test_gst_report_sales_use_up_grn_stock_and_returns_go_back_at_that_cost():
    grn = [{'sku_code': 'X', 'qty_approved': 10, 'stock_value': 1180, 'uploaded_date': date(2026, 11, 1),
            'approved_date': date(2026, 11, 1), 'bill_no': 'B1'}]
    sales = fifo.gst_report_lines([{'bill_no': 'INV-1', 'bill_date': DAY, 'sku_code': 'X', 'qty': 4,
                                    'taxable_value': 600}])
    ret = {'line_id': 'R1', 'return_date': date(2026, 11, 9), 'return_state': 'approved', 'return_qty': 1,
           'bill_no': 'INV-1', 'sku_code': 'X'}
    out = fifo.cost_lines(sales, grn, {'X': 18.0}, {}, [_invoice('INV-1', 600)], [ret])
    assert out[('gst:INV-1', 'X')] == (pytest.approx(400.0), {'grn': 4.0})
    assert out[('return', 'R1')] == (pytest.approx(100.0), 'grn')


def test_paise_left_uncosted_count_as_costed():
    # the GST Report lines come to the taxable value less 40 paise: rounding, not uncosted
    costs = {('1', '9'): (60.0, {'grn': 1.0})}
    parts = {'INV-1': [(99.6, 60.0, {'grn': 1.0})]}
    d = EM.build([_order_line()], [], EB, {}, {'X': 18}, '2026-11', costs, None, [_invoice('INV-1', 100)],
                 invoice_parts=parts, covered=lambda day: day == DAY)['sheets'][0]['dealers'][0]
    assert (d['costed'], d['uncosted']) == (100, 0)

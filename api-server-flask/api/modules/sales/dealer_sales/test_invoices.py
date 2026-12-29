# -*- encoding: utf-8 -*-
"""The DMS GST Secondary Sales Tax Report parser (parser.parse_invoices) and how Sales
Executive Monthly uses it for Fulfilled. With GST_SAMPLE set to a real export, it is
parsed too."""

import os
from datetime import date

import pytest

from api.modules.sales.beat_outstanding.parser import ParseError
from api.modules.sales.dealer_sales import executive_monthly as EM
from api.modules.sales.dealer_sales import parser as P

HEAD = ('Outlet_ID,Party_Name,GSTIN,Bill_Date,Bill_No,Invoice_Status,Reason,Taxable_Amt_5%,'
        'Taxable_Amt_18%,Total_Taxable_Amount,Final_Amount,HSN_Code\n')


def _csv(*rows):
    return ('﻿' + HEAD + ''.join(r + '\n' for r in rows)).encode('utf-8')


def test_invoices_are_read_with_status_and_taxable_value():
    data = _csv('6792,TALAN,G1,2026-11-14,INV-223,Active,,"6,166.72",636452.97,,757489.57,8302',
                '6792,TALAN,G1,2026-11-04,INV-174,Cancelled,Duplicate Invoice Created,0,13730.85,,16202.40,8302')
    inv, warnings, span = P.parse_invoices(data, 'g.csv')
    by = {i['bill_no']: i for i in inv}
    assert by['INV-223']['taxable_value'] == 642619.69 and by['INV-223']['status'] == 'active'
    assert by['INV-174']['status'] == 'cancelled' and by['INV-174']['reason'] == 'Duplicate Invoice Created'
    assert warnings == [] and [d.isoformat() for d in span] == ['2026-11-04', '2026-11-14']


def test_split_rows_add_up_and_a_repeated_row_counts_once():
    data = _csv('1,A,,2026-11-01,INV-1,Active,,100,0,,105,9403',
                '1,A,,2026-11-01,INV-1,Active,,0,200,,236,8302',
                '1,A,,2026-11-01,INV-1,Active,,0,200,,236,8302',
                '1,A,,,INV-2,Active,,0,1,,1,8302')
    inv, warnings, _ = P.parse_invoices(data, 'g.csv')
    assert [(i['bill_no'], i['taxable_value'], i['final_amount']) for i in inv] == [('INV-1', 300.0, 341.0)]
    assert len(warnings) == 1


def test_another_report_is_refused():
    with pytest.raises(ParseError, match='GST Secondary Sales Tax'):
        P.parse_invoices(b'OrderId,SKUID\n1,2\n', 'g.csv')


def _line(**k):
    base = dict(order_id='1', order_date=date(2026, 11, 1), order_state='fulfilled', outlet_id='7', outlet_name='A TRADERS',
                beat='B1', sku_id='9', sku_code='X', order_amount=118, fulfilled_amount=118, fulfilled_ex_gst=100,
                order_qty=1, fulfilled_qty=1, fulfilled_date=date(2026, 11, 2), bill_no='INV-1')
    return {**base, **k}


def test_fulfilled_comes_from_active_gst_invoices_and_unordered_returns_stay_on_ordered():
    lines = [_line()]
    invoices = [dict(bill_no='INV-1', bill_date=date(2026, 11, 2), outlet_id='7', outlet_name='A TRADERS',
                     status='active', taxable_value=500),          # 400 on it with no order line
                dict(bill_no='INV-0', bill_date=date(2026, 11, 2), outlet_id='7', outlet_name='A TRADERS',
                     status='cancelled', taxable_value=999)]
    returns = [dict(outlet_id='7', outlet_name='A TRADERS', return_date=date(2026, 11, 20), return_state='approved',
                    taxable_value=100, bill_no='INV-1', sku_code='X'),       # an ordered product
               dict(outlet_id='7', outlet_name='A TRADERS', return_date=date(2026, 11, 20), return_state='approved',
                    taxable_value=300, bill_no='INV-1', sku_code='Y')]       # invoiced without an order
    eb = [{'se_name': 'S', 'beat_name': 'B1'}]
    rep = EM.build(lines, returns, eb, {}, {'X': 18}, '2026-11', invoices=invoices)
    d = rep['sheets'][0]['dealers'][0]
    assert d['fulfilled'] == 500 and d['returns'] == 400 and d['net'] == 100
    assert d['ordered_gross'] == 100 and d['ordered'] == 0 and rep['unlinked_returns'] == 300
    assert rep['fulfilled_from'] == {'gst': ['2026-11'], 'orders': []}
    # a month with no GST invoice falls back to the order report
    rep = EM.build([_line(order_date=date(2026, 10, 1), fulfilled_date=date(2026, 10, 2))], [], eb, {}, {'X': 18},
                   '2026-10', invoices=invoices)
    assert rep['sheets'][0]['dealers'][0]['fulfilled'] == 100 and rep['fulfilled_from']['orders'] == ['2026-10']


_SAMPLE = os.environ.get('GST_SAMPLE', '')


@pytest.mark.skipif(not _SAMPLE, reason='GST_SAMPLE not set')
def test_sample_parses():
    with open(_SAMPLE, 'rb') as f:
        inv, warnings, _ = P.parse_invoices(f.read(), _SAMPLE)
    assert inv and not warnings


def test_unsupplied_lines_of_a_fulfilled_order_are_not_ordered():
    lines = [_line(), _line(sku_id='8', sku_code='Z', fulfilled_qty=0, fulfilled_amount=0, fulfilled_ex_gst=0,
                        fulfilled_date=None, bill_no=''),
             _line(order_id='2', order_state='placed', sku_code='Z', fulfilled_qty=0, fulfilled_amount=0,
                   fulfilled_ex_gst=0, fulfilled_date=None, bill_no='')]
    rep = EM.build(lines, [], [{'se_name': 'S', 'beat_name': 'B1'}], {}, {'X': 18, 'Z': 18}, '2026-11')
    assert rep['sheets'][0]['dealers'][0]['ordered_gross'] == 200     # the open order's line stays


def test_a_return_of_units_supplied_over_the_order_is_not_taken_off_ordered():
    # ordered 10, billed 20 (a duplicate bill), 10 returned: the order still stands
    lines = [_line(order_qty=10, fulfilled_qty=20, fulfilled_ex_gst=200, fulfilled_amount=236)]
    ret = lambda q, v: dict(return_no='SR-1', line_id=str(q), outlet_id='7', outlet_name='A TRADERS',
                            return_date=date(2026, 11, 20), return_state='approved', return_qty=q,
                            taxable_value=v, bill_no='INV-1', sku_code='X')
    eb = [{'se_name': 'S', 'beat_name': 'B1'}]
    d = EM.build(lines, [ret(10, 100)], eb, {}, {'X': 18}, '2026-11')['sheets'][0]['dealers'][0]
    assert d['ordered_gross'] == 100 and d['ordered'] == 100 and d['returns'] == 100
    # 14 returned: 10 use up the excess, 4 come off the order
    d = EM.build(lines, [ret(14, 140)], eb, {}, {'X': 18}, '2026-11')['sheets'][0]['dealers'][0]
    assert d['ordered'] == 60


def test_a_date_range_counts_only_its_days():
    eb = [{'se_name': 'S', 'beat_name': 'B1'}]
    lines = [_line(order_id='1', order_date=date(2026, 11, 3), fulfilled_date=date(2026, 11, 4)),
             _line(order_id='2', order_date=date(2026, 11, 20), fulfilled_date=date(2026, 11, 21)),
             _line(order_id='3', order_date=date(2026, 12, 2), fulfilled_date=date(2026, 12, 3))]
    whole = EM.build(lines, [], eb, {}, {'X': 18}, '2026-11')
    part = EM.build(lines, [], eb, {}, {'X': 18}, [], span=(date(2026, 11, 15), date(2026, 12, 5)))
    assert whole['totals']['ordered_gross'] == 200 and part['totals']['ordered_gross'] == 200
    assert part['months'] == ['2026-11', '2026-12'] and part['month_label'] == '15 Nov to 5 Dec 2026'
    assert (part['from'], part['to'], part['period_label']) == ('2026-11-15', '2026-12-05', '21 days')
    one = EM.build(lines, [], eb, {}, {'X': 18}, [], span=(date(2026, 11, 1), date(2026, 11, 30)))
    assert one['single'] and one['totals'] == whole['totals']        # a whole month is that month
    assert EM.build(lines, [], eb, {}, {'X': 18}, [], span=(date(2026, 11, 4), date(2026, 11, 19)))['totals']['ordered_gross'] == 0

# -*- encoding: utf-8 -*-
"""The DMS Order vs Fulfilment report parser. The sample report is a data file, not in git: its tests skip
without it (DS_SAMPLE=<path to the .csv>)."""

import os
from datetime import date

import pytest

from api.modules.sales.beat_outstanding.parser import ParseError
from api.modules.sales.dealer_sales import parser as P

SAMPLE = os.environ.get('DS_SAMPLE', '')

HEAD = ('"outletid","Outlet Name","District","OrderId","Order_Date","Order_State","SKUID",'
        '"Order Amount","Fulfilled Amount","Amount_Without_GST","GST","Fulfilled_Date"\n')


def _csv(*rows):
    return (HEAD + ''.join(','.join(f'"{c}"' for c in r) + '\n' for r in rows)).encode()


@pytest.mark.skipif(not os.path.exists(SAMPLE), reason='sample report not available')
def test_sample_report_parses_every_line():
    with open(SAMPLE, 'rb') as f:
        lines, warnings, (first, last) = P.parse(f.read(), os.path.basename(SAMPLE))
    assert len(lines) == 1140 and not warnings
    assert (first, last) == (date(2026, 9, 3), date(2026, 11, 20))
    assert {l['order_state'] for l in lines} == set(P.STATES) - {'orderclosed'}   # no closed order in it
    assert len({l['order_id'] for l in lines}) == 308


def test_parse_reads_lines_and_the_date_window():
    lines, warnings, span = P.parse(_csv(
        ('1', 'A Traders', 'Bareilly', '10', '2026-09-03', 'fulfilled', 's1', '1,180.00', '1180', '1000', '18.00', '2026-09-05'),
        ('1', 'A Traders', 'Bareilly', '10', '2026-09-03', 'fulfilled', 's2', '590', '', '', '', ''),
        ('2', 'B Stores', 'Rampur', '11', '2026-10-01', 'rejected', 's1', '500', '', '', '', ''),
    ), 'r.csv')
    assert not warnings and span == (date(2026, 9, 3), date(2026, 10, 1))
    assert [(l['order_id'], l['sku_id'], l['order_amount'], l['fulfilled_amount']) for l in lines] == [
        ('10', 's1', 1180.0, 1180.0), ('10', 's2', 590.0, 0.0), ('11', 's1', 500.0, 0.0)]
    assert (lines[0]['fulfilled_ex_gst'], lines[0]['gst_pct'], lines[0]['fulfilled_date']) == (
        1000.0, 18.0, date(2026, 9, 5))
    assert lines[1]['fulfilled_date'] is None


def test_parse_warns_and_skips_bad_rows_and_keeps_unknown_states():
    lines, warnings, _ = P.parse(_csv(
        ('1', 'A', '', '10', '', 'fulfilled', 's1', '1', '1', '1', '', ''),
        ('1', 'A', '', '11', '2026-09-03', 'onhold', 's1', '1', '', '', '', ''),
        ('1', 'A', '', '11', '2026-09-03', 'onhold', 's1', '2', '', '', '', ''),
    ), 'r.csv')
    assert [(l['order_id'], l['order_state'], l['order_amount']) for l in lines] == [('11', 'onhold', 2.0)]
    assert len(warnings) == 4


def test_parse_refuses_another_report():
    with pytest.raises(ParseError, match='Order vs Fulfilment'):
        P.parse(b'"Outlet Id","Outlet Name"\n"1","A"\n', 'outlets.csv')
    with pytest.raises(ParseError, match='No order line'):
        P.parse(HEAD.encode(), 'r.csv')
@pytest.mark.skipif(not os.path.exists(SAMPLE), reason='sample report not available')
def test_sample_report_keeps_the_product_and_quantities():
    with open(SAMPLE, 'rb') as f:
        lines, _, _ = P.parse(f.read(), os.path.basename(SAMPLE))
    first = next(l for l in lines if l['order_id'] == '11662')
    assert (first['sku_code'], first['sku_name'], first['category']) == (
        'PLC-10-SC-AT', 'PRO-LIFT 100N Soft Close - Anthracite', 'FG-General Hardware')
    assert (first['order_qty'], first['fulfilled_qty']) == (200.0, 0.0)
    assert all(l['sku_name'] for l in lines)


def test_a_closed_orders_unsupplied_lines_are_not_ordered():
    from api.modules.sales.dealer_sales import executive_monthly as EM
    supplied = {'order_state': 'orderclosed', 'fulfilled_qty': 2, 'fulfilled_amount': 1541.27}
    dropped = {'order_state': 'orderclosed', 'fulfilled_qty': 0, 'fulfilled_amount': 0}
    assert not EM._left_out(supplied) and EM._left_out(dropped)
    assert not EM._left_out({'order_state': 'partialfulfilled', 'fulfilled_qty': 0, 'fulfilled_amount': 0})
    lines, warnings, _span = P.parse(_csv(
        ('1', 'A Traders', 'Bareilly', '10', '2026-09-03', 'orderclosed', 's1', '1,180.00', '0', '0', '18.00', ''),),
        'r.csv')
    assert not warnings and lines[0]['order_state'] == 'orderclosed'

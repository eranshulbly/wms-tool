# -*- encoding: utf-8 -*-
"""The DMS Secondary Sale Return report parser (parser.parse_returns). With RETURNS_SAMPLE
set to a real export, it is parsed too."""

import os

import pytest

from api.modules.sales.beat_outstanding.parser import ParseError
from api.modules.sales.dealer_sales import parser as P

HEAD = ('Sale_Return_No,SalereturnId,Sale_Return_Date,Modified_Date,Outlet_id,Outlet_Name,SKU_ID,Sku Code,'
        'Sku Name,Return_Qty_Pcs,Return Amount,Total_Taxable_Value,Total_Tax_Value,Sale_Return_State,'
        'Bill_Number,Sales_Date,Creditnotenumber\n')


def _csv(*rows):
    return ('﻿' + HEAD + ''.join(r + '\n' for r in rows)).encode('utf-8')


def test_lines_are_read_keyed_by_line_id():
    data = _csv('SR-1,11,2026-11-07,2026-11-07 12:52:29,6504,FUTURE,1222,E-H,Hinge,500,"38,138",32320.34,5817.66,approved,INV-1,2026-11-02,CN-1',
                'SR-1,12,2026-11-07,,6504,FUTURE,1223,E-J,Joint,2,118,100,18,approved,INV-1,,CN-1',
                'SR-2,13,2026-11-20,,7000,OTHER,1222,E-H,Hinge,1,10,8.47,1.53,Approved,INV-9,,')
    lines, warnings, span = P.parse_returns(data, 'r.csv')
    assert [(l['return_no'], l['line_id']) for l in lines] == [('SR-1', '11'), ('SR-1', '12'), ('SR-2', '13')]
    assert lines[0]['return_amount'] == 38138.0 and lines[0]['taxable_value'] == 32320.34
    assert lines[0]['modified_on'].hour == 12 and lines[1]['modified_on'] is None
    assert lines[2]['return_state'] == 'approved' and lines[1]['sale_date'] is None
    assert warnings == [] and [d.isoformat() for d in span] == ['2026-11-07', '2026-11-20']


def test_bad_rows_are_skipped_and_a_repeated_line_keeps_the_last():
    data = _csv('SR-1,11,,,1,A,1,C,N,1,1,1,0,approved,,,',          # no date
                'SR-1,12,2026-11-07,,1,A,1,C,N,x,1,1,0,approved,,,',  # qty not a number
                'SR-1,13,2026-11-07,,1,A,1,C,N,1,1,1,0,approved,,,',
                'SR-1,13,2026-11-07,,1,A,1,C,N,3,1,1,0,approved,,,')
    lines, warnings, _span = P.parse_returns(data, 'r.csv')
    assert len(lines) == 1 and lines[0]['return_qty'] == 3.0
    assert len(warnings) == 3


def test_another_report_is_refused():
    with pytest.raises(ParseError, match='Secondary Sale Return'):
        P.parse_returns(b'OrderId,SKUID\n1,2\n', 'r.csv')


_SAMPLE = os.environ.get('RETURNS_SAMPLE', '')


@pytest.mark.skipif(not _SAMPLE, reason='RETURNS_SAMPLE not set')
def test_sample_parses():
    with open(_SAMPLE, 'rb') as f:
        lines, warnings, _span = P.parse_returns(f.read(), _SAMPLE)
    assert lines and not warnings
    assert len({l['line_id'] for l in lines}) == len(lines)

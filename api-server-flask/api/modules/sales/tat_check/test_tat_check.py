# -*- encoding: utf-8 -*-
"""Tests for the TAT rules and the parsers — no database."""

import io
from datetime import date

import pytest

from api.modules.sales.tat_check import tat as T
from api.modules.sales.tat_check import parser as P


def _d(doc, sku, qty):
    return {'billing_doc': doc, 'sku_code': sku, 'qty': qty}


def _g(doc, sku, qty):
    return {'billing_doc': doc, 'sku_code': sku, 'qty_uploaded': qty}


def test_dispatch_without_approved_grn_is_in_transit():
    out = T.in_transit([_d('126025169', 'A', 10)], [])
    assert [(o['billing_doc'], o['qty']) for o in out] == [('126025169', 10)]


def test_approved_grn_receives_the_dispatch_line():
    assert T.in_transit([_d('126023937', 'A', 10)], [_g('126023937', 'A', 10)]) == []


def test_grn_for_another_invoice_does_not_receive_it():
    out = T.in_transit([_d('1', 'A', 10)], [_g('2', 'A', 10)])
    assert [o['qty'] for o in out] == [10]


def test_invoice_split_across_grns_is_netted():
    # One invoice, two DMS orders, only one GRN approved so far.
    out = T.in_transit([_d('1', 'A', 30)], [_g('1', 'A', 20)])
    assert [o['qty'] for o in out] == [10]


def _t(qty, eta):
    return {'qty': qty, 'eta': eta}


def test_status_is_the_nearest_bucket_with_stock():
    eta = date(2026, 11, 5)
    assert T.summarize(5, [_t(10, eta)], 40)['status'] == 'In stock'
    assert T.summarize(0, [_t(10, eta)], 40)['status'] == 'In transit'
    assert T.summarize(0, [], 40)['status'] == 'In PO'
    assert T.summarize(0, [], 0)['status'] == 'Not available'
    assert [b['qty'] for b in T.summarize(0, [_t(60, eta)], 40)['buckets']] == [0, 60, 40]


def test_expected_arrival_is_dispatch_date_plus_transit_days():
    out = T.in_transit([{**_d('1', 'A', 10), 'billing_date': date(2026, 10, 31)}], [])
    assert out[0]['eta'] == date(2026, 11, 5)


def test_transit_eta_spans_earliest_to_latest_line():
    s = T.summarize(0, [_t(5, date(2026, 11, 8)), _t(5, date(2026, 11, 5))], 0)
    transit = s['buckets'][1]
    assert (transit['eta'], transit['eta_last'], s['eta']) == (date(2026, 11, 5), date(2026, 11, 8), date(2026, 11, 5))


def test_billing_doc_strips_the_dms_order_suffix():
    assert P.billing_doc_of('126023937_16466') == '126023937'
    assert P.billing_doc_of('126024034') == '126024034'


def test_inventory_keeps_only_units():
    csv = ('"Sku_Code","Sku_Name","Units","Saleable_Stock"\n'
           '"BC4-ZY","Bed Clamp","200","8"\n').encode()
    tables, _ = P.parse(P.FEED_INVENTORY, io.BytesIO(csv), 'inv.csv')
    assert tables['inventory'] == [{'sku_code': 'BC4-ZY', 'sku_name': 'Bed Clamp', 'stock_qty': 200.0}]


def test_grn_file_in_inventory_slot_is_refused():
    csv = (','.join(P.GRN_COLS) + '\n' + ','.join(['x'] * len(P.GRN_COLS)) + '\n').encode()
    with pytest.raises(P.ParseError):
        P.parse(P.FEED_INVENTORY, io.BytesIO(csv), 'grn.csv')


def test_grn_unapproved_date_is_none():
    row = ['126025169_17244', 'MH2710016029_17244', 'A', 'Name', '4', '0', '2026-10-31', '0000-00-00']
    csv = (','.join(P.GRN_COLS) + '\n' + ','.join(row) + '\n').encode()
    tables, _ = P.parse(P.FEED_GRN, io.BytesIO(csv), 'grn.csv')
    g = tables['grn'][0]
    assert g['billing_doc'] == '126025169' and g['approved_date'] is None


_DISPATCH_HEAD = ['Profit Center', 'Billing Date', 'Billing Document', 'Doc. Reference ID',
                  'Product', 'Product', 'Sales Volume Qty']
_PENDING_HEAD = ['Plant Name', 'Order date', 'PO Number', 'Sales Document', 'Sales Document Type',
                 'Product', 'Product Description', 'Order Quantity', 'Delivered Quantity',
                 'Open Dlv Quantity']


def _workbook(**sheets):
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_D_ROW = ['P1', date(2026, 11, 1), '126025169', 'R1', 'SKU1', 'Hinge', 10]
_P_ROW = ['P1', date(2026, 10, 1), 'PO1', 'SO1', 'ZOR', 'SKU2', 'Slide', 5, 2, 3]


def test_dispatch_pending_both_sheets():
    data = _workbook(DISPATCH=[_DISPATCH_HEAD, _D_ROW], PENDING=[_PENDING_HEAD, _P_ROW])
    tables, _ = P.parse_dispatch_pending(data, 'dp.xlsx')
    assert (len(tables['dispatch']), len(tables['pending'])) == (1, 1)


def test_pending_only_leaves_dispatch_out():
    tables, _ = P.parse_dispatch_pending(_workbook(PENDING=[_PENDING_HEAD, _P_ROW]), 'p.xlsx')
    assert list(tables) == ['pending'] and tables['pending'][0]['open_qty'] == 3


def test_dispatch_only_csv_is_recognised_by_columns():
    csv = (','.join(_DISPATCH_HEAD) + '\nP1,2026-11-01,126025169,R1,SKU1,Hinge,10\n').encode()
    tables, _ = P.parse_dispatch_pending(csv, 'dispatch.csv')
    assert list(tables) == ['dispatch'] and tables['dispatch'][0]['sku_name'] == 'Hinge'


def test_file_with_neither_sheet_is_refused():
    with pytest.raises(P.ParseError):
        P.parse_dispatch_pending(_workbook(Sheet1=[['a', 'b'], [1, 2]]), 'x.xlsx')


def test_stock_by_category_sums_per_category_and_keeps_unknown_codes():
    inv = [{'sku_code': 'CSQL1', 'sku_name': 'Lock', 'stock_qty': 4},
           {'sku_code': 'csql1lk', 'sku_name': 'Lock LK', 'stock_qty': 0},
           {'sku_code': 'H1', 'sku_name': 'Hinge', 'stock_qty': 10},
           {'sku_code': 'GHOST', 'sku_name': 'Unknown thing', 'stock_qty': 2}]
    master = {'CSQL1': {'category': 'FG-Furniture Locks', 'description': 'Cupboard Lock'},
              'CSQL1LK': {'category': 'FG-Furniture Locks', 'description': 'Cupboard Lock (Longer Key)'},
              'H1': {'category': 'FG-Hinges', 'description': 'Hinge 1'}}
    rows = T.stock_by_category(inv, master)
    assert [r['category'] for r in rows] == ['FG-Hinges', 'FG-Furniture Locks', T.NOT_IN_MASTER]
    locks = rows[1]
    assert (locks['skus'], locks['skus_in_stock'], locks['stock']) == (2, 1, 4)
    # only in-stock codes are listed, with the master's description
    assert locks['items'] == [{'sku_code': 'CSQL1', 'description': 'Cupboard Lock', 'qty': 4}]
    # a code the master does not know keeps the Inventory Report's name
    assert rows[2]['items'][0]['description'] == 'Unknown thing'
    assert sum(r['stock'] for r in rows) == 16


def test_esmart_digital_locks_are_reported_under_window_door_hardware():
    inv = [{'sku_code': 'ESDL2-V-FNN-BL', 'sku_name': '', 'stock_qty': 3},
           {'sku_code': 'CSQL1', 'sku_name': '', 'stock_qty': 5}]
    master = {'ESDL2-V-FNN-BL': {'category': 'FG-Furniture Locks', 'description': 'ESmart Digital Lock 2'},
              'CSQL1': {'category': 'FG-Furniture Locks', 'description': 'Cupboard Lock'}}
    rows = {r['category']: r for r in T.stock_by_category(inv, master)}
    assert [i['sku_code'] for i in rows['FG-Window, D&G Hard']['items']] == ['ESDL2-V-FNN-BL']
    assert [i['sku_code'] for i in rows['FG-Furniture Locks']['items']] == ['CSQL1']


def test_inventory_export_is_the_rows_sent_with_text_kept_as_text():
    import io as _io
    from openpyxl import load_workbook
    from api.modules.sales.tat_check import exports as X
    rows = X.clean_rows([{'category': 'FG-Hinges', 'sku_code': 'H1', 'description': '=HYPERLINK("x")', 'qty': 10},
                         {'category': 'FG-Hinges', 'sku_code': 'H2', 'description': 'Hinge', 'qty': '2.5'}])
    wb = load_workbook(_io.BytesIO(X.build_workbook(rows)))
    ws = wb['FG-Hinges']
    data = [r for r in ws.iter_rows(values_only=True) if r[0] in ('H1', 'H2')]
    assert data == [('H1', '=HYPERLINK("x")', 10), ('H2', 'Hinge', 2.5)]
    assert ws['B4'].data_type == 's'   # a description is never a formula
    assert ws.auto_filter.ref == 'A3:C5'
    assert [ws['A1'].value, ws['A2'].value] == ['FG-Hinges', None]  # title only
    assert {ws.cell(row=r, column=3).number_format for r in (4, 5, 6)} == {X.QTY_FORMAT}
    assert '.' not in X.QTY_FORMAT  # whole numbers show as 420, not '420.'
    with pytest.raises(X.ExportError):
        X.clean_rows([])


def test_inventory_export_has_one_sheet_per_category_in_the_order_sent():
    import io as _io
    from openpyxl import load_workbook
    from api.modules.sales.tat_check import exports as X
    rows = X.clean_rows([{'category': 'FG-Hinges', 'sku_code': 'H1', 'description': 'Hinge', 'qty': 10},
                         {'category': 'FG-Window, D&G Hard', 'sku_code': 'D1', 'description': 'Door', 'qty': 3},
                         {'category': 'FG-Hinges', 'sku_code': 'H2', 'description': 'Hinge 2', 'qty': 1},
                         {'category': T.NOT_IN_MASTER, 'sku_code': 'X', 'description': 'Ghost', 'qty': 2}])
    wb = load_workbook(_io.BytesIO(X.build_workbook(rows)))
    assert wb.sheetnames == ['FG-Hinges', 'FG-Window, D&G Hard', T.NOT_IN_MASTER]
    hinges = [r[0] for r in wb['FG-Hinges'].iter_rows(min_row=4, values_only=True)]
    assert hinges == ['H1', 'H2', 'Total · 2 SKUs']
    assert wb['FG-Hinges']['C6'].value == '=SUBTOTAL(9,C4:C5)'


def test_sheet_names_are_valid_and_unique():
    from api.modules.sales.tat_check import exports as X
    taken = set()
    long = 'FG-A very long category name over thirty-one characters'
    a, b = X.sheet_name(long, taken), X.sheet_name(long, taken)
    assert len(a) == 31 and len(b) <= 31 and a != b
    assert X.sheet_name('Locks/Handles [old]?', taken) == 'Locks-Handles -old--'
    assert X.sheet_name('fg-hinges', taken) == 'fg-hinges'
    assert X.sheet_name('FG-Hinges', taken) == 'FG-Hinges (2)'


def test_pending_sheet_needs_the_sales_document_type():
    old = [c if c != 'Sales Document Type' else 'Sales Document Item' for c in _PENDING_HEAD]
    with pytest.raises(P.ParseError, match="Sales Document Type"):
        P.parse_dispatch_pending(_workbook(PENDING=[old, _P_ROW]), 'p.xlsx')


# ── DMS primary orders ───────────────────────────────────────────────────────

import os

_PRIMARY_SAMPLE = os.environ.get('TAT_PRIMARY_SAMPLE', '')


def _o(order_id, sku, qty, state='accepted', fulfilled=0):
    return {'order_id': order_id, 'order_state': state, 'sku_code': sku, 'sku_name': '',
            'order_qty': qty, 'fulfilled_qty': fulfilled}


def test_order_id_is_read_from_the_suppliers_po_number_and_the_grn_bill():
    assert T.order_id_of_po('Bizom_16466') == '16466'
    assert T.order_id_of_po('Bizom_17244-') == '17244'
    assert T.order_id_of_po('e-promotional-25.08.26') == ''
    assert T.order_id_of_bill('126023937_16466') == '16466'
    assert T.order_id_of_bill('126023937') == ''


def test_dms_order_is_named_as_on_the_pending_sheet():
    assert T.dms_po_number('21285') == 'Bizom_21285'
    assert T.order_id_of_po(T.dms_po_number('21285')) == '21285'


def test_dms_order_not_on_the_pending_sheet_counts_in_po():
    lines = [_o('21285', 'A', 10), _o('16466', 'A', 5), _o('17000', 'A', 7), _o('17100', 'B', 4)]
    out = T.not_yet_booked(lines, ['Bizom_16466', 'e-promotional-25.08.26'], ['126023937_17000'])
    # 16466 is on the PENDING sheet, 17000 billed (GRN): both are the supplier's now
    assert [(o['order_id'], o['sku_code'], o['qty']) for o in out] == [('21285', 'A', 10), ('17100', 'B', 4)]


def test_only_open_orders_count_and_fulfilled_qty_is_netted():
    lines = [_o('1', 'A', 10, 'fulfilled'), _o('2', 'A', 10, 'cancelled'), _o('3', 'A', 10, 'partialfulfilled', 6),
             _o('4', 'A', 10, 'placed', 10)]
    assert [(o['order_id'], o['qty']) for o in T.not_yet_booked(lines, [], [])] == [('3', 4)]


def test_primary_order_report_is_parsed():
    head = ('"Order_Date","Order_ID","OrderState","Sku_Name","Sku_Code","Total_Units","Fulfilled_Qty",'
            '"Expected_Delivery_Date","PO_Number"\n')
    row = '"2026-11-28","21285","accepted","End Cap","EC-1935-CP","10","","2026-11-28",""\n'
    tables, warnings = P.parse(P.FEED_PRIMARY_ORDERS, io.BytesIO((head + row).encode()), 'x.csv')
    assert tables['dms_order'] == [{'order_id': '21285', 'order_date': date(2026, 11, 28), 'order_state': 'accepted',
                                    'sku_code': 'EC-1935-CP', 'sku_name': 'End Cap', 'order_qty': 10.0,
                                    'fulfilled_qty': 0.0, 'expected_date': date(2026, 11, 28)}]
    assert not warnings


def test_another_report_in_the_primary_order_slot_is_refused():
    with pytest.raises(P.ParseError):
        P.parse(P.FEED_PRIMARY_ORDERS, io.BytesIO(b'Sku_Code,Sku_Name,Units\nA,a,1\n'), 'x.csv')


@pytest.mark.skipif(not _PRIMARY_SAMPLE, reason='TAT_PRIMARY_SAMPLE not set')
def test_primary_order_sample_file():
    with open(_PRIMARY_SAMPLE, 'rb') as f:
        tables, warnings = P.parse(P.FEED_PRIMARY_ORDERS, f, _PRIMARY_SAMPLE)
    rows = tables['dms_order']
    assert len(rows) == 203 and not warnings
    assert {r['order_state'] for r in rows} == {'accepted'}
    assert len({r['order_id'] for r in rows}) == 5


def test_stock_download_has_a_row_per_sku_with_arrival_and_totals():
    import io as _io
    from openpyxl import load_workbook
    from api.modules.sales.tat_check import exports as X
    rows = [{'sku_code': 'A', 'sku_name': '=bad', 'category': 'FG-Hinges', 'stock': 5, 'transit': 10,
             'eta': '2026-12-05', 'eta_last': '2026-12-08', 'po': 0, 'status': 'In stock'},
            {'sku_code': 'B', 'sku_name': 'b', 'category': 'FG-Hinges', 'stock': 0, 'transit': 0,
             'eta': None, 'eta_last': None, 'po': 2.5, 'status': 'In PO'}]
    ws = load_workbook(_io.BytesIO(X.stock_workbook(rows, 'Downloaded x'))).active
    assert [c.value for c in ws[3]] == ['SKU Code', 'SKU Description', 'Category', 'In Stock', 'In Transit',
                                        'Expected Arrival', 'In PO', 'Status']
    assert [c.value for c in ws[4]] == ['A', '=bad', 'FG-Hinges', 5, 10, '05-Dec-2026 – 08-Dec-2026', 0, 'In stock']
    assert ws['B4'].data_type == 's'          # a name is never a formula
    assert ws['F5'].value is None and ws['G5'].value == 2.5
    assert ws['D6'].value == '=SUBTOTAL(9,D4:D5)' and ws['A6'].value == 'Total · 2 SKUs'
    assert ws.auto_filter.ref == 'A3:H5'


# ── not_dispatched: DMS orders the supplier dispatched without booking ──────────

def _no(oid, d, sku, qty, fulfilled=0):
    from datetime import date
    return {'order_id': oid, 'order_date': date(2026, 12, d), 'order_state': 'accepted', 'sku_code': sku,
            'sku_name': '', 'order_qty': qty, 'fulfilled_qty': fulfilled, 'qty': qty - fulfilled}


# The sheet's first dispatch is 1 Dec (another SKU), so every order below is within it.


def _nd(doc, d, sku, qty):
    from datetime import date
    return {'billing_doc': doc, 'billing_date': date(2026, 12, d), 'sku_code': sku, 'qty': qty}


def test_dispatch_after_the_order_takes_it_off_in_po():
    from api.modules.sales.tat_check import tat as T
    left = T.not_dispatched([_no('23364', 15, 'A', 180)], [_nd('0', 1, 'Z', 1), _nd('1', 3, 'A', 50), _nd('2', 18, 'A', 400)], set(), [], [])
    assert left == []


def test_dispatch_before_the_order_does_not_count_and_part_stays():
    from api.modules.sales.tat_check import tat as T
    left = T.not_dispatched([_no('9', 15, 'A', 100)], [_nd('0', 1, 'Z', 1), _nd('0', 3, 'A', 500), _nd('1', 20, 'A', 30)], set(), [], [])
    assert [(o['order_id'], o['qty']) for o in left] == [('9', 70)]


def test_oldest_order_takes_a_shared_dispatch_first():
    from api.modules.sales.tat_check import tat as T
    left = T.not_dispatched([_no('2', 16, 'A', 10), _no('1', 13, 'A', 20)], [_nd('0', 1, 'Z', 1), _nd('1', 18, 'A', 20)], set(), [], [])
    assert [(o['order_id'], o['qty']) for o in left] == [('2', 10)]


def test_grn_tied_dispatch_and_pending_deliveries_are_not_shared():
    from datetime import date
    from api.modules.sales.tat_check import tat as T
    disp = [_nd('7', 18, 'A', 50), _nd('8', 19, 'A', 40)]
    tied = T.grn_tied_docs([{'bill_no': '7_555', 'billing_doc': '7'}, {'bill_no': '8', 'billing_doc': '8'}])
    pend = [{'po_number': 'Ebco_manual order 1', 'order_date': date(2026, 12, 4), 'sku_code': 'A', 'delivered_qty': 30}]
    left = T.not_dispatched([_no('9', 15, 'A', 30)], [_nd('0', 1, 'Z', 1)] + disp, tied, pend, [])
    assert tied == {'7'}
    assert [(o['order_id'], o['qty']) for o in left] == [('9', 20)]    # 40 on doc 8, 30 to the pending line


def test_booked_order_off_the_pending_sheet_takes_its_quantity():
    from api.modules.sales.tat_check import tat as T
    booked = [_no('21563', 2, 'A', 170)]
    left = T.not_dispatched([_no('23364', 15, 'A', 180)], [_nd('0', 1, 'Z', 1), _nd('1', 3, 'A', 50), _nd('2', 18, 'A', 400)], set(), [], booked)
    assert left == []                                                    # 170 + 180 of 450
    left = T.not_dispatched([_no('23364', 15, 'A', 180)], [_nd('0', 1, 'Z', 1), _nd('2', 18, 'A', 300)], set(), [], booked)
    assert [(o['order_id'], o['qty']) for o in left] == [('23364', 50)]  # 21563 took 170 of the 300


def test_order_older_than_the_sheet_keeps_its_quantity():
    from api.modules.sales.tat_check import tat as T
    left = T.not_dispatched([_no('18865', 7, 'A', 20)], [_nd('1', 18, 'A', 80)], set(), [], [])
    assert [(o['order_id'], o['qty']) for o in left] == [('18865', 20)]   # sheet starts 18 Dec


def test_sheet_start_comes_from_the_whole_sheet_not_the_sku():
    from datetime import date
    from api.modules.sales.tat_check import tat as T
    # One SKU looked up: its own first dispatch is 18 Dec, but the sheet starts 3 Dec.
    left = T.not_dispatched([_no('23364', 15, 'A', 180)], [_nd('2', 18, 'A', 400)], set(), [], [],
                            sheet_start=date(2026, 12, 3))
    assert left == []

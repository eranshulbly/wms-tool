# -*- encoding: utf-8 -*-
"""Parsers for the four TAT Check uploads. Pure functions — no database.

  inventory         DMS Inventory Report (.csv/.xlsx)          -> inventory rows
  dispatch_pending  supplier workbook, DISPATCH and/or PENDING sheet -> dispatch rows, pending rows
  grn               DMS GRN Approved Status Report SKU-wise    -> grn rows
  primary_orders    DMS Primary Standard Order Report with SKU Details -> dms_order rows

Inventory and Dispatch & Pending replace what is stored; GRN and primary orders merge, each
bill / order in the file replacing its stored lines (service._MERGE_KEYS). Either way a
file is checked against the slot it was uploaded into BEFORE anything is parsed: an inventory file dropped into the GRN slot
would otherwise wipe the GRNs and mark every dispatch as still in transit.
"""

import csv
import io
from datetime import date, datetime


class ParseError(Exception):
    pass


FEED_INVENTORY = 'inventory'
FEED_DISPATCH_PENDING = 'dispatch_pending'
FEED_GRN = 'grn'
FEED_PRIMARY_ORDERS = 'primary_orders'

FEED_LABELS = {
    FEED_INVENTORY: 'Inventory Report',
    FEED_DISPATCH_PENDING: 'Dispatch & Pending workbook',
    FEED_GRN: 'GRN Approved Status Report',
    FEED_PRIMARY_ORDERS: 'DMS Primary Order Report',
}

# Only the columns read here are required, so an export that gains a column still loads.
INVENTORY_COLS = ['Sku_Code', 'Sku_Name', 'Units']
GRN_COLS = ['Bill_No', 'Invoice_No', 'Sku_code', 'Sku', 'primary_stock_quantity_Uploaded',
            'primary_stock_quantity_Approved', 'Uploaded_Date', 'Approved_Date']
# The DMS Primary Standard Order Report with SKU Details: one row per order x SKU. Its
# PO_Number is blank; the supplier's PENDING sheet names the order 'Bizom_<Order_ID>'.
PRIMARY_ORDER_COLS = ['Order_ID', 'Order_Date', 'OrderState', 'Sku_Code', 'Sku_Name', 'Total_Units']
# The DISPATCH sheet repeats 'Bill-to Party' and 'Product' (code, then name); read_rows
# names the second occurrence '<name> #2'.
DISPATCH_COLS = ['Profit Center', 'Billing Date', 'Billing Document', 'Product',
                 'Product #2', 'Doc. Reference ID', 'Sales Volume Qty']
# 'Sales Document Type' is required, to know the sheet, but not kept: nothing reads it (the
# sheet used to carry 'Sales Document Item' there; tat_pending.sales_doc_item stays blank).
PENDING_COLS = ['Plant Name', 'Order date', 'PO Number', 'Sales Document',
                'Sales Document Type', 'Product', 'Product Description', 'Order Quantity',
                'Delivered Quantity', 'Open Dlv Quantity']


# ── low-level helpers ────────────────────────────────────────────────────────

def _s(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _num(v):
    s = _s(v).replace(',', '')
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _s(v)
    if not s or s.startswith('0000'):
        return None
    for fmt in ('%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y', '%d-%b-%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _dedupe(header):
    """'Product', 'Product' -> 'Product', 'Product #2' — so a repeated column does not
    silently overwrite the first one in a dict row."""
    seen, out = {}, []
    for h in header:
        seen[h] = seen.get(h, 0) + 1
        out.append(h if seen[h] == 1 else f'{h} #{seen[h]}')
    return out


def _sheet_rows(ws):
    it = ws.iter_rows(values_only=True)
    header = _dedupe([_s(h) for h in next(it, [])])
    rows = [dict(zip(header, r)) for r in it if any(c not in (None, '') for c in r)]
    return header, rows


def _workbook(data):
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(data), read_only=True, data_only=True)


def _table(data, filename):
    """Header and rows of a single-table export (.csv, or the first sheet of an .xlsx)."""
    name = (filename or '').lower()
    if name.endswith(('.xlsx', '.xlsm')):
        return _sheet_rows(_workbook(data).worksheets[0])
    if name.endswith('.csv') or not name:
        text = data.decode('utf-8-sig', errors='replace')
        reader = csv.reader(io.StringIO(text))
        header = _dedupe([h.strip() for h in next(reader, [])])
        rows = [dict(zip(header, r)) for r in reader if any(c.strip() for c in r)]
        return header, rows
    raise ParseError('Upload the report as .csv or .xlsx.')


def _require(header, cols, label, where=''):
    missing = [c for c in cols if c not in header]
    if missing:
        raise ParseError(f'Not a {label}{where} — missing column(s): {", ".join(missing)}. '
                         'Nothing was changed.')


# ── per-feed parsers ─────────────────────────────────────────────────────────

def parse_inventory(data, filename):
    """Current stock only: SKU code, name, and Units (saleable pieces)."""
    header, rows = _table(data, filename)
    if all(c in header for c in GRN_COLS):
        raise ParseError('This file looks like the GRN Approved Status Report, not the '
                         'Inventory Report. Nothing was changed.')
    _require(header, INVENTORY_COLS, FEED_LABELS[FEED_INVENTORY])
    stock, names, warnings = {}, {}, []
    for i, r in enumerate(rows, start=2):
        code = _s(r.get('Sku_Code'))
        if not code:
            warnings.append(f'Row {i}: no Sku_Code — skipped')
            continue
        if code in stock:
            warnings.append(f'Row {i}: {code} appears more than once — stock summed')
        stock[code] = stock.get(code, 0.0) + _num(r.get('Units'))
        names.setdefault(code, _s(r.get('Sku_Name')))
    out = [{'sku_code': c, 'sku_name': names[c], 'stock_qty': q} for c, q in stock.items()]
    return {'inventory': out}, warnings


def _dispatch_pending_sheets(data, filename):
    """{'DISPATCH': (header, rows), 'PENDING': (header, rows)} for the sheets the file has.

    A sheet is known by its name, or failing that by its columns, so a renamed sheet or a
    single sheet saved as .csv is still read. Either sheet may be absent.
    """
    name = (filename or '').lower()
    if name.endswith(('.xlsx', '.xlsm')):
        found = [(ws.title, *_sheet_rows(ws)) for ws in _workbook(data).worksheets]
    elif name.endswith('.csv'):
        found = [('', *_table(data, filename))]
    else:
        raise ParseError('Upload the Dispatch & Pending file as .xlsx or .csv. Nothing was changed.')
    out = {}
    for kind, cols in (('DISPATCH', DISPATCH_COLS), ('PENDING', PENDING_COLS)):
        named = [f for f in found if f[0].strip().upper() == kind]
        by_cols = [f for f in found if all(c in f[1] for c in cols)]
        pick = (named or by_cols or [None])[0]
        if pick:
            out[kind] = pick[1:]
    if not out:
        sheets = ', '.join(f[0] for f in found if f[0]) or 'one table'
        raise ParseError(f'No DISPATCH or PENDING sheet found (file has: {sheets}). '
                         'Nothing was changed.')
    return out


def parse_dispatch_pending(data, filename):
    """Dispatch and/or pending rows. Only the sheets present are returned, so a file with
    just one of them replaces just that one."""
    sheets = _dispatch_pending_sheets(data, filename)
    label = FEED_LABELS[FEED_DISPATCH_PENDING]
    d_header, d_rows = sheets.get('DISPATCH', (None, []))
    if d_header is not None:
        _require(d_header, DISPATCH_COLS, label, ' (DISPATCH sheet)')
    p_header, p_rows = sheets.get('PENDING', (None, []))
    if p_header is not None:
        _require(p_header, PENDING_COLS, label, ' (PENDING sheet)')

    warnings, dispatch, pending = [], [], []
    for i, r in enumerate(d_rows, start=2):
        doc, code = _s(r.get('Billing Document')), _s(r.get('Product'))
        if not doc or not code:
            warnings.append(f'DISPATCH row {i}: no Billing Document or Product — skipped')
            continue
        dispatch.append({
            'plant': _s(r.get('Profit Center')),
            'billing_date': _date(r.get('Billing Date')),
            'billing_doc': doc,
            'doc_ref_id': _s(r.get('Doc. Reference ID')),
            'sku_code': code,
            'sku_name': _s(r.get('Product #2')),
            'qty': _num(r.get('Sales Volume Qty')),
        })
    for i, r in enumerate(p_rows, start=2):
        code = _s(r.get('Product'))
        if not code:
            warnings.append(f'PENDING row {i}: no Product — skipped')
            continue
        open_qty = _num(r.get('Open Dlv Quantity'))
        if open_qty <= 0:
            continue
        pending.append({
            'plant': _s(r.get('Plant Name')),
            'order_date': _date(r.get('Order date')),
            'po_number': _s(r.get('PO Number')),
            'sales_doc': _s(r.get('Sales Document')),
            'sales_doc_item': '',
            'sku_code': code,
            'sku_name': _s(r.get('Product Description')),
            'order_qty': _num(r.get('Order Quantity')),
            'delivered_qty': _num(r.get('Delivered Quantity')),
            'open_qty': open_qty,
        })
    tables = {}
    if d_header is not None:
        tables['dispatch'] = dispatch
    if p_header is not None:
        tables['pending'] = pending
    return tables, warnings


def parse_grn(data, filename):
    header, rows = _table(data, filename)
    if all(c in header for c in INVENTORY_COLS):
        raise ParseError('This file looks like the Inventory Report, not the GRN Approved '
                         'Status Report. Nothing was changed.')
    _require(header, GRN_COLS, FEED_LABELS[FEED_GRN])
    out, warnings = [], []
    for i, r in enumerate(rows, start=2):
        bill_no, code = _s(r.get('Bill_No')), _s(r.get('Sku_code'))
        if not bill_no or not code:
            warnings.append(f'Row {i}: no Bill_No or Sku_code — skipped')
            continue
        out.append({
            'bill_no': bill_no,
            'billing_doc': billing_doc_of(bill_no),
            'invoice_no': _s(r.get('Invoice_No')),
            'sku_code': code,
            'sku_name': _s(r.get('Sku')),
            'qty_uploaded': _num(r.get('primary_stock_quantity_Uploaded')),
            'qty_approved': _num(r.get('primary_stock_quantity_Approved')),
            # what the received stock cost us, GST included (= Ebco's Net Amount x (1 + GST));
            # the Master Dashboard's margin costs sales from it, oldest GRN first
            'stock_value': _num(r.get('primary_stock_value')) if 'primary_stock_value' in header else None,
            'uploaded_date': _date(r.get('Uploaded_Date')),
            'approved_date': _date(r.get('Approved_Date')),
        })
    return {'grn': out}, warnings


def parse_primary_orders(data, filename):
    """Every line of the report, whatever its state — tat.not_yet_booked picks the open
    ones, so the upload log counts what the file held."""
    header, rows = _table(data, filename)
    _require(header, PRIMARY_ORDER_COLS, FEED_LABELS[FEED_PRIMARY_ORDERS])
    out, warnings = [], []
    for i, r in enumerate(rows, start=2):
        order_id, code = _s(r.get('Order_ID')), _s(r.get('Sku_Code'))
        if not order_id or not code:
            warnings.append(f'Row {i}: no Order_ID or Sku_Code — skipped')
            continue
        out.append({
            'order_id': order_id,
            'order_date': _date(r.get('Order_Date')),
            'order_state': _s(r.get('OrderState')).lower(),
            'sku_code': code,
            'sku_name': _s(r.get('Sku_Name')),
            'order_qty': _num(r.get('Total_Units')),
            'fulfilled_qty': _num(r.get('Fulfilled_Qty')),
            'expected_date': _date(r.get('Expected_Delivery_Date')),
        })
    return {'dms_order': out}, warnings


def billing_doc_of(bill_no):
    """'126023937_16466' -> '126023937': the DMS appends its order id to the supplier's
    billing document when one invoice covers several DMS orders."""
    return _s(bill_no).split('_', 1)[0]


PARSERS = {
    FEED_INVENTORY: parse_inventory,
    FEED_DISPATCH_PENDING: parse_dispatch_pending,
    FEED_GRN: parse_grn,
    FEED_PRIMARY_ORDERS: parse_primary_orders,
}


def parse(feed, stream, filename):
    """{table_key: rows}, warnings. Raises ParseError on the wrong file or no rows."""
    if feed not in PARSERS:
        raise ParseError(f'Unknown upload type: {feed}')
    data = stream.read()
    tables, warnings = PARSERS[feed](data, filename)
    if not any(tables.values()):
        raise ParseError(f'No usable rows in this {FEED_LABELS[feed]}. Nothing was changed.')
    return tables, warnings

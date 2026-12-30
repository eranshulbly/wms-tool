# -*- encoding: utf-8 -*-
"""The DMS Order vs Fulfilment report (Bizom): one row per order line — an order's SKU —
with the order's state and what was ordered and fulfilled of it (Ebco).

Kept per line: the outlet (dealer), the order and its date and state, the product (SKU
code, name, category) and the quantity ordered and fulfilled, the Order and Fulfilled
amounts as DMS gives them (with GST), and what was billed before GST
(Amount_Without_GST) and when (Fulfilled_Date). Nothing is worked out of the unit price."""

from datetime import datetime

from api.modules.sales.beat_outstanding.parser import ParseError, _date, _require, _s, _table

LABEL = 'DMS Order vs Fulfilment report'

# The columns the page needs; the others are kept when present.
REQUIRED = ['outletid', 'Outlet Name', 'OrderId', 'Order_Date', 'Order_State', 'SKUID',
            'Order Amount', 'Fulfilled Amount', 'Amount_Without_GST', 'Fulfilled_Date']

# Order_State as DMS writes it -> as the page shows it, in the order an order moves.
STATES = {
    'placed': 'Placed',
    'accepted': 'Accepted',
    'partialfulfilled': 'Partly fulfilled',
    'fulfilled': 'Fulfilled',
    'orderclosed': 'Closed',      # closed in DMS without all of it supplied: the rest never will be
    'rejected': 'Rejected',
}


def _num(v):
    s = _s(v).replace(',', '')
    if not s:
        return 0.0
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def parse(data, filename):
    """(lines, warnings, (first order date, last order date)). Refuses a file that is not
    this report, or has no order line. A line with no order date or an amount that is
    not a number is skipped with a warning; the same order line twice keeps the last."""
    header, rows = _table(data, filename)
    _require(header, REQUIRED, LABEL)
    lines, warnings = {}, []
    for n, r in enumerate(rows, start=2):
        order_id, sku_id = _s(r.get('OrderId')), _s(r.get('SKUID'))
        order_date = _date(r.get('Order_Date'))
        ordered, fulfilled = _num(r.get('Order Amount')), _num(r.get('Fulfilled Amount'))
        ex_gst, gst = _num(r.get('Amount_Without_GST')), _num(r.get('GST'))
        qty, fqty = _num(r.get('Order_Quantity')), _num(r.get('Fulfilled_Quantity'))
        if not order_id or not order_date or None in (ordered, fulfilled, ex_gst, gst, qty, fqty):
            warnings.append(f'Row {n}: no order id / order date, or an amount that is not a number — skipped.')
            continue
        state = _s(r.get('Order_State')).lower()
        if state not in STATES:
            warnings.append(f'Row {n}: order {order_id} has state "{_s(r.get("Order_State"))}", not one this '
                            'page knows — kept under that name.')
        key = (order_id, sku_id)
        if key in lines:
            warnings.append(f'Row {n}: order {order_id}, SKU {sku_id} is in the file twice — the last row kept.')
        lines[key] = {
            'order_id': order_id[:32], 'sku_id': sku_id[:32],
            'order_date': order_date, 'order_state': state[:32],
            'outlet_id': _s(r.get('outletid'))[:32],
            'outlet_name': _s(r.get('Outlet Name'))[:255],
            'district': _s(r.get('District'))[:128],
            'beat': _s(r.get('Beat'))[:255],
            'employee': _s(r.get('Employee Name'))[:255],
            'sku_code': _s(r.get('Sku_Code'))[:64],
            'category': _s(r.get('Category'))[:128],
            'sku_name': _s(r.get('SKU'))[:255],
            'order_qty': qty, 'fulfilled_qty': fqty,
            'order_amount': ordered, 'fulfilled_amount': fulfilled,
            # what was billed, before GST, and when (the scheme counts these)
            'fulfilled_ex_gst': ex_gst, 'gst_pct': gst,
            'fulfilled_date': _date(r.get('Fulfilled_Date')),
            'bill_no': _s(r.get('Bill No'))[:64],
        }
    if not lines:
        raise ParseError(f'No order line in this file — nothing was changed.')
    out = list(lines.values())
    dates = [l['order_date'] for l in out]
    return out, warnings, (min(dates), max(dates))


# ── Secondary Sale Return ────────────────────────────────────────────────────

RETURN_LABEL = 'DMS Secondary Sale Return report'

RETURN_REQUIRED = ['Sale_Return_No', 'SalereturnId', 'Sale_Return_Date', 'Outlet_id', 'Outlet_Name',
                   'SKU_ID', 'Sku Code', 'Return_Qty_Pcs', 'Return Amount', 'Total_Taxable_Value',
                   'Sale_Return_State']


def _datetime(v):
    """'2026-11-07 12:52:29' as a datetime; None when it is not one."""
    if isinstance(v, datetime):
        return v
    try:
        return datetime.strptime(_s(v)[:19], '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return None


def parse_returns(data, filename):
    """The DMS Secondary Sale Return report: one row per returned SKU of a sale return
    (Sale_Return_No, e.g. 26-27-EB-SR-10), each line with its own SalereturnId.

    (lines, warnings, (first return date, last return date)). Refuses a file that is not
    this report, or has no return line. A line with no return number / date or an amount
    that is not a number is skipped with a warning; the same line twice keeps the last."""
    header, rows = _table(data, filename)
    _require(header, RETURN_REQUIRED, RETURN_LABEL)
    lines, warnings = {}, []
    for n, r in enumerate(rows, start=2):
        return_no, line_id = _s(r.get('Sale_Return_No')), _s(r.get('SalereturnId'))
        return_date = _date(r.get('Sale_Return_Date'))
        qty, amount = _num(r.get('Return_Qty_Pcs')), _num(r.get('Return Amount'))
        taxable, tax = _num(r.get('Total_Taxable_Value')), _num(r.get('Total_Tax_Value'))
        if not return_no or not line_id or not return_date or None in (qty, amount, taxable, tax):
            warnings.append(f'Row {n}: no return number / line id / return date, or an amount that is not '
                            'a number — skipped.')
            continue
        if line_id in lines:
            warnings.append(f'Row {n}: return line {line_id} is in the file twice — the last row kept.')
        lines[line_id] = {
            'return_no': return_no[:32], 'line_id': line_id[:32],
            'return_date': return_date,
            'return_state': _s(r.get('Sale_Return_State')).lower()[:32],
            'return_type': _s(r.get('Sale_Return_Type'))[:64],
            'reason': _s(r.get('Reason'))[:128],
            'outlet_id': _s(r.get('Outlet_id'))[:32],
            'outlet_name': _s(r.get('Outlet_Name'))[:255],
            'outlet_city': _s(r.get('Outlet_City'))[:128],
            'sku_id': _s(r.get('SKU_ID'))[:32],
            'sku_code': _s(r.get('Sku Code'))[:64],
            'sku_name': _s(r.get('Sku Name'))[:255],
            'category': _s(r.get('Category'))[:128],
            'return_qty': qty,
            # with GST, as DMS gives it; and before GST
            'return_amount': amount, 'taxable_value': taxable, 'tax_value': tax,
            'bill_no': _s(r.get('Bill_Number'))[:64],
            'sale_date': _date(r.get('Sales_Date')),
            'credit_note_no': _s(r.get('Creditnotenumber'))[:64],
            'modified_on': _datetime(r.get('Modified_Date')),
        }
    if not lines:
        raise ParseError('No sale return line in this file — nothing was changed.')
    out = list(lines.values())
    dates = [l['return_date'] for l in out]
    return out, warnings, (min(dates), max(dates))


# ── GST Secondary Sales Tax Report (invoices) ────────────────────────────────

INVOICE_LABEL = 'DMS GST Secondary Sales Tax Report'

INVOICE_REQUIRED = ['Bill_No', 'Bill_Date', 'Outlet_ID', 'Party_Name', 'Invoice_Status', 'Final_Amount']

# The taxable value (before GST) is split by GST rate; each column the report has is added.
TAXABLE_COLS = ['Taxable_Amt_0%', 'Taxable_Amt_5%', 'Taxable_Amt_12%', 'Taxable_Amt_18%', 'Taxable_Amt_28%']


def parse_invoices(data, filename):
    """The DMS GST Secondary Sales Tax Report: one row per invoice (Bill_No), Active or
    Cancelled, with its taxable value split by GST rate.

    (invoices, warnings, (first bill date, last bill date)). Refuses a file that is not this
    report or has no invoice. An invoice on several rows (one per rate or HSN) is added up;
    the very same row twice is counted once. A row with no bill number / date or an amount
    that is not a number is skipped with a warning."""
    header, rows = _table(data, filename)
    _require(header, INVOICE_REQUIRED, INVOICE_LABEL)
    cols = [c for c in TAXABLE_COLS if c in header]
    if not cols:
        raise ParseError(f'This is not the {INVOICE_LABEL}: no Taxable_Amt_…% column. Nothing was changed.')
    out, seen, warnings = {}, set(), []
    for n, r in enumerate(rows, start=2):
        bill, day = _s(r.get('Bill_No')), _date(r.get('Bill_Date'))
        amounts = [_num(r.get(c)) for c in cols]
        final = _num(r.get('Final_Amount'))
        if not bill or not day or None in amounts or final is None:
            warnings.append(f'Row {n}: no bill number / bill date, or an amount that is not a number — skipped.')
            continue
        key = (bill, day, _s(r.get('Invoice_Status')), tuple(amounts), final, _s(r.get('HSN_Code')))
        if key in seen:
            continue
        seen.add(key)
        inv = out.setdefault(bill, {
            'bill_no': bill[:64], 'bill_date': day,
            'outlet_id': _s(r.get('Outlet_ID'))[:32],
            'outlet_name': _s(r.get('Party_Name'))[:255],
            'gstin': _s(r.get('GSTIN'))[:32],
            'status': _s(r.get('Invoice_Status')).lower()[:32],
            'reason': _s(r.get('Reason'))[:128],
            'taxable_value': 0.0, 'final_amount': 0.0,
        })
        inv['taxable_value'] = round(inv['taxable_value'] + sum(amounts), 2)
        inv['final_amount'] = round(inv['final_amount'] + final, 2)
    if not out:
        raise ParseError('No invoice in this file — nothing was changed.')
    days = [i['bill_date'] for i in out.values()]
    return list(out.values()), warnings, (min(days), max(days))


# ── GST Report (product-wise: each invoice's products) ──────────────────────

INVOICE_LINE_LABEL = 'DMS GST Report'

INVOICE_LINE_REQUIRED = ['BillNo', 'Bill_Date', 'Retailer_Name', 'Product_Code', 'Billed_Qty', 'Net_Amt',
                         'IGST_Amt', 'CGST_Amt', 'SGST_Amt']
INVOICE_LINE_TAX_COLS = ['IGST_Amt', 'CGST_Amt', 'SGST_Amt']


def parse_invoice_lines(data, filename):
    """The DMS GST Report: one row per product on an invoice (BillNo), with its quantity
    (Billed_Qty, in pieces) and Net_Amt — which includes GST, so the taxable value is
    Net_Amt less the IGST, CGST and SGST amounts. It lists Active invoices only.

    (lines, warnings, (first bill date, last bill date)): one line per bill and product,
    a product on two rows of a bill added up. The report's total row (no bill, no product)
    is passed over; any other row with no bill / date / product, or an amount that is not
    a number, is skipped with a warning. Refuses a file that is not this report or has no
    line."""
    header, rows = _table(data, filename)
    _require(header, INVOICE_LINE_REQUIRED, INVOICE_LINE_LABEL)
    out, warnings = {}, []
    for n, r in enumerate(rows, start=2):
        bill, day, sku = _s(r.get('BillNo')), _date(r.get('Bill_Date')), _s(r.get('Product_Code')).upper()
        if not bill and not sku and not _s(r.get('Retailer_Name')):
            continue                                   # the report's total row
        qty, net = _num(r.get('Billed_Qty')), _num(r.get('Net_Amt'))
        taxes = [_num(r.get(c)) for c in INVOICE_LINE_TAX_COLS]
        if not bill or not day or not sku or None in (qty, net, *taxes):
            warnings.append(f'Row {n}: no bill number / bill date / product, or an amount that is not a number '
                            '— skipped.')
            continue
        line = out.setdefault((bill, sku), {
            'bill_no': bill[:64], 'bill_date': day,
            'outlet_name': _s(r.get('Retailer_Name'))[:255],
            'gstin': _s(r.get('Reatiler_GST_No') or r.get('Retailer_GST_No'))[:32],
            'sku_code': sku[:64], 'sku_name': _s(r.get('Product_Name'))[:255],
            'qty': 0.0, 'taxable_value': 0.0, 'net_amount': 0.0,
        })
        line['qty'] = round(line['qty'] + qty, 2)
        line['net_amount'] = round(line['net_amount'] + net, 2)
        line['taxable_value'] = round(line['taxable_value'] + net - sum(taxes), 2)
    if not out:
        raise ParseError(f'No invoice line in this {INVOICE_LINE_LABEL} — nothing was changed.')
    days = [l['bill_date'] for l in out.values()]
    return list(out.values()), warnings, (min(days), max(days))

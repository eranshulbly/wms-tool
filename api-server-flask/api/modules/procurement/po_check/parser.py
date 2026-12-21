# -*- encoding: utf-8 -*-
"""Reads an Ebco SAP tax invoice PDF ("TAX INVOICE ... EBCO PRIVATE LIMITED ... Printed by
SAP"). Pure: bytes in, data out, no database.

  header  Invoice No (MH2710019178), its Date (18.12.2026), SAP Ref (126028591), the
          buyer's order numbers and the GSTIN billed to
  lines   S. No, Product Code (a code that wraps onto a second line is joined back:
          'PMDS1-45-S3-' + 'AT'), description, HSN, Qty, Rate, Discount (%), UOM and Net
          Amount — from the item table on every page. A page that carries on the table
          without its heading row is read with the heading's columns: the same columns if
          it has as many, else each cell under the heading cell it sits below on the page
          (else the heading's named columns in order). A tax table read as part of the
          item table starts at its HSN/SAC row.
  gst     % per HSN from the tax table (its Total Tax over its Taxable Value)
  totals  Gross Amount, Discount, Total Before Tax, Grand Total
"""

import io
import re
from datetime import datetime

import pdfplumber


class InvoiceParseError(Exception):
    """The file is not an Ebco SAP tax invoice, or its items could not be read."""


def _num(v):
    s = str(v or '').replace(',', '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _flat(v):
    return ' '.join(str(v or '').split())


def _code(v):
    """'PMDS1-45-S3-\\nAT' -> 'PMDS1-45-S3-AT': the code's lines joined with nothing."""
    return ''.join(str(v or '').split()).upper()


def _find(pattern, text):
    m = re.search(pattern, text)
    return m.group(1).strip() if m else ''


def _date(v):
    try:
        return datetime.strptime(v, '%d.%m.%Y').date()
    except (TypeError, ValueError):
        return None


def _named(row, cols):
    """The heading's non-empty cells in order, each as its key (None: a column not read),
    for a page whose rows carry the same columns without the empty ones."""
    at = {i: k for k, i in cols.items() if i is not None}
    return [at.get(i) for i, c in enumerate(row) if _flat(c)]


def _by_position(cells, spans):
    """{key: cell index} for a row with no heading: the cell whose middle lies under the
    heading cell of that key (spans: {key: (x0, x1)}); None when a needed key has no cell."""
    out = {}
    for key, (x0, x1) in spans.items():
        under = [i for i, c in enumerate(cells) if c and x0 - 1 <= (c[0] + c[2]) / 2 <= x1 + 1]
        out[key] = under[0] if under else None
    return out if all(out.get(k) is not None for k in ('sno', 'code', 'qty', 'rate', 'net')) else None


def _header_cols(row):
    names = [_flat(c).lower() for c in row]
    want = {'sno': 's. no', 'code': 'product code', 'desc': 'product description', 'hsn': 'hsn/sac',
            'qty': 'qty', 'rate': 'rate', 'disc': 'discount (%)', 'uom': 'uom', 'net': 'net amount'}
    out = {}
    for key, label in want.items():
        idx = next((i for i, n in enumerate(names) if n == label), None)
        if idx is None and key == 'disc':
            idx = next((i for i, n in enumerate(names) if n.startswith('discount')), None)
        out[key] = idx
    return out if all(out[k] is not None for k in ('code', 'qty', 'rate', 'net')) else None


def parse_invoice(data, filename=''):
    """{invoice_no, invoice_date, sap_ref, order_nos, buyer_gstin, lines, gst_by_hsn,
    totals, warnings}. Raises InvoiceParseError when it is not such an invoice."""
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception:
        raise InvoiceParseError(f'{filename or "The file"} is not a PDF that can be read.')
    texts, lines, gst, warnings = [], [], {}, []
    head = None                                     # (columns, width, named) of the item heading
    with pdf:
        for page in pdf.pages:
            texts.append(page.extract_text() or '')
            for found in page.find_tables() or []:
                table = found.extract()
                boxes = [r.cells for r in found.rows]
                cols = None
                for ri, row in enumerate(table):
                    cells = boxes[ri] if ri < len(boxes) and len(boxes[ri]) == len(row) else []
                    if row and _flat(row[0]).upper() == 'HSN/SAC':
                        cols = 'tax'                # the tax table (on its own, or run on)
                        continue
                    if cols is None:
                        cols = _header_cols(row)
                        if cols is not None:
                            spans = {k: (cells[i][0], cells[i][2]) for k, i in cols.items()
                                     if i is not None and cells and cells[i]}
                            head = (cols, len(row), _named(row, cols), spans)
                            continue
                        # no heading: the item table carried on from an earlier page
                        if head is None or not re.fullmatch(r'\d+', _flat(row[0])):
                            continue
                        if len(row) == head[1]:
                            cols = head[0]
                        elif cells and _by_position(cells, head[3]):
                            cols = _by_position(cells, head[3])
                        elif len(row) == len(head[2]):
                            cols = {k: i for i, k in enumerate(head[2]) if k}
                        else:
                            warnings.append(f'A table on page {page.page_number} could not be matched '
                                            f'to the item columns — skipped')
                            cols = 'skip'
                    if cols == 'skip':
                        continue
                    if cols == 'tax':
                        # HSN | Taxable Value | ... | Total Tax: the rate is tax / value.
                        # (the first and last figures: a wide layout leaves empty cells between)
                        figs = [_num(c) for c in row[1:] if _num(c) is not None]
                        hsn = _flat(row[0])
                        value, tax = (figs[0], figs[-1]) if len(figs) >= 2 else (None, None)
                        if re.fullmatch(r'\d{4,8}', hsn) and value and tax is not None:
                            gst[hsn] = round(tax / value * 100, 2)
                        continue
                    get = lambda k: row[cols[k]] if cols.get(k) is not None and cols[k] < len(row) else None
                    if not re.fullmatch(r'\d+', _flat(get('sno'))):
                        continue                    # Remarks / Gross Amount / Discount rows
                    code, qty, rate, net = _code(get('code')), _num(get('qty')), _num(get('rate')), _num(get('net'))
                    if not code or qty is None or rate is None or net is None:
                        warnings.append(f'Line {_flat(get("sno"))}: could not be read — skipped')
                        continue
                    lines.append({
                        'line_no': int(_flat(get('sno'))),
                        'sku_code': code,
                        'description': _flat(get('desc')),
                        'hsn': _flat(get('hsn')),
                        'qty': qty,
                        'rate': rate,
                        'trade_disc_pct': _num(get('disc')) or 0.0,
                        'uom': _flat(get('uom')),
                        'net_amount': net,
                    })
    text = '\n'.join(texts)
    if 'TAX INVOICE' not in text.upper() or 'EBCO' not in text.upper():
        raise InvoiceParseError(f'{filename or "The file"} is not an Ebco tax invoice.')
    invoice_no = _find(r'Invoice No:\s*([A-Z0-9/-]+)', text)
    invoice_date = _date(_find(r'Invoice No:\s*[A-Z0-9/-]+\s+Date\s+(\d{2}\.\d{2}\.\d{4})', text))
    sap_ref = _find(r'SAP Ref:\s*(\d+)', text)
    if not invoice_no:
        raise InvoiceParseError(f'{filename or "The file"}: no Invoice No found.')
    if not lines:
        raise InvoiceParseError(f'Invoice {invoice_no}: no item lines could be read.')
    if not invoice_date:
        warnings.append('No invoice date found.')
    if not sap_ref:
        warnings.append('No SAP Ref found.')
    totals = {
        'gross': _num(_find(r'Gross Amount\s+([\d,]+\.\d{2})', text)),
        'discount': _num(_find(r'\bDiscount\s+([\d,]+\.\d{2})', text)),
        'before_tax': _num(_find(r'Total Before Tax\s+([\d,]+\.\d{2})', text)),
        'grand_total': _num(_find(r'GRAND TOTAL\s+([\d,]+\.\d{2})', text)),
    }
    net = round(sum(l['net_amount'] for l in lines), 2)
    if totals['before_tax'] is not None and abs(net - totals['before_tax']) > 1:
        warnings.append(f'The lines add up to {net:,.2f} but Total Before Tax is {totals["before_tax"]:,.2f}.')
    orders = _find(r"Buyer's\s*\n?(.*?)\s*\n?Order No:", text)
    return {
        'invoice_no': invoice_no,
        'invoice_date': invoice_date,
        'sap_ref': sap_ref,
        'order_nos': ', '.join(re.findall(r'Bizom_\d+', orders or text)),
        'buyer_gstin': _find(r'GSTN\s+([0-9A-Z]{15})', text),
        'lines': sorted(lines, key=lambda l: l['line_no']),
        'gst_by_hsn': gst,
        'totals': totals,
        'warnings': warnings,
    }

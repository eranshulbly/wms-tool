# -*- encoding: utf-8 -*-
"""PO Check service (Ebco): the SAP tax invoices uploaded here, every line kept with its
invoice's number, date and SAP Ref.

Per line, as the "Invoiced Material" sheet:
  Qty, Trade Discount (the invoice's Discount %), Invoice Value without GST (Net Amount),
  Invoice Value with GST (Net Amount plus the invoice's GST % for that HSN, else the SKU
  master's, else 18%), and Base Discount = 1 − Rate ÷ MRP, the MRP from the SKU master
  (PO Builder's upload) when the invoice was uploaded — none when it has no MRP.

Uploading an invoice already here replaces it (its lines and header), so a re-upload
never doubles it. Tables are created on first use.

  po_check_invoice  one row per invoice (company, Invoice No unique)
  po_check_line     its lines
"""

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from api.core.logging import get_logger
from api.shared.db_manager import mysql_manager
from api.modules.procurement.po_check import parser as P

logger = get_logger(__name__)

MAX_FILE_BYTES = 10 * 1024 * 1024
GST_DEFAULT = 18.0


class PoCheckError(Exception):
    """Refused, with the reason for the user. Nothing was changed."""


INVOICE_DDL = """
CREATE TABLE IF NOT EXISTS po_check_invoice (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id    INT          NOT NULL,
    invoice_no    VARCHAR(32)  NOT NULL,
    invoice_date  DATE         NULL,
    sap_ref       VARCHAR(32)  NOT NULL DEFAULT '',
    order_nos     VARCHAR(500) NOT NULL DEFAULT '',
    buyer_gstin   VARCHAR(20)  NOT NULL DEFAULT '',
    before_tax    DECIMAL(14,2) NULL,
    grand_total   DECIMAL(14,2) NULL,
    line_count    INT          NOT NULL DEFAULT 0,
    filename      VARCHAR(255) NOT NULL DEFAULT '',
    uploaded_by   VARCHAR(100) NOT NULL DEFAULT '',
    uploaded_on   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_po_check_invoice (company_id, invoice_no),
    KEY idx_po_check_invoice_date (company_id, invoice_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

LINE_DDL = """
CREATE TABLE IF NOT EXISTS po_check_line (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    invoice_id      BIGINT UNSIGNED NOT NULL,
    line_no         INT          NOT NULL,
    sku_code        VARCHAR(128) NOT NULL,
    description     VARCHAR(255) NOT NULL DEFAULT '',
    hsn             VARCHAR(16)  NOT NULL DEFAULT '',
    qty             DECIMAL(14,3) NOT NULL DEFAULT 0,
    rate            DECIMAL(14,4) NOT NULL DEFAULT 0,
    trade_disc_pct  DECIMAL(6,2) NOT NULL DEFAULT 0,
    uom             VARCHAR(16)  NOT NULL DEFAULT '',
    net_amount      DECIMAL(14,2) NOT NULL DEFAULT 0,
    gst_pct         DECIMAL(6,2) NOT NULL DEFAULT 0,
    mrp             DECIMAL(14,4) NULL,
    base_disc       DECIMAL(8,6) NULL,
    PRIMARY KEY (id),
    KEY idx_po_check_line_invoice (invoice_id),
    KEY idx_po_check_line_sku (sku_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

_READY = False


def ensure_tables():
    global _READY
    if _READY:
        return
    mysql_manager.execute_query(INVOICE_DDL, fetch=False)
    mysql_manager.execute_query(LINE_DDL, fetch=False)
    _READY = True


def company_id():
    from api.modules.sales.beat_outstanding import service as bo
    try:
        return bo.ebco_company_id()
    except bo.BeatOutstandingError as e:
        raise PoCheckError(str(e))


def _master(cid, codes):
    """{CODE: (mrp, gst %)} from the latest SKU master."""
    if not codes:
        return {}
    marks = ','.join(['%s'] * len(codes))
    rows = mysql_manager.execute_query(
        f"""SELECT sku_code, mrp, gst_pct FROM dms_sku_master_item
             WHERE master_id = (SELECT MAX(id) FROM dms_sku_master WHERE company_id = %s)
               AND sku_code IN ({marks})""", (cid, *codes)) or []
    return {r['sku_code'].strip().upper(): (float(r['mrp'] or 0), float(r['gst_pct'] or 0)) for r in rows}


def _store(cid, inv, filename, user):
    """Insert the invoice, replacing one with the same Invoice No. True if replaced."""
    master = _master(cid, sorted({l['sku_code'] for l in inv['lines']}))
    rows = []
    for l in inv['lines']:
        mrp, master_gst = master.get(l['sku_code'], (0.0, 0.0))
        gst = inv['gst_by_hsn'].get(l['hsn']) or master_gst or GST_DEFAULT
        base = round(1 - l['rate'] / mrp, 6) if mrp > 0 else None
        rows.append((l['line_no'], l['sku_code'][:128], l['description'][:255], l['hsn'][:16], l['qty'],
                     l['rate'], l['trade_disc_pct'], l['uom'][:16], l['net_amount'], gst,
                     mrp if mrp > 0 else None, base))
    with mysql_manager.get_cursor() as cur:
        cur.execute('SELECT id FROM po_check_invoice WHERE company_id = %s AND invoice_no = %s',
                    (cid, inv['invoice_no']))
        old = cur.fetchone()
        old_id = (old['id'] if isinstance(old, dict) else old[0]) if old else None
        if old_id:
            cur.execute('DELETE FROM po_check_line WHERE invoice_id = %s', (old_id,))
            cur.execute('DELETE FROM po_check_invoice WHERE id = %s', (old_id,))
        cur.execute(
            """INSERT INTO po_check_invoice (company_id, invoice_no, invoice_date, sap_ref, order_nos,
                   buyer_gstin, before_tax, grand_total, line_count, filename, uploaded_by, uploaded_on)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (cid, inv['invoice_no'], inv['invoice_date'], inv['sap_ref'], inv['order_nos'][:500],
             inv['buyer_gstin'], inv['totals'].get('before_tax'), inv['totals'].get('grand_total'),
             len(rows), (filename or '')[:255], (user or '')[:100], datetime.utcnow()))
        new_id = cur.lastrowid
        cur.executemany(
            """INSERT INTO po_check_line (invoice_id, line_no, sku_code, description, hsn, qty, rate,
                   trade_disc_pct, uom, net_amount, gst_pct, mrp, base_disc)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(new_id, *r) for r in rows])
    return bool(old_id), sum(1 for r in rows if r[-1] is None)


def upload(files, user):
    """[(filename, bytes)] -> one result per file: {filename, ok, invoice_no, invoice_date,
    sap_ref, lines, replaced, no_mrp, warnings | error}. Each file stands alone: a bad one
    does not stop the rest."""
    if not files:
        raise PoCheckError('Choose one or more invoice PDFs to upload.')
    ensure_tables()
    cid = company_id()
    out = []
    for name, data in files:
        try:
            if len(data) > MAX_FILE_BYTES:
                raise PoCheckError(f'{name} is over 10 MB.')
            inv = P.parse_invoice(data, name)
            replaced, no_mrp = _store(cid, inv, name, user)
            out.append({'filename': name, 'ok': True, 'invoice_no': inv['invoice_no'],
                        'invoice_date': inv['invoice_date'].isoformat() if inv['invoice_date'] else None,
                        'sap_ref': inv['sap_ref'], 'lines': len(inv['lines']), 'replaced': replaced,
                        'no_mrp': no_mrp, 'warnings': inv['warnings']})
        except (P.InvoiceParseError, PoCheckError) as e:
            out.append({'filename': name, 'ok': False, 'error': str(e)})
        except Exception:
            logger.exception('po-check: %s failed', name)
            out.append({'filename': name, 'ok': False, 'error': f'{name} could not be read — nothing saved from it.'})
    return out


def _f(v):
    return float(v) if v is not None else None


def lines():
    """Every line of every invoice, newest invoice first, then line order."""
    ensure_tables()
    cid = company_id()
    rows = mysql_manager.execute_query(
        """SELECT i.invoice_no, i.invoice_date, i.sap_ref, i.order_nos, l.line_no, l.sku_code, l.description,
                  l.hsn, l.qty, l.rate, l.trade_disc_pct, l.uom, l.net_amount, l.gst_pct, l.mrp, l.base_disc
             FROM po_check_line l JOIN po_check_invoice i ON i.id = l.invoice_id
            WHERE i.company_id = %s
            ORDER BY i.invoice_date DESC, i.invoice_no DESC, l.line_no""", (cid,)) or []
    out = []
    for r in rows:
        net, gst = float(r['net_amount']), float(r['gst_pct'])
        out.append({
            'invoice_no': r['invoice_no'],
            'invoice_date': r['invoice_date'].isoformat() if r['invoice_date'] else None,
            'sap_ref': r['sap_ref'],
            'order_nos': r['order_nos'],
            'line_no': r['line_no'],
            'sku_code': r['sku_code'],
            'description': r['description'],
            'qty': float(r['qty']),
            'rate': float(r['rate']),
            'mrp': _f(r['mrp']),
            'base_disc': round(float(r['base_disc']), 4) if r['base_disc'] is not None else None,
            'trade_disc': round(float(r['trade_disc_pct']) / 100, 4),
            'gst_pct': gst,
            'value_ex_gst': round(net, 2),
            'value_with_gst': round(net * (1 + gst / 100), 2),
        })
    return out


def invoices():
    """The invoices uploaded, newest first: number, date, SAP Ref, lines, totals, who/when."""
    ensure_tables()
    cid = company_id()
    rows = mysql_manager.execute_query(
        """SELECT invoice_no, invoice_date, sap_ref, order_nos, before_tax, grand_total, line_count,
                  filename, uploaded_by, uploaded_on
             FROM po_check_invoice WHERE company_id = %s
            ORDER BY invoice_date DESC, invoice_no DESC""", (cid,)) or []
    return [{'invoice_no': r['invoice_no'],
             'invoice_date': r['invoice_date'].isoformat() if r['invoice_date'] else None,
             'sap_ref': r['sap_ref'], 'order_nos': r['order_nos'], 'before_tax': _f(r['before_tax']),
             'grand_total': _f(r['grand_total']), 'lines': r['line_count'], 'filename': r['filename'],
             'uploaded_by': r['uploaded_by'],
             'uploaded_on': r['uploaded_on'].isoformat() + 'Z' if r['uploaded_on'] else None} for r in rows]


HEAD_FILL = PatternFill('solid', fgColor='1F3A5F')
HEAD_FONT = Font(bold=True, color='FFFFFF')
COLUMNS = [('Invoice Date', 'invoice_date', 13, 'DD-MMM-YYYY'), ('Invoice No', 'invoice_no', 16, None),
           ('SAP Ref', 'sap_ref', 12, None), ('SKU Code', 'sku_code', 20, None), ('Qty', 'qty', 10, '#,##0.###'),
           ('Base Discount', 'base_disc', 13, '0.00%'), ('Trade Discount', 'trade_disc', 13, '0.00%'),
           ('Invoice Value without GST', 'value_ex_gst', 16, '#,##0.00'),
           ('Invoice Value with GST', 'value_with_gst', 16, '#,##0.00')]


def workbook(rows):
    """The lines as an .xlsx: the "Invoiced Material" sheet with each line's invoice."""
    wb = Workbook()
    ws = wb.active
    ws.title = 'Invoiced Material'
    for c, (label, _k, width, _f) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=c, value=label)
        cell.fill, cell.font = HEAD_FILL, HEAD_FONT
        cell.alignment = Alignment(wrap_text=True, vertical='center')
        ws.column_dimensions[cell.column_letter].width = width
    ws.row_dimensions[1].height = 30
    for n, r in enumerate(rows, start=2):
        for c, (_label, key, _w, fmt) in enumerate(COLUMNS, start=1):
            v = r[key]
            if key == 'invoice_date' and v:
                v = datetime.strptime(v, '%Y-%m-%d').date()
            cell = ws.cell(row=n, column=c, value=v)
            if fmt:
                cell.number_format = fmt
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f'A1:{ws.cell(row=max(len(rows), 1) + 1, column=len(COLUMNS)).coordinate}'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

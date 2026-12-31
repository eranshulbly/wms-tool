# -*- encoding: utf-8 -*-
"""
Supply Sheet routes:
  GET  /api/supply-sheet/dealers               — dealers with invoiced orders
  POST /api/supply-sheet/generate              — generate PDF supply sheet
  GET  /api/supply-sheet/pending-dealers       — dealers with Dispatch Ready invoices on no sheet
  GET  /api/supply-sheet/pending-invoices      — ?dealer_key= that dealer's such invoices
  POST /api/supply-sheet/dealer-sheet          — {potential_order_ids, cases, preview}: the dealer's
                                                 sheet; not a preview → numbered, dispatched
  GET  /api/supply-sheet/route-pending         — active routes with their waiting invoices, and
                                                 dealers with waiting invoices on no route
  GET  /api/supply-sheet/route-invoices        — ?route_id= that route's waiting invoices
  POST /api/supply-sheet/route-sheet           — {route_id, potential_order_ids, cases, preview}: the
                                                 route's sheet; not a preview → numbered, dispatched
  Routes (Supply Sheet → Routes, routes.py):
  GET/POST  /api/supply-sheet/routes           — the routes / {name}: a new route
  PATCH     /api/supply-sheet/routes/<id>      — {name} rename, {is_active} (in)activate
  GET/POST  /api/supply-sheet/routes/<id>/dealers — its dealers / {dealer_id, move}: add (or move)
  DELETE    /api/supply-sheet/routes/<id>/dealers/<dealer_id> — take the dealer off the route
  GET  /api/supply-sheet/route-dealer-search   — ?q= dealers by name or GSTIN, with their route
  GET  /api/supply-sheet/unrouted-dealers      — dealers on no route
  GET  /api/supply-sheet/route-mapping         — the whole mapping as Excel (to edit and upload)
  POST /api/supply-sheet/route-mapping         — file (+ confirm=1): check it / replace the mapping
  GET  /api/supply-sheet/route-history         — the latest changes to routes
  GET/PUT   /api/supply-sheet/route-cities     — every city with its route / {city, route_id}: set it
  POST /api/supply-sheet/route-city-mapping    — City | Transporter file (+ confirm=1): check it /
                                                 replace the city mapping
  POST /api/supply-sheet/irn-upload            — IRN'd invoice(s): close picking → Dispatch Ready
                                                 (form field expected_invoice: only that invoice)
  POST /api/supply-sheet/cancelled-invoices   — Bizom's Cancelled Invoices report (CSV/Excel):
                                                 its invoices in Picking or Dispatch Ready → Cancelled
  GET  /api/supply-sheet/awaiting-irn          — invoices whose picklist is out, waiting for the IRN
  GET  /api/supply-sheet/invoice-sheets        — the per-invoice supply sheets
  GET  /api/supply-sheet/invoice-sheets/<id>/pdf
  GET  /api/supply-sheet/return/sheets         — recent sheets with invoices that can come back
  POST /api/supply-sheet/return                — {items: [{supply_sheet_id, cases}]}: not delivered;
                                                 orders back to Dispatch Ready (sheet_return.py)
  GET  /api/supply-sheet/return/recent         — the latest returns recorded
"""

from datetime import date, datetime
from io import BytesIO

from flask import request, send_file
from flask_restx import Resource

from api.extensions import rest_api
from api.core.auth import token_required, active_required, supply_sheet_required
from api.permissions import resolve_company_scope, CompanyAccessDenied
from api.db_manager import mysql_manager, partition_filter
from api.models import SupplySheetCounter
from api.core.logging import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# GET /api/supply-sheet/dealers
# ---------------------------------------------------------------------------

@rest_api.route('/api/supply-sheet/dealers')
class SupplySheetDealers(Resource):
    """
    Returns dealers that have at least one Invoiced order for the given
    warehouse + company.  Populates the frontend dealer table.

    Query params:
      warehouse_id  (int, required)
      company_id    (int, required)
    """

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        warehouse_id = request.args.get('warehouse_id', type=int)
        company_id   = request.args.get('company_id',   type=int)

        if not warehouse_id or not company_id:
            return {'success': False, 'msg': 'warehouse_id and company_id are required'}, 400

        # company_id is caller-supplied — confirm this user is actually mapped to it.
        try:
            resolve_company_scope(current_user, company_id)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403

        try:
            pf_inv_sql, pf_inv_params = partition_filter('invoice',         alias='i')
            pf_po_sql,  pf_po_params  = partition_filter('potential_order', alias='po')
            rows = mysql_manager.execute_query(
                f"""
                SELECT DISTINCT
                    d.dealer_id,
                    d.name,
                    d.dealer_code,
                    d.town
                FROM invoice i
                JOIN dealer d ON i.dealer_id = d.dealer_id
                JOIN potential_order po
                       ON po.original_order_id = i.original_order_id
                      AND po.warehouse_id      = i.warehouse_id
                      AND po.company_id        = i.company_id
                      AND {pf_po_sql}
                      AND po.status = 'Invoiced'
                WHERE {pf_inv_sql}
                  AND i.warehouse_id = %s
                  AND i.company_id   = %s
                ORDER BY d.name
                """,
                pf_po_params + pf_inv_params + (warehouse_id, company_id)
            )
            dealers = [
                {
                    'dealer_id':   r['dealer_id'],
                    'name':        r['name'],
                    'dealer_code': r['dealer_code'] or '',
                    'town':        r['town'] or '',
                }
                for r in (rows or [])
            ]
            return {'success': True, 'dealers': dealers}, 200

        except Exception as e:
            logger.exception("Error in GET /api/supply-sheet/dealers")
            return {'success': False, 'msg': f'Error fetching dealers: {str(e)}'}, 400


# ---------------------------------------------------------------------------
# POST /api/supply-sheet/generate
# ---------------------------------------------------------------------------

@rest_api.route('/api/supply-sheet/generate')
class SupplySheetGenerate(Resource):
    """
    Generate a PDF supply sheet for a set of dealers.

    JSON body:
      warehouse_id  int           (required)
      company_id    int           (required)
      dealer_ids    list[int]     (required, min 1)

    Returns a binary PDF file.
    """

    @token_required
    @active_required
    @supply_sheet_required
    def post(self, current_user):
        data         = request.get_json(force=True) or {}
        warehouse_id = data.get('warehouse_id')
        company_id   = data.get('company_id')
        dealer_ids   = data.get('dealer_ids', [])
        finalize     = bool(data.get('finalize', False))

        if not warehouse_id or not company_id:
            return {'success': False, 'msg': 'warehouse_id and company_id are required'}, 400

        # company_id is caller-supplied — confirm this user is actually mapped to it.
        try:
            resolve_company_scope(current_user, company_id)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        if not dealer_ids:
            return {'success': False, 'msg': 'At least one dealer_id is required'}, 400

        try:
            sheet_number = SupplySheetCounter.next_for_warehouse(warehouse_id)
            rows         = _fetch_supply_sheet_data(warehouse_id, company_id, dealer_ids)
            pdf_bytes    = _build_pdf(sheet_number, rows)

            if finalize:
                orders_moved = _finalize_orders(warehouse_id, company_id, dealer_ids, current_user.id)
                logger.info(
                    "Supply sheet finalized — orders moved to Dispatch Ready",
                    extra={
                        "warehouse_id": warehouse_id,
                        "company_id":   company_id,
                        "orders_moved": orders_moved,
                        "user_id":      current_user.id,
                    }
                )

            filename = (
                f"supply_sheet_{sheet_number}_{date.today().strftime('%d-%m-%y')}.pdf"
            )
            return send_file(
                BytesIO(pdf_bytes),
                mimetype='application/pdf',
                as_attachment=False,          # inline so browser can preview
                download_name=filename,
            )

        except Exception as e:
            logger.exception("Error generating supply sheet PDF")
            return {'success': False, 'msg': f'Error generating supply sheet: {str(e)}'}, 400


# ---------------------------------------------------------------------------
# Finalize helper — transitions Invoiced orders to Dispatch Ready
# ---------------------------------------------------------------------------

def _finalize_orders(warehouse_id: int, company_id: int, dealer_ids: list, user_id: int) -> int:
    """
    Bulk-transition all Invoiced potential_orders for the given dealers to
    'Dispatch Ready' and write audit rows to order_state_history.

    Returns the number of orders moved.
    """
    from datetime import datetime

    if not dealer_ids:
        return 0

    now          = datetime.utcnow()
    placeholders = ', '.join(['%s'] * len(dealer_ids))

    pf_inv_sql, pf_inv_params = partition_filter('invoice',         alias='i')
    pf_po_sql,  pf_po_params  = partition_filter('potential_order', alias='po')

    # Resolve 'Dispatch Ready' state_id
    state_rows = mysql_manager.execute_query(
        "SELECT state_id FROM order_state WHERE state_name = %s", ('Dispatch Ready',)
    )
    if not state_rows:
        logger.error("'Dispatch Ready' state not found in order_states table")
        return 0
    dispatch_ready_id = state_rows[0]['state_id']

    # Find Invoiced potential_orders for the selected dealers
    order_rows = mysql_manager.execute_query(
        f"""
        SELECT DISTINCT po.potential_order_id
        FROM potential_order po
        JOIN invoice i ON i.original_order_id = po.original_order_id
                     AND i.warehouse_id        = po.warehouse_id
                     AND i.company_id          = po.company_id
                     AND {pf_inv_sql}
        WHERE {pf_po_sql}
          AND po.warehouse_id = %s
          AND po.company_id   = %s
          AND po.status       = 'Invoiced'
          AND i.dealer_id IN ({placeholders})
        """,
        pf_inv_params + pf_po_params + (warehouse_id, company_id) + tuple(dealer_ids)
    )

    if not order_rows:
        return 0

    po_ids      = [r['potential_order_id'] for r in order_rows]
    po_ph       = ', '.join(['%s'] * len(po_ids))

    # Bulk UPDATE potential_order → Dispatch Ready
    mysql_manager.execute_query(
        f"""UPDATE potential_order
            SET status = 'Dispatch Ready', updated_at = %s
            WHERE potential_order_id IN ({po_ph})""",
        (now,) + tuple(po_ids),
        fetch=False
    )

    # Bulk INSERT order_state_history
    hist_params = [(po_id, dispatch_ready_id, user_id, now) for po_id in po_ids]
    with mysql_manager.get_cursor() as cursor:
        cursor.executemany(
            """INSERT INTO order_state_history
               (potential_order_id, state_id, changed_by, changed_at)
               VALUES (%s, %s, %s, %s)""",
            hist_params
        )

    return len(po_ids)


# ---------------------------------------------------------------------------
# Data fetch helpers
# ---------------------------------------------------------------------------

def _fetch_supply_sheet_data(warehouse_id: int, company_id: int, dealer_ids: list) -> list:
    """
    Return one dict per invoice row for the selected dealers.
    Sorted by: dealer_name ASC → order_type ASC → invoice_date ASC.

    Each dict contains:
      invoice_number, original_order_id, dealer_name, town, order_type,
      invoice_value, box_count, invoice_date,
      oil_products: { product_label: qty }   — only for ZGOI orders
      (product_label is the product description)
    """
    if not dealer_ids:
        return []

    placeholders = ', '.join(['%s'] * len(dealer_ids))
    pf_inv_sql, pf_inv_params = partition_filter('invoice',                  alias='i')
    pf_po_sql,  pf_po_params  = partition_filter('potential_order',          alias='po')
    pf_pop_sql, pf_pop_params = partition_filter('potential_order_product',  alias='pop')

    # ── Core invoice + order query ────────────────────────────────────────
    # Only include orders currently in 'Invoiced' state (not yet dispatched).
    invoice_rows = mysql_manager.execute_query(
        f"""
        SELECT
            i.invoice_id,
            i.invoice_number,
            i.original_order_id,
            i.invoice_round_off_amount   AS invoice_value,
            i.invoice_date,
            d.name                       AS dealer_name,
            d.town,
            po.potential_order_id,
            po.box_count,
            po.order_type
        FROM invoice i
        JOIN dealer d ON i.dealer_id = d.dealer_id
        JOIN potential_order po
               ON po.original_order_id = i.original_order_id
              AND po.warehouse_id      = i.warehouse_id
              AND po.company_id        = i.company_id
              AND {pf_po_sql}
              AND po.status = 'Invoiced'
        WHERE {pf_inv_sql}
          AND i.warehouse_id = %s
          AND i.company_id   = %s
          AND i.dealer_id IN ({placeholders})
        ORDER BY d.name ASC, po.order_type ASC, i.invoice_date ASC
        """,
        pf_po_params + pf_inv_params + (warehouse_id, company_id) + tuple(dealer_ids)
    )

    if not invoice_rows:
        return []

    # ── Collect potential_order_ids for ZGOI orders ───────────────────────
    zgoi_po_ids = [
        r['potential_order_id']
        for r in invoice_rows
        if r.get('order_type', '').upper() == 'ZGOI' and r.get('potential_order_id')
    ]

    # oil_map: { potential_order_id: { product_label: qty } }
    # product_label = the product description
    oil_map = {}
    if zgoi_po_ids:
        po_placeholders = ', '.join(['%s'] * len(zgoi_po_ids))
        product_rows = mysql_manager.execute_query(
            f"""
            SELECT
                pop.potential_order_id,
                p.description AS product_label,
                pop.quantity    AS qty
            FROM potential_order_product pop
            JOIN product p ON pop.product_id = p.product_id
            WHERE {pf_pop_sql}
              AND pop.potential_order_id IN ({po_placeholders})
            """,
            pf_pop_params + tuple(zgoi_po_ids)
        )
        for pr in (product_rows or []):
            po_id = pr['potential_order_id']
            label = (pr['product_label'] or '').strip()
            qty   = pr['qty'] or 0
            oil_map.setdefault(po_id, {})[label] = qty

    # ── Assemble result rows ──────────────────────────────────────────────
    result = []
    for r in invoice_rows:
        po_id        = r.get('potential_order_id')
        oil_products = oil_map.get(po_id, {}) if po_id else {}
        result.append({
            'invoice_number':    r['invoice_number'] or '',
            'original_order_id': r['original_order_id'] or '',
            'dealer_name':       r['dealer_name'] or '',
            'town':              r['town'] or '',
            'order_type':        r['order_type'] or '',
            'invoice_value':     float(r['invoice_value'] or 0),
            'box_count':         int(r['box_count'] or 0),
            'invoice_date':      r['invoice_date'],
            'oil_products':      oil_products,
        })

    return result


# ---------------------------------------------------------------------------
# PDF builder
# ---------------------------------------------------------------------------

def _build_pdf(sheet_number: str, rows: list, sheet_date=None, order_type=True) -> bytes:
    """
    Build the supply sheet PDF using ReportLab.

    Layout:
      - Title row : "Supply Sheet No: {sheet_number}"
      - Sub-header: Date | Driver: ___ | Approved by: ___
      - "DESCRIPTION OIL IN PCS" spanning the dynamic oil columns
      - Data table with fixed columns (incl. Order Type) + dynamic product columns
      - TOTAL row at the bottom

    Rows are pre-sorted: dealer name → order type → invoice date.
    order_type=False leaves the Order Type column out (the per-invoice IRN sheet).
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    )
    from reportlab.lib.enums import TA_CENTER, TA_LEFT

    # ── Collect all unique oil product labels (preserving first-seen order) ──
    oil_labels = []
    seen = set()
    for r in rows:
        for label in r['oil_products']:
            if label not in seen:
                oil_labels.append(label)
                seen.add(label)

    FIXED_COLS  = ['Invoice No.', 'Order No.', 'Order Type', 'Account Name', 'Town',
                   'Invoice Value', 'Cases']
    if not order_type:
        FIXED_COLS.remove('Order Type')
    TRAIL_COLS  = ['Invoice Date']
    all_columns = FIXED_COLS + oil_labels + TRAIL_COLS
    n_cols      = len(all_columns)

    # ── Styles ────────────────────────────────────────────────────────────
    styles       = getSampleStyleSheet()
    header_style = styles['Heading2']
    header_style.alignment = TA_CENTER

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
    )

    today_str = (sheet_date or date.today()).strftime('%d-%m-%y')

    # ── Colour palette ────────────────────────────────────────────────────
    HEADER_BG   = colors.HexColor('#4472C4')
    OIL_BG      = colors.HexColor('#70AD47')
    SUBHDR_BG   = colors.HexColor('#BDD7EE')
    TOTAL_BG    = colors.HexColor('#D9D9D9')
    WHITE       = colors.white
    LIGHT_GREY  = colors.HexColor('#F2F2F2')

    bold_center = dict(fontName='Helvetica-Bold', fontSize=7, alignment=TA_CENTER)
    bold_left   = dict(fontName='Helvetica-Bold', fontSize=7, alignment=TA_LEFT)
    norm_center = dict(fontName='Helvetica',      fontSize=7, alignment=TA_CENTER)
    norm_left   = dict(fontName='Helvetica',      fontSize=7, alignment=TA_LEFT)

    def P(text, **kwargs):
        style = styles['Normal'].clone('tmp')
        for k, v in kwargs.items():
            setattr(style, k, v)
        return Paragraph(str(text), style)

    table_data = []

    # Row 0 — title
    title_text = f"Supply Sheet No: {sheet_number}"
    title_cell = P(title_text, **bold_center)
    table_data.append([title_cell] + [''] * (n_cols - 1))

    # Row 1 — date / driver / approved
    date_label = P(today_str, **bold_center)
    driver_lbl = P('Driver: ____________________________', **bold_left)
    approv_lbl = P('Approved by: ____________________________', **bold_left)
    seg1  = 2            # date spans first 2 cols
    seg2  = n_cols - 4   # driver spans middle
    seg3  = 2            # approved spans last 2
    row1  = [date_label] + [''] * (seg1 - 1) + [driver_lbl] + [''] * (seg2 - 1) + [approv_lbl] + ['']
    table_data.append(row1[:n_cols])

    # Row 2 — "DESCRIPTION OIL IN PCS" spanning oil columns (if any)
    if oil_labels:
        oil_header_row = [''] * n_cols
        oil_start = len(FIXED_COLS)
        oil_header_row[oil_start] = P('DESCRIPTION OIL IN PCS', **bold_center)
        table_data.append(oil_header_row)
    else:
        table_data.append([''] * n_cols)

    # Row 3 — column headers
    col_header_row = [P(c, **bold_center) for c in all_columns]
    table_data.append(col_header_row)

    # Data rows
    total_value = 0.0
    total_cases = 0
    oil_totals  = {lbl: 0 for lbl in oil_labels}

    for i, r in enumerate(rows):
        inv_date = r['invoice_date']
        if isinstance(inv_date, datetime):
            inv_date_str = inv_date.strftime('%d-%m-%y')
        elif inv_date:
            inv_date_str = str(inv_date)[:10]
        else:
            inv_date_str = ''

        inv_val   = r['invoice_value']
        box_cnt   = r['box_count']
        total_value += inv_val
        total_cases += box_cnt

        data_row = [
            P(r['invoice_number'],    **norm_center),
            P(r['original_order_id'], **norm_center),
            P(r['order_type'],        **norm_center),
            P(r['dealer_name'],       **norm_left),
        ] if order_type else [
            P(r['invoice_number'],    **norm_center),
            P(r['original_order_id'], **norm_center),
            P(r['dealer_name'],       **norm_left),
        ]
        data_row += [
            P(r['town'],              **norm_center),
            P(f"{inv_val:,.0f}",      **norm_center),
            P(str(box_cnt) if box_cnt else '-', **norm_center),
        ]
        for lbl in oil_labels:
            qty = r['oil_products'].get(lbl, '')
            oil_totals[lbl] += qty if isinstance(qty, int) else 0
            data_row.append(P(str(qty) if qty else '', **norm_center))
        data_row.append(P(inv_date_str, **norm_center))

        table_data.append(data_row)

    # Total row
    total_row = [P('', **bold_center)] * n_cols
    town_i = FIXED_COLS.index('Town')
    total_row[town_i]     = P('TOTAL', **bold_center)
    total_row[town_i + 1] = P(f"{total_value:,.0f}", **bold_center)
    total_row[town_i + 2] = P(str(total_cases), **bold_center)
    for j, lbl in enumerate(oil_labels):
        t = oil_totals[lbl]
        total_row[len(FIXED_COLS) + j] = P(str(t) if t else '0', **bold_center)
    table_data.append(total_row)

    # ── Column widths ─────────────────────────────────────────────────────
    # Landscape A4: ~277 mm usable (297 - 20 mm margins).
    # Hard constraint: every column must fit on one page width.
    # When there are many dynamic oil columns the widths are scaled down
    # proportionally — narrow columns wrap their text (Paragraph cells grow
    # taller) instead of overflowing the page horizontally.
    page_w_mm = (landscape(A4)[0] - 20 * mm) / mm

    # Preferred widths (mm) — used when there is enough room
    pref_fixed = [28, 42, 20, 38, 22, 22, 14]    # Invoice No … Cases
    if not order_type:
        del pref_fixed[2]
    pref_trail = [20]                              # Invoice Date
    pref_oil   = 20                                # per oil product column

    n_oil           = len(oil_labels)
    total_preferred = sum(pref_fixed) + sum(pref_trail) + n_oil * pref_oil

    # Always scale to exactly fill the full page width — stretches when there
    # is spare room, shrinks (with text wrapping) when columns are many.
    scale   = page_w_mm / total_preferred
    fixed_w = [w * scale for w in pref_fixed]
    trail_w = [w * scale for w in pref_trail]
    oil_w   = [pref_oil * scale] * n_oil

    col_widths = [(w * mm) for w in fixed_w + oil_w + trail_w]

    # ── Build Table ───────────────────────────────────────────────────────
    t = Table(table_data, colWidths=col_widths, repeatRows=4)

    n_data  = len(rows)

    style_cmds = [
        # Grid
        ('GRID',        (0, 0), (-1, -1), 0.4, colors.grey),
        ('VALIGN',      (0, 0), (-1, -1), 'MIDDLE'),

        # Title row (row 0) — spans full width, blue bg
        ('SPAN',        (0, 0), (-1, 0)),
        ('BACKGROUND',  (0, 0), (-1, 0), HEADER_BG),
        ('TEXTCOLOR',   (0, 0), (-1, 0), WHITE),
        ('FONTSIZE',    (0, 0), (-1, 0), 9),
        ('TOPPADDING',  (0, 0), (-1, 0), 4),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 4),

        # Date/driver row (row 1)
        ('SPAN',        (0, 1), (seg1 - 1, 1)),
        ('SPAN',        (seg1, 1), (seg1 + seg2 - 1, 1)),
        ('SPAN',        (seg1 + seg2, 1), (n_cols - 1, 1)),
        ('BACKGROUND',  (0, 1), (-1, 1), SUBHDR_BG),

        # "DESCRIPTION OIL IN PCS" row (row 2)
        ('BACKGROUND',  (0, 2), (-1, 2), SUBHDR_BG),

        # Column header row (row 3)
        ('BACKGROUND',  (0, 3), (-1, 3), HEADER_BG),
        ('TEXTCOLOR',   (0, 3), (-1, 3), WHITE),
        ('FONTSIZE',    (0, 3), (-1, 3), 7),
        ('WORDWRAP',    (0, 3), (-1, 3), True),

        # Total row (last)
        ('BACKGROUND',  (0, -1), (-1, -1), TOTAL_BG),
        ('FONTNAME',    (0, -1), (-1, -1), 'Helvetica-Bold'),
    ]

    # Oil columns header span + green background (row 2)
    if oil_labels:
        oil_s = len(FIXED_COLS)
        oil_e = oil_s + len(oil_labels) - 1
        style_cmds += [
            ('SPAN',       (oil_s, 2), (oil_e, 2)),
            ('BACKGROUND', (oil_s, 2), (oil_e, 2), OIL_BG),
            ('TEXTCOLOR',  (oil_s, 2), (oil_e, 2), WHITE),
        ]

    # Alternating row background for data rows (rows 4 .. 4+n_data-1)
    for i in range(n_data):
        if i % 2 != 0:
            style_cmds.append(
                ('BACKGROUND', (0, 4 + i), (-1, 4 + i), LIGHT_GREY)
            )

    t.setStyle(TableStyle(style_cmds))

    # ── Build document ────────────────────────────────────────────────────
    elements = [t]
    doc.build(elements)

    return buf.getvalue()


# ---------------------------------------------------------------------------
# IRN'd invoices: close picking, one supply sheet per invoice (irn_close.py)
# ---------------------------------------------------------------------------

def _irn_scope(current_user):
    return resolve_company_scope(current_user, request.args.get('company_id', type=int))


@rest_api.route('/api/supply-sheet/irn-upload')
class SupplySheetIrnUpload(Resource):
    """One or more IRN'd invoice PDFs (form field `files`). Each one closes the picking
    of its invoice and makes that invoice's supply sheet; each is reported on its own, and
    one that cannot close changes nothing."""

    @token_required
    @active_required
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import irn_close
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        files = request.files.getlist('files') or request.files.getlist('file')
        if not files:
            return {'success': False, 'msg': 'choose the IRN\'d invoice PDF(s) to upload'}, 422
        # Uploaded against one row of the waiting list: only that invoice may close.
        expected = (request.form.get('expected_invoice') or '').strip() or None
        if expected and len(files) != 1:
            return {'success': False, 'msg': 'upload one PDF for this invoice'}, 422
        results = []
        for f in files[:50]:
            name = f.filename or 'invoice.pdf'
            if not name.lower().endswith('.pdf'):
                results.append({'file': name, 'ok': False,
                                'msg': f'{name} is not a PDF — nothing was uploaded.'})
                continue
            try:
                res = irn_close.close_with_irn(f.read(), name, company_ids,
                                               getattr(current_user, 'id', None),
                                               expected_invoice=expected)
                results.append({'file': name, 'ok': True, **res})
            except irn_close.IrnCloseError as e:
                results.append({'file': name, 'ok': False, 'msg': str(e)})
            except Exception as e:
                logger.exception("IRN upload failed", extra={'source_file': name})
                results.append({'file': name, 'ok': False,
                                'msg': f'{name}: could not be processed ({e}) — nothing was changed.'})
        return {'success': True, 'results': results}, 200


@rest_api.route('/api/supply-sheet/cancelled-invoices')
class SupplySheetCancelledInvoices(Resource):
    """Bizom's Cancelled Invoices report (form field `file`, CSV or Excel). Each invoice in
    it whose order is still in Picking or Dispatch Ready is cancelled (cancelled_report.py);
    the rest are reported and left alone. One result per invoice."""

    @token_required
    @active_required
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import cancelled_report
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'choose the Cancelled Invoices report to upload'}, 422
        name = f.filename or 'report.csv'
        if not name.lower().endswith(('.csv', '.xlsx', '.xls')):
            return {'success': False,
                    'msg': f'{name} is not a CSV or Excel file — nothing was changed.'}, 422
        try:
            entries = cancelled_report.parse(f.read(), name)
        except cancelled_report.CancelledReportError as e:
            return {'success': False, 'msg': f'{e} Nothing was changed.'}, 422
        results = cancelled_report.apply(entries, company_ids, getattr(current_user, 'id', None))
        return {'success': True, 'file': name, 'results': results}, 200


@rest_api.route('/api/supply-sheet/awaiting-irn')
class SupplySheetAwaitingIrn(Resource):
    """Invoices whose picklist has been downloaded and that wait for their IRN'd copy
    (?search= invoice / order / dealer)."""

    @token_required
    @active_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import irn_close
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        return {'success': True,
                'invoices': irn_close.awaiting(company_ids, (request.args.get('search') or '').strip())}, 200


@rest_api.route('/api/supply-sheet/invoice-sheets')
class SupplySheetInvoiceSheets(Resource):
    """The supply sheets made by IRN uploads, newest first (?search= invoice / order / SS no.)."""

    @token_required
    @active_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import irn_close
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        return {'success': True,
                'sheets': irn_close.list_sheets(company_ids, (request.args.get('search') or '').strip())}, 200


@rest_api.route('/api/supply-sheet/invoice-sheets/<int:sheet_id>/pdf')
class SupplySheetInvoiceSheetPdf(Resource):
    """One invoice's supply sheet as a PDF. Downloadable any number of times."""

    @token_required
    @active_required
    def get(self, current_user, sheet_id):
        from api.modules.logistics.supply_sheet import irn_close
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        out = irn_close.sheet_pdf(sheet_id, company_ids)
        if not out:
            return {'success': False, 'msg': 'supply sheet not found'}, 404
        name, pdf = out
        resp = send_file(BytesIO(pdf), mimetype='application/pdf', as_attachment=True,
                         download_name=name)
        resp.headers['Access-Control-Expose-Headers'] = 'Content-Disposition'
        return resp


# ---------------------------------------------------------------------------
# The dealer supply sheet: chosen invoices of one dealer (dealer_sheet.py)
# ---------------------------------------------------------------------------

@rest_api.route('/api/supply-sheet/pending-dealers')
class SupplySheetPendingDealers(Resource):
    """Dealers with Dispatch Ready invoices that are on no supply sheet yet."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import dealer_sheet
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        return {'success': True, 'dealers': dealer_sheet.pending_dealers(company_ids)}, 200


@rest_api.route('/api/supply-sheet/pending-invoices')
class SupplySheetPendingInvoices(Resource):
    """?dealer_key= — that dealer's invoices waiting for a supply sheet."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import dealer_sheet
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        key = (request.args.get('dealer_key') or '').strip()
        if not key:
            return {'success': False, 'msg': 'choose a dealer'}, 400
        return {'success': True, 'invoices': dealer_sheet.pending_invoices(company_ids, key)}, 200


@rest_api.route('/api/supply-sheet/dealer-sheet')
class SupplySheetDealerSheet(Resource):
    """JSON {potential_order_ids: [...], cases: {potential_order_id: n}, preview: bool}. Preview: the PDF, nothing changes.
    Otherwise the sheet is numbered, its invoices recorded and their orders dispatched."""

    @token_required
    @active_required
    @supply_sheet_required
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import dealer_sheet
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        data = request.get_json(silent=True) or {}
        try:
            if data.get('preview'):
                name, pdf = dealer_sheet.preview(company_ids, data.get('potential_order_ids'),
                                                 data.get('cases'), getattr(current_user, 'name', '') or '')
                number = None
            else:
                name, pdf, number = dealer_sheet.make(company_ids, data.get('potential_order_ids'),
                                                      data.get('cases'), getattr(current_user, 'id', None),
                                                      getattr(current_user, 'name', '') or '')
        except dealer_sheet.DealerSheetError as e:
            return {'success': False, 'msg': str(e)}, 409
        except (TypeError, ValueError):
            return {'success': False, 'msg': 'potential_order_ids must be a list of ids'}, 400
        resp = send_file(BytesIO(pdf), mimetype='application/pdf',
                         as_attachment=not data.get('preview'), download_name=name)
        resp.headers['Access-Control-Expose-Headers'] = 'Content-Disposition, X-Sheet-Number'
        if number:
            resp.headers['X-Sheet-Number'] = number
        return resp


# ---------------------------------------------------------------------------
# Supply Sheet → Return: invoices not delivered that day (sheet_return.py)
# ---------------------------------------------------------------------------

@rest_api.route('/api/supply-sheet/return/sheets')
class SupplySheetReturnSheets(Resource):
    """Recent supply sheets with invoices that can come back: parties, invoices, cases."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import sheet_return
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        return {'success': True, 'sheets': sheet_return.sheets(company_ids)}, 200


@rest_api.route('/api/supply-sheet/return')
class SupplySheetReturn(Resource):
    """JSON {items: [{supply_sheet_id, cases}]} — invoices of one sheet that came back."""

    @token_required
    @active_required
    @supply_sheet_required
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import sheet_return
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        data = request.get_json(silent=True) or {}
        try:
            out = sheet_return.record(company_ids, data.get('items'), getattr(current_user, 'id', None),
                                      getattr(current_user, 'name', '') or getattr(current_user, 'username', '') or '')
        except sheet_return.SheetReturnError as e:
            return {'success': False, 'msg': str(e)}, 409
        except (TypeError, ValueError):
            return {'success': False, 'msg': 'items must be a list of {supply_sheet_id, cases}'}, 400
        return {'success': True, **out}, 200


@rest_api.route('/api/supply-sheet/return/recent')
class SupplySheetReturnRecent(Resource):
    """The latest supply sheet returns recorded, newest first."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import sheet_return
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        return {'success': True, 'returns': sheet_return.recent(company_ids)}, 200


@rest_api.route('/api/supply-sheet/history')
class SupplySheetHistory(Resource):
    """?from=&to= (YYYY-MM-DD, IST days; default the last 7) &search= — every invoice put on
    a supply sheet on those days: sheet, route, party, invoice, and whether it came back."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import history
        try:
            company_ids = _irn_scope(current_user)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        try:
            out = history.history(company_ids, request.args.get('from'), request.args.get('to'),
                                  request.args.get('search') or '')
        except history.HistoryError as e:
            return {'success': False, 'msg': str(e)}, 400
        return {'success': True, **out}, 200


# ---------------------------------------------------------------------------
# The route supply sheet: the chosen invoices of one route's dealers (route_sheet.py)
# ---------------------------------------------------------------------------

def _scope_or_403(current_user):
    try:
        return _irn_scope(current_user), None
    except CompanyAccessDenied as e:
        return None, ({'success': False, 'msg': str(e)}, 403)


@rest_api.route('/api/supply-sheet/route-pending')
class SupplySheetRoutePending(Resource):
    """Active routes with their waiting invoices; dealers with waiting invoices on no route."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import route_sheet
        company_ids, err = _scope_or_403(current_user)
        if err:
            return err
        return {'success': True, **route_sheet.pending_routes(company_ids)}, 200


@rest_api.route('/api/supply-sheet/route-invoices')
class SupplySheetRouteInvoices(Resource):
    """?route_id= — that route's invoices waiting for a supply sheet."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import route_sheet
        company_ids, err = _scope_or_403(current_user)
        if err:
            return err
        try:
            route_id = int(request.args.get('route_id'))  # 0: the Unmapped route
        except (TypeError, ValueError):
            return {'success': False, 'msg': 'choose a route'}, 400
        try:
            return {'success': True, 'invoices': route_sheet.route_invoices(company_ids, route_id)}, 200
        except route_sheet.SheetError as e:
            return {'success': False, 'msg': str(e)}, 409


@rest_api.route('/api/supply-sheet/route-sheet')
class SupplySheetRouteSheet(Resource):
    """JSON {route_id, potential_order_ids: [...], cases: {potential_order_id: n}, preview: bool}.
    Preview: the PDF, nothing changes. Otherwise the sheet is numbered, its invoices recorded
    and their orders dispatched."""

    @token_required
    @active_required
    @supply_sheet_required
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import route_sheet
        company_ids, err = _scope_or_403(current_user)
        if err:
            return err
        data = request.get_json(silent=True) or {}
        try:
            if data.get('preview'):
                name, pdf = route_sheet.preview(company_ids, data.get('route_id'), data.get('potential_order_ids'),
                                                data.get('cases'), getattr(current_user, 'name', '') or '')
                number = None
            else:
                name, pdf, number = route_sheet.make(company_ids, data.get('route_id'),
                                                     data.get('potential_order_ids'), data.get('cases'),
                                                     getattr(current_user, 'id', None),
                                                     getattr(current_user, 'name', '') or '')
        except route_sheet.SheetError as e:
            return {'success': False, 'msg': str(e)}, 409
        except (TypeError, ValueError):
            return {'success': False, 'msg': 'potential_order_ids must be a list of ids'}, 400
        resp = send_file(BytesIO(pdf), mimetype='application/pdf',
                         as_attachment=not data.get('preview'), download_name=name)
        resp.headers['Access-Control-Expose-Headers'] = 'Content-Disposition, X-Sheet-Number'
        if number:
            resp.headers['X-Sheet-Number'] = number
        return resp


# ---------------------------------------------------------------------------
# Routes: which dealers go out together (routes.py). Anyone with Supply Sheet.
# ---------------------------------------------------------------------------

def _admin_only(f):
    """City and dealer route changes (setting, taking off, the mapping uploads): admins only."""
    from functools import wraps

    @wraps(f)
    def wrapper(*args, **kwargs):
        current_user = args[1] if len(args) > 1 else kwargs.get('current_user')
        if not current_user or getattr(current_user, 'role', None) != 'admin':
            return {'success': False, 'msg': 'Only an admin can change the route of a city or a dealer.'}, 403
        return f(*args, **kwargs)

    return wrapper


def _route_error(e):
    return {'success': False, 'msg': str(e), 'code': e.code, **e.data}, (404 if e.code == 'not_found' else 409)


@rest_api.route('/api/supply-sheet/routes')
class SupplySheetRoutes(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        return {'success': True, 'routes': routes.list_routes(), 'last_mapping': routes.last_mapping(),
                'unrouted_count': len(routes.unrouted_dealers())}, 200

    @token_required
    @active_required
    @supply_sheet_required
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        data = request.get_json(silent=True) or {}
        try:
            return {'success': True, 'route': routes.create_route(data.get('name'), current_user)}, 200
        except routes.RouteError as e:
            return _route_error(e)


@rest_api.route('/api/supply-sheet/routes/<int:route_id>')
class SupplySheetRoute(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    def patch(self, current_user, route_id):
        from api.modules.logistics.supply_sheet import routes
        data = request.get_json(silent=True) or {}
        try:
            if 'name' in data:
                routes.rename_route(route_id, data.get('name'), current_user)
            if 'is_active' in data:
                routes.set_active(route_id, bool(data.get('is_active')), current_user)
        except routes.RouteError as e:
            return _route_error(e)
        return {'success': True}, 200


@rest_api.route('/api/supply-sheet/routes/<int:route_id>/dealers')
class SupplySheetRouteDealers(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user, route_id):
        from api.modules.logistics.supply_sheet import routes
        try:
            return {'success': True, **routes.route_dealers(route_id)}, 200
        except routes.RouteError as e:
            return _route_error(e)

    @token_required
    @active_required
    @supply_sheet_required
    @_admin_only
    def post(self, current_user, route_id):
        from api.modules.logistics.supply_sheet import routes
        data = request.get_json(silent=True) or {}
        try:
            dealer_id = int(data.get('dealer_id'))
        except (TypeError, ValueError):
            return {'success': False, 'msg': 'choose a dealer'}, 400
        try:
            return {'success': True, **routes.add_dealer(route_id, dealer_id, current_user,
                                                       move=bool(data.get('move')))}, 200
        except routes.RouteError as e:
            return _route_error(e)


@rest_api.route('/api/supply-sheet/routes/<int:route_id>/dealers/<int:dealer_id>')
class SupplySheetRouteDealer(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    @_admin_only
    def delete(self, current_user, route_id, dealer_id):
        from api.modules.logistics.supply_sheet import routes
        try:
            routes.remove_dealer(route_id, dealer_id, current_user)
        except routes.RouteError as e:
            return _route_error(e)
        return {'success': True}, 200


@rest_api.route('/api/supply-sheet/route-dealer-search')
class SupplySheetRouteDealerSearch(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        return {'success': True, 'dealers': routes.search_dealers(request.args.get('q'))}, 200


@rest_api.route('/api/supply-sheet/unrouted-dealers')
class SupplySheetUnroutedDealers(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        return {'success': True, 'dealers': routes.unrouted_dealers()}, 200


@rest_api.route('/api/supply-sheet/route-history')
class SupplySheetRouteHistory(Resource):

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        return {'success': True, 'history': routes.history()}, 200


@rest_api.route('/api/supply-sheet/route-mapping')
class SupplySheetRouteMapping(Resource):
    """GET: the whole route mapping as Excel. POST (form: file, confirm): confirm absent →
    the file checked against the dealers and the current mapping (nothing changes);
    confirm=1 → the mapping REPLACED by the file's, refused while any row has an error."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        data = routes.export_xlsx()
        resp = send_file(BytesIO(data), as_attachment=True,
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         download_name=f'route_mapping_{date.today():%Y%m%d}.xlsx')
        resp.headers['Access-Control-Expose-Headers'] = 'Content-Disposition'
        return resp

    @token_required
    @active_required
    @supply_sheet_required
    @_admin_only
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        f = request.files.get('file')
        if not f or not f.filename:
            return {'success': False, 'msg': 'Choose the route mapping file.'}, 400
        data = f.read()
        try:
            if request.form.get('confirm') in ('1', 'true', 'yes'):
                return {'success': True, 'applied': True, **routes.apply_upload(data, f.filename, current_user)}, 200
            chk = routes.check_upload(data, f.filename)
            chk.pop('_plan', None)
            return {'success': True, 'applied': False, **chk}, 200
        except routes.RouteError as e:
            return _route_error(e)


@rest_api.route('/api/supply-sheet/route-cities')
class SupplySheetRouteCities(Resource):
    """GET: every city with its route (transporter), outlets and dealers.
    PUT {city, route_id}: give the city that route; route_id null: no route."""

    @token_required
    @active_required
    @supply_sheet_required
    def get(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        return {'success': True, 'cities': routes.list_cities()}, 200

    @token_required
    @active_required
    @supply_sheet_required
    @_admin_only
    def put(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        data = request.get_json(silent=True) or {}
        try:
            rid = int(data['route_id']) if data.get('route_id') else None
        except (TypeError, ValueError):
            return {'success': False, 'msg': 'route_id must be a number'}, 400
        try:
            routes.set_city(data.get('city'), rid, current_user)
        except routes.RouteError as e:
            return _route_error(e)
        return {'success': True}, 200


@rest_api.route('/api/supply-sheet/route-city-mapping')
class SupplySheetRouteCityMapping(Resource):
    """POST (form: file, confirm): a City | Transporter file. confirm absent → checked
    against the current city mapping (nothing changes); confirm=1 → the city mapping
    REPLACED by the file's, refused while any row has an error."""

    @token_required
    @active_required
    @supply_sheet_required
    @_admin_only
    def post(self, current_user):
        from api.modules.logistics.supply_sheet import routes
        f = request.files.get('file')
        if not f or not f.filename:
            return {'success': False, 'msg': 'Choose the City | Transporter file.'}, 400
        data = f.read()
        try:
            if request.form.get('confirm') in ('1', 'true', 'yes'):
                return {'success': True, 'applied': True,
                        **routes.apply_city_upload(data, f.filename, current_user)}, 200
            chk = routes.check_city_upload(data, f.filename)
            chk.pop('_plan', None)
            return {'success': True, 'applied': False, **chk}, 200
        except routes.RouteError as e:
            return _route_error(e)

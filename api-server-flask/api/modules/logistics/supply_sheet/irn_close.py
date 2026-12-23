# -*- encoding: utf-8 -*-
"""Closing picking with the IRN'd invoice.

The picking flow, one invoice at a time:

  1. The invoice is uploaded (Upload Invoices / Upload Orders): it becomes an order with
     its lines, Open, and its picklist can be downloaded.
  2. The picklist is downloaded ONCE: the order moves to Picking (picklist_issue).
  3. The invoice is IRN'd outside this app, and the IRN'd copy is uploaded here. That
     closes the picking: the invoice is stored with its IRN, the order passes through
     Invoiced to Dispatch Ready and the picklist is closed.
  4. On the Supply Sheet page the user puts that dealer's Dispatch Ready invoices on a
     supply sheet, which marks them dispatched (dealer_sheet.py).

An IRN'd invoice is matched to its order by INVOICE number — an order part fulfilled is
billed on two invoices, each its own picklist, so the order number alone cannot say which.
Nothing is changed unless every check passes; the whole close is one transaction.
"""

import io
from datetime import datetime

from api.db_manager import mysql_manager
from api.core.logging import get_logger

logger = get_logger(__name__)

STATUS_CLOSED = 'closed'


class IrnCloseError(Exception):
    """The IRN'd invoice cannot close a picking. The message says why, for the user."""


def _norm_code(code):
    """The code to compare by: upper case, with no spaces or line breaks, so a code that
    wrapped in a PDF cell still matches."""
    return ''.join(str(code or '').split()).upper()


def _order_for_invoice(invoice_number, company_ids):
    """The order (picklist) made from this invoice, or None. Earlier '-old' copies are
    ignored."""
    sql = """SELECT po.*, d.name AS dealer_name
               FROM potential_order po
               LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
              WHERE po.vin_number = %s
                AND po.original_order_id NOT REGEXP '-old[0-9]+$'"""
    params = [invoice_number]
    if company_ids is not None:
        if not company_ids:
            return None
        sql += f" AND po.company_id IN ({','.join(['%s'] * len(company_ids))})"
        params += list(company_ids)
    rows = mysql_manager.execute_query(sql + " ORDER BY po.potential_order_id DESC", tuple(params)) or []
    return rows[0] if rows else None


def sheet_for_invoice(invoice_number, company_ids=None):
    """The supply sheet already made for this invoice, or None."""
    sql = "SELECT * FROM supply_sheet_issue WHERE invoice_number = %s"
    params = [invoice_number]
    if company_ids is not None:
        if not company_ids:
            return None
        sql += f" AND company_id IN ({','.join(['%s'] * len(company_ids))})"
        params += list(company_ids)
    rows = mysql_manager.execute_query(sql + " ORDER BY supply_sheet_id DESC LIMIT 1", tuple(params)) or []
    return rows[0] if rows else None


def _order_lines(potential_order_id):
    """{PART: qty} of the order's lines, as uploaded with the invoice."""
    rows = mysql_manager.execute_query(
        """SELECT p.product_string AS code, SUM(pop.quantity) AS qty
             FROM potential_order_product pop
             JOIN product p ON p.product_id = pop.product_id
            WHERE pop.potential_order_id = %s
            GROUP BY p.product_string""", (potential_order_id,)) or []
    return {_norm_code(r['code']): float(r['qty'] or 0) for r in rows}


def _line_differences(invoice_lines, order_lines):
    """Where the IRN'd invoice's lines differ from the lines that were picked. [] when the
    same."""
    inv = {}
    for l in invoice_lines:
        inv[_norm_code(l['item_code'])] = inv.get(_norm_code(l['item_code']), 0.0) + float(l['quantity'] or 0)
    out = []
    for code in sorted(set(inv) | set(order_lines)):
        a, b = inv.get(code, 0.0), order_lines.get(code, 0.0)
        if abs(a - b) > 1e-6:
            out.append(f'{code}: {a:g} on the IRN\'d invoice, {b:g} on the picklist')
    return out


def _cases(potential_order_id):
    """Total cases of the order, worked out as on its picklist (0 when no case sizes)."""
    from api.modules.fulfillment.order import picklist
    lines = picklist._lines([potential_order_id]).get(potential_order_id, [])
    return sum(l['cases'] or 0 for l in lines)


def close_with_irn(data, filename, company_ids, user_id, parse=None, expected_invoice=None):
    """Close the picking of the invoice in this IRN'd PDF.

    `data` the PDF's bytes. Returns {status: 'closed' | 'already', invoice: {...}}:
    'already' when this invoice's picking was closed before (nothing changes). Raises
    IrnCloseError, with nothing changed, when it cannot close.
    `expected_invoice`: the invoice the user uploaded this against (a row of the waiting
    list); a PDF of any other invoice is refused rather than closing the wrong one.
    """
    from api.modules.fulfillment.invoice import tax_invoice_parser as T
    from api.modules.fulfillment.order.models import OrderState

    parse = parse or T.parse_tax_invoice
    try:
        doc = parse(io.BytesIO(data), filename)
    except T.TaxInvoiceParseError as e:
        raise IrnCloseError(f'{filename}: not a readable Tax Invoice — {e}')
    except Exception as e:
        logger.exception('IRN upload: could not read the PDF', extra={'source_file': filename})
        raise IrnCloseError(f'{filename}: could not read this PDF ({e})')

    inv_no = doc['invoice_number']
    if expected_invoice and str(expected_invoice).strip().upper() != str(inv_no or '').strip().upper():
        raise IrnCloseError(f'{filename} is invoice {inv_no}, not {expected_invoice} — choose the '
                            f'IRN\'d copy of {expected_invoice}. Nothing was changed.')
    if not doc.get('irn'):
        raise IrnCloseError(f'Invoice {inv_no} has no IRN on it — upload the invoice after it '
                            f'is IRN\'d.')

    po = _order_for_invoice(inv_no, company_ids)
    if not po:
        raise IrnCloseError(f'Invoice {inv_no} is not in the app — upload the invoice first '
                            f'(that makes its picklist), then pick it.')
    if str(po['original_order_id']) != str(doc['order_number']):
        raise IrnCloseError(f'Invoice {inv_no} is for order {doc["order_number"]} on the IRN\'d '
                            f'copy, but order {po["original_order_id"]} in the app.')
    if po['status'] in ('Dispatch Ready', 'Completed') and mysql_manager.execute_query(
            "SELECT 1 FROM invoice WHERE potential_order_id = %s AND invoice_number = %s LIMIT 1",
            (po['potential_order_id'], inv_no)):
        return {'status': 'already', 'invoice': _invoice_out(inv_no, po)}
    if po['status'] == 'Cancelled':
        why = mysql_manager.execute_query(
            """SELECT pi.cancelled_at, pi.cancel_reason, u.name AS by_name
                 FROM picklist_issue pi LEFT JOIN users u ON u.id = pi.cancelled_by
                WHERE pi.potential_order_id = %s AND pi.status = 'cancelled'
                ORDER BY pi.cancelled_at DESC LIMIT 1""", (po['potential_order_id'],)) or []
        w = why[0] if why else {}
        when = f" on {w['cancelled_at']:%d %b %Y}" if w.get('cancelled_at') else ''
        by = f" by {w['by_name']}" if w.get('by_name') else ''
        reason = f": {w['cancel_reason']}" if w.get('cancel_reason') else ''
        raise IrnCloseError(f'Invoice {inv_no} (order {po["original_order_id"]}) was cancelled'
                            f'{when}{by}{reason} — its picklist was cancelled, so its IRN\'d '
                            f'invoice cannot be uploaded. Nothing was changed.')
    if po['status'] == 'Open':
        raise IrnCloseError(f'Invoice {inv_no} (order {po["original_order_id"]}): its picklist '
                            f'has not been printed yet — print it (Picklist Print) and pick the order first.')
    if po['status'] != 'Picking':
        raise IrnCloseError(f'Invoice {inv_no} (order {po["original_order_id"]}) is '
                            f'{po["status"]}, not Picking — it cannot be closed again.')
    diffs = _line_differences(doc['lines'], _order_lines(po['potential_order_id']))
    if diffs:
        raise IrnCloseError(f'Invoice {inv_no}: the IRN\'d invoice does not match what was '
                            f'picked — ' + '; '.join(diffs[:8])
                            + (f' (and {len(diffs) - 8} more)' if len(diffs) > 8 else ''))

    totals = doc.get('totals') or {}
    value = totals.get('grand_total')
    party = doc.get('party') or {}
    now = datetime.utcnow()
    pid = po['potential_order_id']

    def state_id(name, description):
        s = OrderState.find_by_name(name)
        if not s:
            s = OrderState(state_name=name, description=description)
            s.save()
        return s.state_id

    invoiced_id = state_id('Invoiced', 'Invoice uploaded for order')
    ready_id = state_id('Dispatch Ready', 'Order is ready for dispatch')

    with mysql_manager.get_cursor() as c:
        # Picking -> Dispatch Ready only while still Picking: of two uploads of the same
        # invoice at once, one closes it and the other changes nothing.
        c.execute("""UPDATE potential_order
                        SET status = 'Dispatch Ready', invoice_submitted = 0, updated_at = %s
                      WHERE potential_order_id = %s AND status = 'Picking'""", (now, pid))
        if c.rowcount != 1:
            raise IrnCloseError(f'Invoice {inv_no} was closed by another upload just now.')

        c.execute(
            """INSERT INTO invoice
                   (potential_order_id, warehouse_id, company_id, dealer_id, invoice_number,
                    original_order_id, invoice_date, invoice_type, total_invoice_amount,
                    order_date, account_tin, round_off_amount, invoice_round_off_amount,
                    irn_number, irn_status, ack_number, ack_date, uploaded_by,
                    created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'Tax Invoice', %s, %s, %s, %s, %s,
                       %s, 'Generated', %s, %s, %s, %s, %s)""",
            (pid, po['warehouse_id'], po['company_id'], po['dealer_id'], inv_no,
             po['original_order_id'], doc.get('invoice_date'), value, doc.get('order_date'),
             party.get('gstin') or '', totals.get('round_off'), value,
             doc['irn'], doc.get('ack_number') or '', doc.get('ack_date'), user_id, now, now))

        # The final order record and its lines, as the Invoiced step makes them.
        c.execute("SELECT order_id FROM `order` WHERE potential_order_id = %s LIMIT 1", (pid,))
        row = c.fetchone()
        if row:
            order_id = row['order_id']
            c.execute("UPDATE `order` SET status = 'Dispatch Ready', updated_at = %s WHERE order_id = %s",
                      (now, order_id))
        else:
            c.execute("""INSERT INTO `order` (potential_order_id, order_number, status, box_count,
                                              created_at, updated_at)
                         VALUES (%s, %s, 'Dispatch Ready', %s, %s, %s)""",
                      (pid, f"ORD-{pid}-{now.strftime('%Y%m%d%H%M')}", po.get('box_count') or 1, now, now))
            order_id = c.lastrowid
            c.execute("""INSERT INTO order_product (order_id, product_id, quantity, mrp, total_price,
                                                    created_at, updated_at)
                         SELECT %s, product_id, quantity, mrp, total_price, %s, %s
                           FROM potential_order_product WHERE potential_order_id = %s""",
                      (order_id, now, now, pid))

        c.executemany("""INSERT INTO order_state_history (potential_order_id, state_id, changed_by, changed_at)
                         VALUES (%s, %s, %s, %s)""",
                      [(pid, invoiced_id, user_id, now), (pid, ready_id, user_id, now)])

        c.execute("""UPDATE picklist_issue SET status = %s
                      WHERE potential_order_id = %s AND status = 'issued'""", (STATUS_CLOSED, pid))

    logger.info('Picking closed by IRN upload', extra={
        'invoice_number': inv_no, 'order_number': po['original_order_id'],
        'potential_order_id': pid, 'user_id': user_id})
    return {'status': 'closed', 'invoice': _invoice_out(inv_no, po)}


def _invoice_out(invoice_number, po):
    return {'invoice_number': invoice_number, 'order_number': po['original_order_id'],
            'dealer_name': po.get('dealer_name') or po.get('purchaser_name') or ''}


def _dealer(row):
    """(dealer name, town) for a sheet's order: the dealer record, else the invoice's
    buyer. Town is the Outlet Master city by GSTIN only — the same lookup as the
    picklist's City, so the two always agree."""
    from api.modules.fulfillment.order import picklist
    po = mysql_manager.execute_query(
        """SELECT po.potential_order_id, po.company_id, po.purchaser_name, po.purchaser_sap_code,
                  po.order_type, d.name AS dealer_name
             FROM potential_order po LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
            WHERE po.potential_order_id = %s""", (row['potential_order_id'],)) or [{}]
    po = po[0]
    town = picklist._city_by_gstin([po]).get(po.get('potential_order_id'), '') if po else ''
    return (po.get('dealer_name') or po.get('purchaser_name') or ''), (town or ''), (po.get('order_type') or '')


def sheet_out(row):
    """A supply sheet row as the page shows it."""
    name, town, _ = _dealer(row)
    return {
        'supply_sheet_id': row['supply_sheet_id'],
        'sheet_number': row['sheet_number'],
        'invoice_number': row['invoice_number'],
        'order_number': row['original_order_id'],
        'dealer_name': name,
        'town': town,
        'invoice_value': float(row['invoice_value']) if row['invoice_value'] is not None else None,
        'invoice_date': row['invoice_date'].isoformat() if row['invoice_date'] else None,
        'irn': row['irn'],
        'ack_number': row['ack_number'],
        'cases': row['cases'],
        'created_at': row['created_at'].isoformat() + 'Z' if row['created_at'] else None,
    }


def list_sheets(company_ids, search='', limit=100):
    """The per-invoice supply sheets, newest first; `search` matches the invoice, order or
    sheet number."""
    sql = "SELECT * FROM supply_sheet_issue WHERE 1=1"
    params = []
    if company_ids is not None:
        if not company_ids:
            return []
        sql += f" AND company_id IN ({','.join(['%s'] * len(company_ids))})"
        params += list(company_ids)
    if search:
        sql += " AND (invoice_number LIKE %s OR original_order_id LIKE %s OR sheet_number LIKE %s)"
        params += [f'%{search}%'] * 3
    sql += " ORDER BY supply_sheet_id DESC LIMIT %s"
    params.append(max(1, min(int(limit or 100), 500)))
    return [sheet_out(r) for r in (mysql_manager.execute_query(sql, tuple(params)) or [])]


def sheet_pdf(supply_sheet_id, company_ids):
    """(filename, PDF bytes) of one supply sheet, or None when not found / not allowed."""
    from api.modules.logistics.supply_sheet.router import _build_pdf
    rows = mysql_manager.execute_query(
        "SELECT * FROM supply_sheet_issue WHERE supply_sheet_id = %s", (supply_sheet_id,)) or []
    if not rows or (company_ids is not None and rows[0]['company_id'] not in company_ids):
        return None
    r = rows[0]
    name, town, _ = _dealer(r)
    pdf = _build_pdf(r['sheet_number'], [{
        'invoice_number': r['invoice_number'],
        'original_order_id': r['original_order_id'] or '',
        'dealer_name': name,
        'town': town,
        'invoice_value': float(r['invoice_value'] or 0),
        'box_count': int(r['cases'] or 0),
        'invoice_date': r['invoice_date'],
        'oil_products': {},
    }], sheet_date=r['created_at'].date() if r['created_at'] else None, order_type=False)
    safe = ''.join(ch if ch.isalnum() or ch in '-_.' else '_' for ch in r['invoice_number'])
    return f"supply_sheet_{r['sheet_number']}_{safe}.pdf", pdf


def awaiting(company_ids, search=''):
    """The invoices waiting for their IRN'd copy: picklist downloaded (order in Picking, its
    picklist issued and not cancelled), oldest download first. One row per invoice. City is
    the Outlet Master city by GSTIN, as printed on the picklist. Route is the one its supply
    sheet will go on: the dealer's own route, else its city's (as on the Supply Sheet page)."""
    from api.modules.fulfillment.order import picklist
    from api.modules.logistics.supply_sheet import routes as R
    sql = """SELECT po.potential_order_id, po.vin_number, po.original_order_id, po.company_id,
                    po.purchaser_sap_code, po.dealer_id, d.gstin AS dealer_gstin, d.town AS dealer_town,
                    COALESCE(d.name, po.purchaser_name) AS dealer_name,
                    (SELECT COUNT(*) FROM potential_order_product p
                      WHERE p.potential_order_id = po.potential_order_id) AS n_lines,
                    pi.issued_at, u.name AS issued_by
               FROM potential_order po
               JOIN picklist_issue pi ON pi.potential_order_id = po.potential_order_id
                                     AND pi.status = 'issued'
               LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
               LEFT JOIN users  u ON u.id = pi.issued_by
              WHERE po.status = 'Picking'"""
    params = []
    if company_ids is not None:
        if not company_ids:
            return []
        sql += f" AND po.company_id IN ({','.join(['%s'] * len(company_ids))})"
        params += list(company_ids)
    if search:
        sql += " AND (po.vin_number LIKE %s OR po.original_order_id LIKE %s OR d.name LIKE %s OR po.purchaser_name LIKE %s)"
        params += [f'%{search}%'] * 4
    sql += " ORDER BY pi.issued_at ASC LIMIT 500"
    rows = mysql_manager.execute_query(sql, tuple(params)) or []
    cities = picklist._city_by_gstin(rows) if rows else {}
    of_dealer = R.dealer_cities([{'dealer_id': r['dealer_id'], 'name': r['dealer_name'] or '',
                                  'gstin': r['dealer_gstin'], 'town': r['dealer_town']}
                                 for r in rows if r['dealer_id'] and not cities.get(r['potential_order_id'])])
    overrides, city_routes = R.dealer_overrides(), R.city_routes()
    seen, out = set(), []
    for r in rows:
        if r['potential_order_id'] in seen:
            continue
        seen.add(r['potential_order_id'])
        city = cities.get(r['potential_order_id']) or of_dealer.get(r['dealer_id'], ('', ''))[0]
        route, _ = R.route_of(r['dealer_id'], city, overrides, city_routes)
        out.append({'potential_order_id': r['potential_order_id'],
                    'invoice_number': r['vin_number'] or '',
                    'order_number': r['original_order_id'],
                    'dealer_name': r['dealer_name'] or '',
                    'city': cities.get(r['potential_order_id'], '') or '',
                    'route': route['name'] if route and route['is_active'] else '',
                    'line_count': r['n_lines'],
                    'issued_at': r['issued_at'].isoformat() + 'Z' if r['issued_at'] else None,
                    'issued_by': r['issued_by'] or ''})
    return out

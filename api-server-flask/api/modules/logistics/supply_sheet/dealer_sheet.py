# -*- encoding: utf-8 -*-
"""The dealer supply sheet: one sheet for the invoices of one dealer, chosen by the user.

After an IRN'd invoice is uploaded its order is Dispatch Ready (irn_close.py). On the
Supply Sheet page the user picks a dealer (only dealers with such invoices not yet on a
sheet), then which of that dealer's invoices go on the sheet, previews it, and downloads
it. Downloading numbers the sheet (SS-nnn, the per-warehouse counter), records each
invoice on it (supply_sheet_issue, one row per invoice sharing the number) and marks
those orders dispatched (Completed, with the dispatch date) — all in one transaction.
A preview changes nothing.
"""

from datetime import datetime

from api.db_manager import mysql_manager
from api.core.logging import get_logger

logger = get_logger(__name__)


class DealerSheetError(Exception):
    """The sheet cannot be made. The message says why, for the user."""


def _in(ids):
    return ','.join(['%s'] * len(ids))


def _dealer_key(row):
    """Which dealer an order belongs to: its dealer record, else the buyer's name."""
    if row.get('dealer_id'):
        return f"d{row['dealer_id']}"
    return f"n{(row.get('purchaser_name') or '').strip().upper()}"


def _pending(company_ids, extra_sql='', extra_params=()):
    """Dispatch Ready orders with their invoice that are on no supply sheet yet."""
    sql = f"""SELECT po.potential_order_id, po.original_order_id, po.company_id, po.warehouse_id,
                     po.dealer_id, po.purchaser_name, po.purchaser_sap_code, po.order_type,
                     d.name AS dealer_name,
                     i.invoice_number, i.invoice_date, i.invoice_round_off_amount AS invoice_value,
                     i.irn_number, i.ack_number, i.ack_date
                FROM potential_order po
                JOIN invoice i ON i.potential_order_id = po.potential_order_id
                LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
               WHERE po.status = 'Dispatch Ready'
                 AND NOT EXISTS (SELECT 1 FROM supply_sheet_issue s
                                  WHERE s.potential_order_id = po.potential_order_id)
                 {extra_sql}"""
    params = list(extra_params)
    if company_ids is not None:
        if not company_ids:
            return []
        sql += f" AND po.company_id IN ({_in(company_ids)})"
        params += list(company_ids)
    rows = mysql_manager.execute_query(sql + " ORDER BY i.invoice_date, i.invoice_number",
                                       tuple(params)) or []
    # One row per order (an order re-invoiced keeps its latest invoice row).
    out = {}
    for r in rows:
        out[r['potential_order_id']] = r
    return list(out.values())


def _towns(rows):
    from api.modules.fulfillment.order import picklist
    return picklist._city_by_gstin(rows) if rows else {}


def _cases(potential_order_id):
    from api.modules.logistics.supply_sheet.irn_close import _cases as cases
    return cases(potential_order_id)


def pending_dealers(company_ids):
    """Dealers with invoices waiting for a supply sheet, by name."""
    rows = _pending(company_ids)
    towns = _towns(rows)
    dealers = {}
    for r in rows:
        k = _dealer_key(r)
        d = dealers.setdefault(k, {
            'dealer_key': k,
            'name': r['dealer_name'] or r['purchaser_name'] or '',
            'town': towns.get(r['potential_order_id'], '') or '',
            'invoice_count': 0,
            'total_value': 0.0,
        })
        d['invoice_count'] += 1
        d['total_value'] += float(r['invoice_value'] or 0)
        if not d['town']:
            d['town'] = towns.get(r['potential_order_id'], '') or ''
    return sorted(dealers.values(), key=lambda d: d['name'].upper())


def pending_invoices(company_ids, dealer_key):
    """That dealer's invoices waiting for a supply sheet, oldest first."""
    rows = [r for r in _pending(company_ids) if _dealer_key(r) == dealer_key]
    return [{
        'potential_order_id': r['potential_order_id'],
        'invoice_number': r['invoice_number'],
        'order_number': r['original_order_id'],
        'invoice_date': r['invoice_date'].isoformat() if r['invoice_date'] else None,
        'invoice_value': float(r['invoice_value']) if r['invoice_value'] is not None else None,
        'cases': _cases(r['potential_order_id']),
    } for r in rows]


def _selected(company_ids, potential_order_ids):
    """The chosen orders, checked: all still waiting for a sheet, all one dealer."""
    ids = sorted({int(x) for x in (potential_order_ids or [])})
    if not ids:
        raise DealerSheetError('Choose at least one invoice.')
    rows = _pending(company_ids, f"AND po.potential_order_id IN ({_in(ids)})", ids)
    missing = set(ids) - {r['potential_order_id'] for r in rows}
    if missing:
        raise DealerSheetError(f'{len(missing)} of the chosen invoices are already on a supply sheet '
                               f'or no longer Dispatch Ready — refresh and choose again.')
    if len({_dealer_key(r) for r in rows}) != 1:
        raise DealerSheetError('The chosen invoices are for more than one dealer — a supply sheet '
                               'is for one dealer.')
    if len({r['warehouse_id'] for r in rows}) != 1:
        raise DealerSheetError('The chosen invoices are from more than one warehouse.')
    return rows


def _pdf(number, rows, sheet_date=None):
    from api.modules.logistics.supply_sheet.router import _build_pdf
    towns = _towns(rows)
    sheet_rows = [{
        'invoice_number': r['invoice_number'],
        'original_order_id': r['original_order_id'] or '',
        'dealer_name': r['dealer_name'] or r['purchaser_name'] or '',
        'town': towns.get(r['potential_order_id'], '') or '',
        'invoice_value': float(r['invoice_value'] or 0),
        'box_count': int(_cases(r['potential_order_id']) or 0),
        'invoice_date': r['invoice_date'],
        'oil_products': {},
    } for r in rows]
    return _build_pdf(number, sheet_rows, sheet_date=sheet_date, order_type=False)


def _filename(number, rows):
    name = rows[0]['dealer_name'] or rows[0]['purchaser_name'] or 'dealer'
    safe = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in name).strip('_')[:40]
    return f"supply_sheet_{number}_{safe}.pdf"


def preview(company_ids, potential_order_ids):
    """(filename, PDF) of the sheet as it would be made. Changes nothing; the number shown
    is the next one, marked PREVIEW."""
    rows = _selected(company_ids, potential_order_ids)
    got = mysql_manager.execute_query(
        "SELECT counter FROM supply_sheet_counter WHERE warehouse_id = %s",
        (rows[0]['warehouse_id'],)) or []
    number = f"SS-{(got[0]['counter'] if got else 0) + 1:03d}"
    return _filename(number, rows), _pdf(f'{number} (PREVIEW)', rows)


def make(company_ids, potential_order_ids, user_id):
    """Number the sheet, record its invoices, mark their orders dispatched; return
    (filename, PDF, sheet_number). Nothing changes if any invoice was taken meanwhile."""
    from api.modules.fulfillment.order.models import OrderState

    rows = _selected(company_ids, potential_order_ids)
    ids = [r['potential_order_id'] for r in rows]
    cases = {pid: _cases(pid) for pid in ids}
    wh = rows[0]['warehouse_id']
    now = datetime.utcnow()

    st = OrderState.find_by_name('Completed')
    if not st:
        st = OrderState(state_name='Completed', description='Order completed and dispatched')
        st.save()

    with mysql_manager.get_cursor() as c:
        c.execute(f"""UPDATE potential_order SET status = 'Completed', updated_at = %s
                       WHERE potential_order_id IN ({_in(ids)}) AND status = 'Dispatch Ready'""",
                  (now, *ids))
        if c.rowcount != len(ids):
            raise DealerSheetError('Some of these invoices were dispatched by someone else just now '
                                   '— refresh and choose again.')
        c.execute(f"""UPDATE `order` SET status = 'Completed', dispatched_date = %s, updated_at = %s
                       WHERE potential_order_id IN ({_in(ids)})""", (now, now, *ids))
        c.executemany("""INSERT INTO order_state_history (potential_order_id, state_id, changed_by, changed_at)
                         VALUES (%s, %s, %s, %s)""", [(pid, st.state_id, user_id, now) for pid in ids])

        c.execute("""INSERT INTO supply_sheet_counter (warehouse_id, counter) VALUES (%s, 1)
                     ON DUPLICATE KEY UPDATE counter = counter + 1""", (wh,))
        c.execute("SELECT counter FROM supply_sheet_counter WHERE warehouse_id = %s", (wh,))
        number = f"SS-{(c.fetchone() or {}).get('counter', 1):03d}"

        c.executemany(
            """INSERT INTO supply_sheet_issue
                   (sheet_number, potential_order_id, invoice_number, original_order_id,
                    company_id, warehouse_id, invoice_value, invoice_date, irn, ack_number,
                    ack_date, cases, created_by, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(number, r['potential_order_id'], r['invoice_number'], r['original_order_id'],
              r['company_id'], wh, r['invoice_value'], r['invoice_date'], r['irn_number'],
              r['ack_number'] or '', r['ack_date'], cases[r['potential_order_id']], user_id, now)
             for r in rows])

    logger.info('Dealer supply sheet made; orders dispatched', extra={
        'supply_sheet': number, 'potential_order_ids': ids, 'user_id': user_id})
    return _filename(number, rows), _pdf(number, rows, sheet_date=now.date()), number

# -*- encoding: utf-8 -*-
"""Bizom's Cancelled Invoices report (reports.bizom.in/reports/view/1999), uploaded on the
Upload IRN Invoices page.

The report has one row per SKU of each invoice deleted in Bizom ("Bill No", "Deleted By",
"Deleted Date", "Reason", ...). An invoice cancelled in Bizom whose order is still in
Picking here is cancelled the same way Admin → Cancel Picklist does it: the picklist is
cancelled, the order goes to Cancelled, and its IRN'd invoice is refused from then on
(irn_close). The reason kept is Bizom's: who deleted it, when, and why.

An invoice already IRN'd here (Dispatch Ready, not on a supply sheet yet) is cancelled
the same way Manage Orders -> Set status -> Cancelled does it: the order goes to
Cancelled, so it leaves the Supply Sheet, its stored invoice gets a cancellation date and
its final order is Cancelled.

Only orders in Picking or Dispatch Ready change. Every other invoice in the report is
reported with what it is (already cancelled, not uploaded, Open, Completed, ...) and left
alone: a Completed invoice has gone out on a supply sheet.
"""

import io
from datetime import datetime

import pandas as pd

from api.db_manager import mysql_manager
from api.core.logging import get_logger

logger = get_logger(__name__)

BILL_COL = 'Bill No'
# The statuses this report cancels.
CANCELS = ('Picking', 'Dispatch Ready')
REQUIRED = (BILL_COL, 'Deleted Date')


class CancelledReportError(Exception):
    """The file is not a Cancelled Invoices report. The message says why, for the user."""


def _read(data, filename):
    name = (filename or '').lower()
    try:
        if name.endswith(('.xlsx', '.xls')):
            df = pd.read_excel(io.BytesIO(data), dtype=str)
        else:
            df = pd.read_csv(io.BytesIO(data), dtype=str, encoding='utf-8-sig')
    except Exception as e:  # noqa: BLE001 — any unreadable file gets the same answer
        raise CancelledReportError(f'{filename} could not be read as a CSV or Excel file ({e}).')
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise CancelledReportError(
            f'{filename} is not the Cancelled Invoices report from Bizom — it has no '
            f'{", ".join(missing)} column. Download it from reports.bizom.in (report 1999).')
    return df.fillna('')


def parse(data, filename):
    """One entry per cancelled invoice, in report order:
    [{invoice_number, deleted_by, deleted_at, reason, comments, outlet}]."""
    df = _read(data, filename)
    out, seen = [], set()
    for _, r in df.iterrows():
        inv = str(r.get(BILL_COL, '')).strip()
        if not inv or inv in seen:
            continue
        seen.add(inv)
        out.append({
            'invoice_number': inv,
            'deleted_by': str(r.get('Deleted By', '')).strip(),
            'deleted_at': str(r.get('Deleted Date', '')).strip(),
            'reason': str(r.get('Reason', '')).strip(),
            'comments': str(r.get('Comments', '')).strip(),
            'outlet': str(r.get('Outlets', '')).strip(),
        })
    if not out:
        raise CancelledReportError(f'{filename} has no cancelled invoices in it.')
    return out


def _cancel_reason(entry):
    who = entry['deleted_by'] or 'someone'
    why = entry['reason'] or 'no reason given'
    if entry['comments']:
        why += f' ({entry["comments"]})'
    when = f' on {entry["deleted_at"]}' if entry['deleted_at'] else ''
    return f'Cancelled in Bizom by {who}{when}: {why}'[:500]


def _cancelled_state_id():
    from api.modules.fulfillment.order.models import OrderState
    st = OrderState.find_by_name('Cancelled')
    if not st:
        st = OrderState(state_name='Cancelled', description='Invoice cancelled: its picklist was cancelled')
        st.save()
    return st.state_id


def apply(entries, company_ids, user_id):
    """Cancel the invoices of the report whose order is in Picking or Dispatch Ready. One
    result per invoice: {invoice_number, order_number, dealer, status, from_status, outcome,
    msg}, where outcome is cancelled | already | not_changed | not_found."""
    from api.modules.logistics.supply_sheet.irn_close import _order_for_invoice

    results, state_id = [], None
    for e in entries:
        inv = e['invoice_number']
        po = _order_for_invoice(inv, company_ids)
        base = {'invoice_number': inv, 'deleted_by': e['deleted_by'], 'deleted_at': e['deleted_at'],
                'reason': e['reason'], 'dealer': e['outlet']}
        if not po:
            results.append({**base, 'outcome': 'not_found', 'order_number': None, 'status': None,
                            'msg': 'not uploaded here — nothing to cancel.'})
            continue
        base.update(order_number=po['original_order_id'], status=po['status'],
                    dealer=po.get('dealer_name') or po.get('purchaser_name') or e['outlet'])
        if po['status'] == 'Cancelled':
            results.append({**base, 'outcome': 'already', 'msg': 'already cancelled.'})
            continue
        old = po['status']
        if old not in CANCELS:
            hint = (" Its picklist isn't printed yet — don't pick it." if old == 'Open'
                    else ' It has gone out on a supply sheet.' if old == 'Completed' else '')
            results.append({**base, 'outcome': 'not_changed',
                            'msg': f"is {old}, not Picking or Dispatch Ready — not changed.{hint}"})
            continue

        if state_id is None:
            state_id = _cancelled_state_id()
        now = datetime.utcnow()
        pid = po['potential_order_id']
        with mysql_manager.get_cursor() as cursor:
            # Guarded on the status read, so an order that moved on meanwhile (its IRN'd
            # invoice uploaded, or its supply sheet made, a moment ago) is left as it is.
            cursor.execute("""UPDATE potential_order SET status = 'Cancelled', updated_at = %s
                               WHERE potential_order_id = %s AND status = %s""", (now, pid, old))
            if cursor.rowcount != 1:
                results.append({**base, 'outcome': 'not_changed',
                                'msg': f'moved on from {old} just now — not changed.'})
                continue
            if old == 'Dispatch Ready':
                cursor.execute("""UPDATE invoice SET cancellation_date = %s, updated_at = %s
                                   WHERE potential_order_id = %s AND cancellation_date IS NULL""",
                               (now, now, pid))
                cursor.execute("""UPDATE `order` SET status = 'Cancelled', updated_at = %s
                                   WHERE potential_order_id = %s""", (now, pid))
            cursor.execute("""UPDATE picklist_issue
                                 SET status = 'cancelled', cancelled_by = %s, cancelled_at = %s,
                                     cancel_reason = %s
                               WHERE potential_order_id = %s AND status = 'issued'""",
                           (user_id, now, _cancel_reason(e), pid))
            cursor.execute("""INSERT INTO order_state_history
                                  (potential_order_id, state_id, changed_by, changed_at)
                              VALUES (%s, %s, %s, %s)""", (pid, state_id, user_id, now))
        logger.warning('invoice cancelled from the Bizom Cancelled Invoices report', extra={
            'invoice_number': inv, 'order_number': po['original_order_id'],
            'potential_order_id': pid, 'from': old, 'user_id': user_id})
        results.append({**base, 'status': 'Cancelled', 'from_status': old, 'outcome': 'cancelled',
                        'msg': ("cancelled — its picklist is cancelled and its IRN'd invoice "
                                "will be refused." if old == 'Picking' else
                                "cancelled — it is off the Supply Sheet and its invoice is "
                                "marked cancelled.")})
    return results

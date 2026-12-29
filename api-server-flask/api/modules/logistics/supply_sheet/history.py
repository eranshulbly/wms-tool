# -*- encoding: utf-8 -*-
"""Supply Sheet → Supply Sheet History: which invoice of which party went on which supply sheet,
on which day. Read only.

One row per invoice on a sheet (supply_sheet_issue). An invoice that came back (Supply
Sheet Return) and went out again shows on both sheets, the first marked returned. Sheet
times are stored in UTC; the day and time shown are IST.
"""

from datetime import date, datetime, timedelta

from api.db_manager import mysql_manager

IST = timedelta(hours=5, minutes=30)
MAX_DAYS = 366
LIMIT = 5000


class HistoryError(ValueError):
    pass


def _day(text, name):
    try:
        return datetime.strptime((text or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        raise HistoryError(f'{name} must be a date (YYYY-MM-DD).')


def ist_today():
    return (datetime.utcnow() + IST).date()


def history(company_ids, start=None, end=None, search=''):
    """{'rows': [...], 'from', 'to', 'truncated'} for sheets made on IST days start..end
    (default: the last 7 days). `search` matches party, invoice, order, sheet no. or route."""
    end = _day(end, 'To') if end else ist_today()
    start = _day(start, 'From') if start else end - timedelta(days=6)
    if start > end:
        raise HistoryError('From is after To.')
    if (end - start).days >= MAX_DAYS:
        raise HistoryError(f'Pick at most {MAX_DAYS} days.')
    if company_ids is not None and not company_ids:
        return {'rows': [], 'from': start.isoformat(), 'to': end.isoformat(), 'truncated': False}
    lo = datetime.combine(start, datetime.min.time()) - IST
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time()) - IST
    sql = """SELECT s.supply_sheet_id, s.sheet_number, s.route_name, s.invoice_number,
                    s.original_order_id, s.invoice_value, s.invoice_date, s.cases, s.created_at,
                    s.potential_order_id, s.company_id,
                    po.purchaser_name, po.purchaser_sap_code, d.name AS dealer_name,
                    u.name AS made_by, r.returned_at, r.returned_by_name
               FROM supply_sheet_issue s
               LEFT JOIN potential_order po ON po.potential_order_id = s.potential_order_id
               LEFT JOIN dealer d ON d.dealer_id = po.dealer_id
               LEFT JOIN users u ON u.id = s.created_by
               LEFT JOIN supply_sheet_return r ON r.supply_sheet_id = s.supply_sheet_id
              WHERE s.created_at >= %s AND s.created_at < %s"""
    params = [lo, hi]
    if company_ids is not None:
        sql += f" AND s.company_id IN ({','.join(['%s'] * len(company_ids))})"
        params += list(company_ids)
    term = ' '.join((search or '').split())
    if term:
        sql += """ AND (COALESCE(d.name, po.purchaser_name, '') LIKE %s OR s.invoice_number LIKE %s
                        OR s.original_order_id LIKE %s OR s.sheet_number LIKE %s OR s.route_name LIKE %s)"""
        params += [f'%{term}%'] * 5
    sql += " ORDER BY s.created_at DESC, s.sheet_number DESC, s.supply_sheet_id LIMIT %s"
    params.append(LIMIT + 1)
    rows = mysql_manager.execute_query(sql, tuple(params)) or []
    truncated = len(rows) > LIMIT
    rows = rows[:LIMIT]
    from api.modules.fulfillment.order import picklist
    towns = picklist._city_by_gstin(rows) if rows else {}
    return {'rows': [_out(r, towns) for r in rows], 'from': start.isoformat(), 'to': end.isoformat(),
            'truncated': truncated}


def _out(r, towns):
    at = r['created_at'] + IST if r['created_at'] else None
    back = r['returned_at'] + IST if r['returned_at'] else None
    return {
        'supply_sheet_id': r['supply_sheet_id'],
        'day': at.date().isoformat() if at else None,
        'time': at.strftime('%H:%M') if at else '',
        'sheet_number': r['sheet_number'],
        'route': r['route_name'] or '',
        'party': r['dealer_name'] or r['purchaser_name'] or '',
        'town': towns.get(r['potential_order_id'], '') or '',
        'invoice_number': r['invoice_number'],
        'order_number': r['original_order_id'] or '',
        'invoice_date': r['invoice_date'].isoformat() if isinstance(r['invoice_date'], date) else None,
        'invoice_value': float(r['invoice_value']) if r['invoice_value'] is not None else None,
        'cases': r['cases'],
        'made_by': r['made_by'] or '',
        'returned_on': back.date().isoformat() if back else None,
        'returned_by': r['returned_by_name'] or '',
    }

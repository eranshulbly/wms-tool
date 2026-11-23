# -*- encoding: utf-8 -*-
"""sales.dealer_sales service — Analytics → Dealer Monthly Sales (Ebco): each dealer's
orders by month and order state, from the DMS Order vs Fulfilment report.

Uploads are incremental (the last 30 days' report, uploaded regularly): each order in the
file replaces that order's stored lines — so a later report brings it up to its latest
state — and every other stored order is kept, in one transaction. Nothing is deleted
because it is missing from a file. A month is the order's month (Order_Date), whatever
its state or when it was fulfilled."""

from datetime import date, datetime

from api.shared.db_manager import mysql_manager
from api.modules.sales.dealer_sales import parser as P
from api.modules.sales.dealer_sales.schema import ensure_tables

FEED = 'order_fulfilment'

_COLS = ['order_id', 'sku_id', 'order_date', 'order_state', 'outlet_id', 'outlet_name', 'district',
         'beat', 'employee', 'sku_code', 'category', 'sku_name', 'order_qty', 'fulfilled_qty', 'order_amount', 'fulfilled_amount',
         'fulfilled_ex_gst', 'gst_pct', 'fulfilled_date', 'bill_no']


class DealerSalesError(Exception):
    pass


def ebco_company_id():
    """Ebco only — the same company lookup PO Builder, TAT Check and Beat Outstanding use."""
    from api.modules.procurement.po_builder import service as pob
    try:
        return pob.ebco_company_id()
    except pob.PoBuilderError as e:
        raise DealerSalesError(str(e))


def ingest(stream, filename, company_id, user):
    lines, warnings, (first, last) = P.parse(stream.read(), filename)
    ensure_tables()
    with mysql_manager.get_cursor() as cur:
        cur.execute(
            """INSERT INTO ds_upload_log (company_id, filename, row_count, date_from, date_to, uploaded_by)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (company_id, (filename or '')[:255], len(lines), first, last, (user or 'system')[:100]))
        upload_id = cur.lastrowid
        # Each order in the file replaces its stored lines (a SKU dropped from an order goes
        # too); orders not in the file are kept.
        order_ids = {l['order_id'] for l in lines}
        cur.execute('SELECT COUNT(DISTINCT order_id) AS n FROM ds_order_line WHERE company_id = %s '
                    f'AND order_id IN ({", ".join(["%s"] * len(order_ids))})', (company_id, *order_ids))
        updated = (cur.fetchone() or {}).get('n', 0)
        cur.executemany('DELETE FROM ds_order_line WHERE company_id = %s AND order_id = %s',
                        [(company_id, o) for o in order_ids])
        all_cols = ['company_id', 'upload_id'] + _COLS
        cur.executemany(
            f'INSERT INTO ds_order_line ({", ".join(all_cols)}) VALUES ({", ".join(["%s"] * len(all_cols))})',
            [(company_id, upload_id, *[l[c] for c in _COLS]) for l in lines])
    return {'feed': FEED, 'filename': filename, 'counts': {'order line': len(lines)},
            'orders': len(order_ids), 'orders_new': len(order_ids) - updated, 'orders_updated': updated,
            'date_from': first.isoformat(), 'date_to': last.isoformat(),
            'warnings': warnings[:50], 'warning_count': len(warnings)}


def _fmt(d):
    return d.strftime('%d-%b-%y') if d else ''


def feed_status(company_id):
    """The last upload, in the shape the shared upload row reads (DmsFeedUpload.UploadRow)."""
    ensure_tables()
    last = mysql_manager.execute_query(
        """SELECT filename, row_count, date_from, date_to, uploaded_by, uploaded_on FROM ds_upload_log
           WHERE company_id = %s ORDER BY id DESC LIMIT 1""", (company_id,))
    if not last:
        return [{'feed': FEED, 'last_upload': None}]
    r = last[0]
    return [{'feed': FEED,
             'distributor': f"orders {_fmt(r['date_from'])} to {_fmt(r['date_to'])}",
             'last_upload': {'filename': r['filename'], 'row_count': r['row_count'],
                             'uploaded_by': r['uploaded_by'],
                             # MySQL CURRENT_TIMESTAMP is UTC: sent marked as UTC
                             'uploaded_on': r['uploaded_on'].isoformat() + 'Z'
                             if isinstance(r['uploaded_on'], datetime) else r['uploaded_on']}}]


def report(company_id):
    """Every dealer (DMS outlet) with, for each month and order state, the Order amount,
    the Fulfilled amount and how many orders; the months and states there are."""
    ensure_tables()
    rows = mysql_manager.execute_query(
        """SELECT outlet_id, DATE_FORMAT(order_date, '%%Y-%%m') AS month, order_state,
                  SUM(order_amount) AS ordered, SUM(fulfilled_amount) AS fulfilled,
                  COUNT(DISTINCT order_id) AS orders
           FROM ds_order_line WHERE company_id = %s
           GROUP BY outlet_id, month, order_state""", (company_id,)) or []
    # The outlet's name and district as on its latest order.
    names = mysql_manager.execute_query(
        """SELECT l.outlet_id, l.outlet_name, l.district FROM ds_order_line l
           JOIN (SELECT outlet_id, MAX(order_date) AS d FROM ds_order_line WHERE company_id = %s
                 GROUP BY outlet_id) x ON x.outlet_id = l.outlet_id AND x.d = l.order_date
           WHERE l.company_id = %s""", (company_id, company_id)) or []
    span = mysql_manager.execute_query(
        'SELECT MIN(order_date) AS a, MAX(order_date) AS b FROM ds_order_line WHERE company_id = %s',
        (company_id,))
    return build(rows, names, span[0] if span else {})


def build(rows, names, span):
    """The report from the grouped rows (kept apart from the queries, so it is testable)."""
    who = {}
    for n in names:
        who.setdefault(n['outlet_id'], n)
    dealers = {}
    for r in rows:
        d = dealers.setdefault(r['outlet_id'], {
            'outlet_id': r['outlet_id'],
            'outlet_name': (who.get(r['outlet_id']) or {}).get('outlet_name') or r['outlet_id'],
            'district': (who.get(r['outlet_id']) or {}).get('district') or '',
            'cells': []})
        d['cells'].append({'month': r['month'], 'state': r['order_state'],
                           'ordered': round(float(r['ordered'] or 0), 2),
                           'fulfilled': round(float(r['fulfilled'] or 0), 2),
                           'orders': int(r['orders'] or 0)})
    seen = {r['order_state'] for r in rows}
    states = [s for s in P.STATES if s in seen] + sorted(seen - set(P.STATES))
    return {
        'months': sorted({r['month'] for r in rows}),
        'states': [{'key': s, 'label': P.STATES.get(s, s)} for s in states],
        'dealers': sorted(dealers.values(), key=lambda d: d['outlet_name'].lower()),
        'date_from': span.get('a').isoformat() if isinstance(span.get('a'), date) else None,
        'date_to': span.get('b').isoformat() if isinstance(span.get('b'), date) else None,
    }


def products(company_id):
    """Every product (DMS SKU) with, for each month, order state and dealer, the Order and
    Fulfilled amounts and quantities and how many orders — so the page can show products
    by month, one dealer's products, or the dealers that ordered one product."""
    ensure_tables()
    rows = mysql_manager.execute_query(
        """SELECT sku_id, MAX(sku_code) AS sku_code, MAX(sku_name) AS sku_name, MAX(category) AS category,
                  outlet_id, DATE_FORMAT(order_date, '%%Y-%%m') AS month, order_state,
                  SUM(order_amount) AS ordered, SUM(fulfilled_amount) AS fulfilled,
                  SUM(order_qty) AS ordered_qty, SUM(fulfilled_qty) AS fulfilled_qty,
                  COUNT(DISTINCT order_id) AS orders
           FROM ds_order_line WHERE company_id = %s
           GROUP BY sku_id, outlet_id, month, order_state""", (company_id,)) or []
    span = mysql_manager.execute_query(
        'SELECT MIN(order_date) AS a, MAX(order_date) AS b FROM ds_order_line WHERE company_id = %s',
        (company_id,))
    return build_products(rows, _names(company_id), span[0] if span else {})


def build_products(rows, names, span):
    """The product report from the grouped rows (kept apart from the query)."""
    out = {}
    for r in rows:
        p = out.setdefault(r['sku_id'], {
            'sku_id': r['sku_id'], 'sku_code': r['sku_code'] or r['sku_id'],
            'sku_name': r['sku_name'] or '', 'category': r['category'] or '', 'cells': []})
        p['cells'].append({'month': r['month'], 'state': r['order_state'], 'outlet_id': r['outlet_id'],
                           'ordered': round(float(r['ordered'] or 0), 2),
                           'fulfilled': round(float(r['fulfilled'] or 0), 2),
                           'ordered_qty': round(float(r['ordered_qty'] or 0), 2),
                           'fulfilled_qty': round(float(r['fulfilled_qty'] or 0), 2),
                           'orders': int(r['orders'] or 0)})
    seen = {r['order_state'] for r in rows}
    states = [s for s in P.STATES if s in seen] + sorted(seen - set(P.STATES))
    iso = lambda v: v.isoformat() if isinstance(v, date) else None  # noqa: E731
    return {
        'months': sorted({r['month'] for r in rows}),
        'states': [{'key': s, 'label': P.STATES.get(s, s)} for s in states],
        'products': sorted(out.values(), key=lambda p: p['sku_code'].lower()),
        'dealers': {oid: {'outlet_name': (names.get(oid) or {}).get('outlet_name') or oid,
                          'district': (names.get(oid) or {}).get('district') or ''}
                    for oid in sorted({r['outlet_id'] for r in rows})},
        'date_from': iso(span.get('a')), 'date_to': iso(span.get('b')),
    }


# ── Scheme Tracker ───────────────────────────────────────────────────────────

def today_ist():
    """Today in India — the server clock is UTC."""
    from datetime import timedelta
    return (datetime.utcnow() + timedelta(hours=5, minutes=30)).date()


def _names(company_id):
    """{outlet_id: {outlet_name, district}} as on each outlet's latest order."""
    rows = mysql_manager.execute_query(
        """SELECT l.outlet_id, l.outlet_name, l.district FROM ds_order_line l
           JOIN (SELECT outlet_id, MAX(order_date) AS d FROM ds_order_line WHERE company_id = %s
                 GROUP BY outlet_id) x ON x.outlet_id = l.outlet_id AND x.d = l.order_date
           WHERE l.company_id = %s""", (company_id, company_id)) or []
    out = {}
    for r in rows:
        out.setdefault(r['outlet_id'], r)
    return out


def scheme_report(company_id, key=None, today=None):
    """Every dealer against one scheme (scheme.progress): billed before GST in each scheme
    month, the slab it is on track for, the next slab and what it still needs this month;
    and its open orders (accepted, not yet billed — before GST at the line's GST rate,
    18% where DMS gives none), which would count once billed."""
    from api.modules.sales.dealer_sales import scheme as SC
    ensure_tables()
    sch = SC.scheme_by_key(key) if key else SC.SCHEMES[0]
    if not sch:
        raise DealerSalesError('No such scheme.')
    today = today or today_ist()
    billed = mysql_manager.execute_query(
        """SELECT outlet_id, DATE_FORMAT(fulfilled_date, '%%Y-%%m') AS month, SUM(fulfilled_ex_gst) AS amt
           FROM ds_order_line WHERE company_id = %s AND fulfilled_date BETWEEN %s AND %s
           GROUP BY outlet_id, month""", (company_id, sch.start, sch.end)) or []
    open_rows = mysql_manager.execute_query(
        """SELECT outlet_id,
                  SUM((order_amount - fulfilled_amount) / (1 + IF(gst_pct > 0, gst_pct, 18) / 100)) AS amt
           FROM ds_order_line WHERE company_id = %s AND order_date <= %s
             AND order_state IN ('placed', 'accepted', 'partialfulfilled') AND order_amount > fulfilled_amount
           GROUP BY outlet_id""", (company_id, sch.end)) or []
    span = mysql_manager.execute_query(
        'SELECT MAX(order_date) AS o, MAX(fulfilled_date) AS f FROM ds_order_line WHERE company_id = %s',
        (company_id,))
    return build_scheme(sch, billed, open_rows, _names(company_id), today, span[0] if span else {})


def build_scheme(sch, billed, open_rows, names, today, span):
    """The Scheme Tracker report from the grouped rows (kept apart from the queries)."""
    from api.modules.sales.dealer_sales import scheme as SC
    by = {}
    for r in billed:
        by.setdefault(r['outlet_id'], {})[r['month']] = float(r['amt'] or 0)
    opens = {r['outlet_id']: round(float(r['amt'] or 0), 2) for r in open_rows}
    dealers = []
    for oid in set(names) | set(by):
        n = names.get(oid) or {}
        dealers.append({'outlet_id': oid, 'outlet_name': n.get('outlet_name') or oid,
                        'district': n.get('district') or '', 'open_orders': opens.get(oid, 0.0),
                        **SC.progress(sch, by.get(oid, {}), today)})
    order = {SC.ON_TRACK: 0, SC.ALMOST: 1, SC.PUSH: 2, SC.OUT: 3}
    dealers.sort(key=lambda d: (order[d['status']], -(d['slab'] or {}).get('amount', 0),
                                (d['next'] or {}).get('need', 0), -d['total'], d['outlet_name'].lower()))
    cur = SC.current_month(sch, today)
    iso = lambda v: v.isoformat() if isinstance(v, date) else None  # noqa: E731
    return {
        'scheme': {'key': sch.key, 'name': sch.name, 'start': sch.start.isoformat(), 'end': sch.end.isoformat(),
                   'months': [{'month': m, 'share': s} for m, s in sch.months],
                   'slabs': [{'amount': a, 'reward': r} for a, r in sch.slabs]},
        'schemes': [{'key': s.key, 'name': s.name} for s in SC.SCHEMES],
        'today': today.isoformat(),
        'current_month': sch.months[cur][0] if cur is not None and cur < len(sch.months) else None,
        'almost_share': SC.ALMOST_SHARE,
        'last_order_date': iso(span.get('o')), 'last_billed_date': iso(span.get('f')),
        'dealers': dealers,
    }

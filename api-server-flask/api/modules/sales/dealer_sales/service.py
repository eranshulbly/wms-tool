# -*- encoding: utf-8 -*-
"""sales.dealer_sales service (Ebco): the DMS Order vs Fulfilment, Secondary Sale Return and
GST Secondary Sales Tax report uploads, and the reports built on them (Sales Executive
Monthly, Dealer Slab Tracker).

Uploads are incremental (the last 30 days' report, uploaded regularly): each order in the
file replaces that order's stored lines — so a later report brings it up to its latest
state — and every other stored order is kept, in one transaction. Nothing is deleted
because it is missing from a file. A month is the order's month (Order_Date), whatever
its state or when it was fulfilled."""

import calendar
from datetime import datetime

from api.shared.db_manager import mysql_manager
from api.modules.sales.dealer_sales import parser as P
from api.modules.sales.dealer_sales.schema import ensure_tables

FEED = 'order_fulfilment'
FEED_RETURNS = 'sale_returns'
FEED_INVOICES = 'gst_invoices'
FEED_INVOICE_LINES = 'gst_invoice_lines'

_COLS = ['order_id', 'sku_id', 'order_date', 'order_state', 'outlet_id', 'outlet_name', 'district',
         'beat', 'employee', 'sku_code', 'category', 'sku_name', 'order_qty', 'fulfilled_qty', 'order_amount', 'fulfilled_amount',
         'fulfilled_ex_gst', 'gst_pct', 'fulfilled_date', 'bill_no']

_RETURN_COLS = ['return_no', 'line_id', 'return_date', 'return_state', 'return_type', 'reason', 'outlet_id',
                'outlet_name', 'outlet_city', 'sku_id', 'sku_code', 'sku_name', 'category', 'return_qty',
                'return_amount', 'taxable_value', 'tax_value', 'bill_no', 'sale_date', 'credit_note_no',
                'modified_on']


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


def ingest_returns(stream, filename, company_id, user):
    """The DMS Secondary Sale Return report, incremental like the orders: each return
    (Sale_Return_No) in the file replaces that return's stored lines, every other return
    is kept, in one transaction."""
    lines, warnings, (first, last) = P.parse_returns(stream.read(), filename)
    ensure_tables()
    with mysql_manager.get_cursor() as cur:
        cur.execute(
            """INSERT INTO ds_return_upload_log (company_id, filename, row_count, date_from, date_to, uploaded_by)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (company_id, (filename or '')[:255], len(lines), first, last, (user or 'system')[:100]))
        upload_id = cur.lastrowid
        return_nos = {l['return_no'] for l in lines}
        cur.execute('SELECT COUNT(DISTINCT return_no) AS n FROM ds_return_line WHERE company_id = %s '
                    f'AND return_no IN ({", ".join(["%s"] * len(return_nos))})', (company_id, *return_nos))
        updated = (cur.fetchone() or {}).get('n', 0)
        cur.executemany('DELETE FROM ds_return_line WHERE company_id = %s AND return_no = %s',
                        [(company_id, r) for r in return_nos])
        # a line DMS has since moved to another return goes from the old one too
        cur.executemany('DELETE FROM ds_return_line WHERE company_id = %s AND line_id = %s',
                        [(company_id, l['line_id']) for l in lines])
        all_cols = ['company_id', 'upload_id'] + _RETURN_COLS
        cur.executemany(
            f'INSERT INTO ds_return_line ({", ".join(all_cols)}) VALUES ({", ".join(["%s"] * len(all_cols))})',
            [(company_id, upload_id, *[l[c] for c in _RETURN_COLS]) for l in lines])
    return {'feed': FEED_RETURNS, 'filename': filename, 'counts': {'return line': len(lines)},
            'returns': len(return_nos), 'returns_new': len(return_nos) - updated, 'returns_updated': updated,
            'date_from': first.isoformat(), 'date_to': last.isoformat(),
            'warnings': warnings[:50], 'warning_count': len(warnings)}


_INVOICE_COLS = ['bill_no', 'bill_date', 'outlet_id', 'outlet_name', 'gstin', 'status', 'reason',
                 'taxable_value', 'final_amount']


def ingest_invoices(stream, filename, company_id, user):
    """The DMS GST Secondary Sales Tax Report, incremental: each invoice (Bill_No) in the
    file replaces the stored one (so one cancelled since is marked so), every other is
    kept, in one transaction."""
    invoices, warnings, (first, last) = P.parse_invoices(stream.read(), filename)
    ensure_tables()
    with mysql_manager.get_cursor() as cur:
        cur.execute(
            """INSERT INTO ds_invoice_upload_log (company_id, filename, row_count, date_from, date_to, uploaded_by)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (company_id, (filename or '')[:255], len(invoices), first, last, (user or 'system')[:100]))
        upload_id = cur.lastrowid
        bills = [i['bill_no'] for i in invoices]
        cur.execute('SELECT COUNT(*) AS n FROM ds_invoice WHERE company_id = %s '
                    f'AND bill_no IN ({", ".join(["%s"] * len(bills))})', (company_id, *bills))
        updated = (cur.fetchone() or {}).get('n', 0)
        cur.executemany('DELETE FROM ds_invoice WHERE company_id = %s AND bill_no = %s',
                        [(company_id, b) for b in bills])
        all_cols = ['company_id', 'upload_id'] + _INVOICE_COLS
        cur.executemany(
            f'INSERT INTO ds_invoice ({", ".join(all_cols)}) VALUES ({", ".join(["%s"] * len(all_cols))})',
            [(company_id, upload_id, *[i[c] for c in _INVOICE_COLS]) for i in invoices])
    active = sum(1 for i in invoices if i['status'] == 'active')
    return {'feed': FEED_INVOICES, 'filename': filename,
            'counts': {'invoice': len(invoices)}, 'active': active, 'cancelled': len(invoices) - active,
            'invoices_new': len(invoices) - updated, 'invoices_updated': updated,
            'date_from': first.isoformat(), 'date_to': last.isoformat(),
            'warnings': warnings[:50], 'warning_count': len(warnings)}


_INVOICE_LINE_COLS = ['bill_no', 'bill_date', 'outlet_name', 'gstin', 'sku_code', 'sku_name', 'qty',
                      'taxable_value', 'net_amount']


def ingest_invoice_lines(stream, filename, company_id, user):
    """The DMS GST Report (each invoice's products), incremental: each bill in the file
    replaces that bill's stored lines, every other bill is kept, in one transaction. The
    upload's first..last bill date are recorded as the days it covers."""
    lines, warnings, (first, last) = P.parse_invoice_lines(stream.read(), filename)
    ensure_tables()
    bills = sorted({l['bill_no'] for l in lines})
    with mysql_manager.get_cursor() as cur:
        cur.execute(
            """INSERT INTO ds_invoice_line_upload_log (company_id, filename, row_count, date_from, date_to,
                                                     uploaded_by)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (company_id, (filename or '')[:255], len(lines), first, last, (user or 'system')[:100]))
        upload_id = cur.lastrowid
        cur.execute('SELECT COUNT(DISTINCT bill_no) AS n FROM ds_invoice_line WHERE company_id = %s '
                    f'AND bill_no IN ({", ".join(["%s"] * len(bills))})', (company_id, *bills))
        updated = (cur.fetchone() or {}).get('n', 0)
        cur.executemany('DELETE FROM ds_invoice_line WHERE company_id = %s AND bill_no = %s',
                        [(company_id, b) for b in bills])
        all_cols = ['company_id', 'upload_id'] + _INVOICE_LINE_COLS
        cur.executemany(
            f'INSERT INTO ds_invoice_line ({", ".join(all_cols)}) VALUES ({", ".join(["%s"] * len(all_cols))})',
            [(company_id, upload_id, *[l[c] for c in _INVOICE_LINE_COLS]) for l in lines])
    return {'feed': FEED_INVOICE_LINES, 'filename': filename,
            'counts': {'invoice line': len(lines)}, 'invoices': len(bills),
            'invoices_new': len(bills) - updated, 'invoices_updated': updated,
            'date_from': first.isoformat(), 'date_to': last.isoformat(),
            'warnings': warnings[:50], 'warning_count': len(warnings)}


def _fmt(d):
    return d.strftime('%d-%b-%y') if d else ''


def _last_upload(company_id, feed, table, what):
    last = mysql_manager.execute_query(
        f"""SELECT filename, row_count, date_from, date_to, uploaded_by, uploaded_on FROM {table}
            WHERE company_id = %s ORDER BY id DESC LIMIT 1""", (company_id,))
    if not last:
        return {'feed': feed, 'last_upload': None}
    r = last[0]
    return {'feed': feed,
            'last_upload': {'filename': r['filename'], 'row_count': r['row_count'],
                            'uploaded_by': r['uploaded_by'],
                            # MySQL CURRENT_TIMESTAMP is UTC: sent marked as UTC
                            'uploaded_on': r['uploaded_on'].isoformat() + 'Z'
                            if isinstance(r['uploaded_on'], datetime) else r['uploaded_on']}}


def feed_status(company_id):
    """The last upload of each feed, in the shape the shared upload row reads
    (DmsFeedUpload.UploadRow): the orders, then the sale returns."""
    ensure_tables()
    return [_last_upload(company_id, FEED, 'ds_upload_log', 'orders'),
            _last_upload(company_id, FEED_RETURNS, 'ds_return_upload_log', 'returns'),
            _last_upload(company_id, FEED_INVOICES, 'ds_invoice_upload_log', 'invoices'),
            _last_upload(company_id, FEED_INVOICE_LINES, 'ds_invoice_line_upload_log', 'invoice lines')]


def _utc_iso(v):
    """A stored UTC time for the browser, marked UTC ('Z'); strings pass as they are."""
    if isinstance(v, datetime):
        return v.isoformat() + 'Z'
    return v


def sources(company_id):
    """Every file the analytics reports read and its last upload — what Analytics → Upload
    Reports uploads and each report page lists: [{key, filename, uploaded_on (UTC, 'Z'),
    uploaded_by}] (no upload: filename and uploaded_on None). The three dealer-sales
    feeds, the Outlet Master (Beat Outstanding: beats, so executives), the GRN report (TAT
    Check: our cost, for Margin), the SKU master (GST rates and MRPs), and TAT Check's
    other files (DMS Inventory, DMS Primary Orders, Dispatch and Pending), uploaded there
    too."""
    from api.modules.sales.beat_outstanding import service as BO
    from api.modules.sales.tat_check import service as TC
    from api.modules.procurement.po_builder import service as pob

    def row(key, last):
        last = last or {}
        return {'key': key, 'filename': last.get('filename') or None,
                'uploaded_on': _utc_iso(last.get('uploaded_on')), 'uploaded_by': last.get('uploaded_by') or None}

    out = [row(f['feed'], f['last_upload']) for f in feed_status(company_id)]
    out += [row(f['feed'], f['last_upload']) for f in BO.feed_status(company_id) if f['feed'] == 'outlets']
    def tat_last(feed):
        rows = mysql_manager.execute_query(
            """SELECT filename, uploaded_by, uploaded_on FROM tat_upload_log
                WHERE company_id = %s AND feed = %s ORDER BY id DESC LIMIT 1""", (company_id, feed))
        return rows[0] if rows else None

    out.append(row('grn', tat_last(TC.P.FEED_GRN)))
    out.append(row('sku_master', pob.current_master(company_id)))
    for feed in (TC.P.FEED_INVENTORY, TC.P.FEED_PRIMARY_ORDERS, TC.P.FEED_DISPATCH_PENDING):
        out.append(row(feed, tat_last(feed)))
    return out


# ── Dealer Slab Tracker ──────────────────────────────────────────────────────

def slab_report(company_id, as_of=None):
    """Every dealer's Net Ordered in the scheme months — worked out as on DSR Sale Summary
    (sales/dealer_sales/executive_monthly.py), placed on the same executive — against the
    slabs, one sheet per salesperson and one for Unmapped — sales/dealer_sales/slab.py.
    `as_of` (a scheme month): only orders and returns up to its end count."""
    from api.modules.sales.dealer_sales import slab as SL, executive_monthly as EM
    from api.modules.sales.beat_outstanding import service as bo
    ensure_tables()
    q = mysql_manager.execute_query
    lines = q("""SELECT order_id, order_date, order_state, outlet_id, outlet_name, beat, district, employee,
                        sku_id, sku_code, sku_name, order_amount, order_qty, fulfilled_qty, fulfilled_amount,
                        fulfilled_ex_gst, fulfilled_date, bill_no
                   FROM ds_order_line WHERE company_id = %s""", (company_id,)) or []
    returns = q("""SELECT return_no, line_id, outlet_id, outlet_name, return_date, return_state, return_qty,
                          taxable_value, bill_no, sku_code
                     FROM ds_return_line WHERE company_id = %s""", (company_id,)) or []
    if as_of not in {m for m, _ in SL.MONTHS}:
        as_of = None
    upto_lines, upto_returns = lines, returns
    if as_of:
        end = SL.month_end(as_of)
        upto_lines = [l for l in lines if l['order_date'] <= end]
        upto_returns = [r for r in returns if r['return_date'] <= end]
    exec_beats, dealer_execs = bo.exec_beats(company_id), bo.dealer_exec_map(company_id)
    outlet_beats, rates = _outlet_beats(company_id), _gst_rates(_sku_master(company_id))
    net, placement = {}, {}
    for m, _share in SL.MONTHS:
        rep = EM.build(upto_lines, upto_returns, exec_beats, outlet_beats, rates, [m], dealer_execs=dealer_execs)
        for s in rep['sheets']:
            for d in s['dealers']:
                net.setdefault(d['dealer'], {})[m] = d['ordered']
                placement[d['dealer']] = (None if s['unassigned'] else s['name'], d['beat'])
    return SL.build(lines, exec_beats, as_of=as_of, net=net, placement=placement)


def _outlet_beats(company_id):
    """{outlet_id: beat} from the Outlet Master."""
    out = {}
    for r in mysql_manager.execute_query(
            "SELECT outlet_id, beat_name FROM bo_outlet WHERE company_id = %s AND outlet_id <> ''",
            (company_id,)) or []:
        if r['beat_name']:
            out.setdefault(str(r['outlet_id']), r['beat_name'])
    return out


def dealer_executives(company_id):
    """{cleaned dealer name: executive} as DSR Sale Summary places each dealer
    (executive_monthly.build): the executive it was given by hand (Dealer Moves, any of its
    outlet ids), else the owner (Executive Beats) of its beat — the beat on its latest order
    line, else its Outlet Master beat. A dealer with neither, or a cash sale, is left out."""
    from api.modules.sales.beat_outstanding import service as bo
    from api.modules.sales.dealer_sales import slab as SL
    owners, _ = SL.beat_owners(bo.exec_beats(company_id))
    moved_to, outlet_beats = bo.dealer_exec_map(company_id), _outlet_beats(company_id)
    beat, seen_at, ids = {}, {}, {}
    for l in mysql_manager.execute_query(
            """SELECT outlet_id, outlet_name, beat, order_date, order_id FROM ds_order_line
                WHERE company_id = %s""", (company_id,)) or []:
        name = SL.clean_name(l['outlet_name'])
        if not name:
            continue
        oid = str(l['outlet_id'] or '').strip()
        if oid:
            ids.setdefault(name, set()).add(oid)
        b = ' '.join(str(l['beat'] or '').split())
        at = (l['order_date'], SL._order_no(l['order_id']))
        if b and (name not in seen_at or at >= seen_at[name]):
            seen_at[name], beat[name] = at, SL.clean_beat(b)
    out = {}
    from api.modules.sales.beat_outstanding.parser import is_cash
    for name, oids in ids.items():
        if is_cash(name):
            continue
        moved = next((moved_to[i] for i in sorted(oids) if i in moved_to), None)
        b = beat.get(name) or next((SL.clean_beat(outlet_beats[i]) for i in sorted(oids) if outlet_beats.get(i)), '')
        se = moved or (owners.get(b.casefold()) if b else None)
        if se:
            out[name] = se
    return out


def _sku_master(company_id):
    return mysql_manager.execute_query(
        """SELECT sku_code, gst_pct, mrp FROM dms_sku_master_item
            WHERE master_id = (SELECT MAX(id) FROM dms_sku_master WHERE company_id = %s)""",
        (company_id,)) or []


def _gst_rates(master):
    """{SKU CODE: GST %} from the SKU master rows."""
    return {r['sku_code'].strip().upper(): float(r['gst_pct']) for r in master if r['gst_pct'] and r['gst_pct'] > 0}


def _em_inputs(company_id):
    """Everything executive_monthly.build reads, loaded once: (lines, returns, invoices, the
    other build() arguments as a dict)."""
    from api.modules.sales.beat_outstanding import service as bo
    ensure_tables()
    q = mysql_manager.execute_query
    lines = q("""SELECT order_id, order_date, order_state, outlet_id, outlet_name, beat, sku_id, sku_code,
                        sku_name, order_amount, order_qty, fulfilled_qty, fulfilled_amount, fulfilled_ex_gst,
                        fulfilled_date, bill_no
                   FROM ds_order_line WHERE company_id = %s""", (company_id,)) or []
    returns = q("""SELECT return_no, line_id, outlet_id, outlet_name, return_date, return_state, return_qty,
                          taxable_value, bill_no, sku_code
                     FROM ds_return_line WHERE company_id = %s""", (company_id,)) or []
    invoices = q("""SELECT bill_no, bill_date, outlet_id, outlet_name, status, taxable_value
                      FROM ds_invoice WHERE company_id = %s""", (company_id,)) or []
    if not (lines or returns or invoices):
        return lines, returns, invoices, None
    master = _sku_master(company_id)
    rates = _gst_rates(master)
    bill_lines, covered = _gst_report(company_id)
    costs, parts = _line_costs(company_id, lines, master, rates, invoices, returns, bill_lines, covered)
    rest = {'exec_beats': bo.exec_beats(company_id), 'outlet_beats': _outlet_beats(company_id),
            'rates': rates, 'costs': costs, 'dealer_execs': bo.dealer_exec_map(company_id),
            'gst': {'invoice_parts': parts, 'covered': covered}}
    return lines, returns, invoices, rest


def _gst_report(company_id):
    """(the GST Report's lines, covered): `covered(day)` is True on a day an uploaded GST
    Report covers (first..last bill date of an upload) — on those days Margin costs each
    bill from its GST Report lines only."""
    q = mysql_manager.execute_query
    rows = q("""SELECT bill_no, bill_date, sku_code, qty, taxable_value FROM ds_invoice_line
                WHERE company_id = %s""", (company_id,)) or []
    ranges = [(r['date_from'], r['date_to']) for r in q(
        """SELECT date_from, date_to FROM ds_invoice_line_upload_log
            WHERE company_id = %s AND date_from IS NOT NULL AND date_to IS NOT NULL""", (company_id,)) or []]

    def covered(day):
        return bool(day) and any(a <= day <= b for a, b in ranges)
    return rows, covered


def _day(v, what):
    try:
        return datetime.strptime(str(v).strip(), '%Y-%m-%d').date()
    except ValueError:
        raise DealerSalesError(f'{what} must be a date (YYYY-MM-DD).')


def _data_days(lines, returns, invoices):
    """(first, last) day with an order, invoice or return — the date boxes' bounds."""
    days = [l['order_date'] for l in lines] + [l['fulfilled_date'] for l in lines if l.get('fulfilled_date')] + \
           [r['return_date'] for r in returns] + [i['bill_date'] for i in invoices]
    return (min(days).isoformat(), max(days).isoformat()) if days else (None, None)


def _span(start, end):
    """(first, last) from the From / To boxes, or None when neither is given."""
    if not start and not end:
        return None
    s = _day(start, 'From') if start else None
    e = _day(end, 'To') if end else None
    s, e = s or e, e or s
    if s > e:
        raise DealerSalesError('From is after To.')
    return s, e


def executive_monthly(company_id, month=None, by_month=False, start=None, end=None):
    """Sales Executive Monthly: per executive, each dealer's Ordered and Net Fulfilled
    (Fulfilled − Returns) in `month` — '2026-12', several ('2026-11,2026-12'), 'all', or
    none for the latest with data — pre-GST, months added together —
    sales/dealer_sales/executive_monthly.py. Also the months there is data for."""
    from api.modules.sales.dealer_sales import executive_monthly as EM
    lines, returns, invoices, rest = _em_inputs(company_id)
    months = EM.months_with_data(lines, returns, invoices)
    if not months:
        return {'months': [], 'report': None}
    first, last = _data_days(lines, returns, invoices)
    span = _span(start, end)
    if span:
        # From / To: those days, added together; the download also has each month's part.
        report = EM.build(lines, returns, rest['exec_beats'], rest['outlet_beats'], rest['rates'], [],
                          rest['costs'], rest['dealer_execs'], invoices, **rest['gst'], span=span)
        if by_month and len(report['months']) > 1:
            report['by_month'], report['by_month_labels'] = {}, {}
            for m in report['months']:
                ms, me = EM.month_span(m)
                part = (max(ms, span[0]), min(me, span[1]))
                one = EM.build(lines, returns, rest['exec_beats'], rest['outlet_beats'], rest['rates'], [],
                               rest['costs'], rest['dealer_execs'], invoices, **rest['gst'], span=part)
                report['by_month'][m] = {d['dealer']: {'ordered': d['ordered'], 'net': d['net']}
                                         for sh in one['sheets'] for d in sh['dealers']}
                report['by_month_labels'][m] = (f"{calendar.month_abbr[ms.month]} {ms.year}" if part == (ms, me)
                                                else EM.span_label(*part))
        return {'months': [{'month': m, 'label': EM.month_label(m)} for m in months], 'report': report,
                'data_from': first, 'data_to': last}
    want = (month or '').strip()
    if want.lower() == 'all':
        chosen = list(months)
    elif want:
        chosen = [m.strip() for m in want.split(',') if m.strip()]
        missing = [m for m in chosen if m not in months]
        if missing:
            raise DealerSalesError(f"No orders, invoices or returns in {', '.join(missing)}.")
    else:
        chosen = [months[0]]
    report = EM.build(lines, returns, rest['exec_beats'], rest['outlet_beats'], rest['rates'], chosen,
                      rest['costs'], rest['dealer_execs'], invoices, **rest['gst'])
    if by_month and len(chosen) > 1:
        # For the download: each month on its own too — {month: {dealer: {ordered, net}}}, each
        # month built alone, so its numbers are exactly that month's DSR Sale Summary.
        report['by_month'] = {}
        for m in sorted(chosen):
            one = EM.build(lines, returns, rest['exec_beats'], rest['outlet_beats'], rest['rates'], [m],
                           rest['costs'], rest['dealer_execs'], invoices, **rest['gst'])
            report['by_month'][m] = {d['dealer']: {'ordered': d['ordered'], 'net': d['net']}
                                     for sh in one['sheets'] for d in sh['dealers']}
    return {'months': [{'month': m, 'label': EM.month_label(m)} for m in months], 'report': report,
            'data_from': first, 'data_to': last}


def master_dashboard(company_id, start=None, end=None):
    """Master Dashboard (admin): Ordered, Fulfilled, Returns, Net and Margin — the DSR Sale
    Summary's numbers, same rules — for each month from `start` to `end` ('2026-07'; default
    the last 12 months with data), in total, per executive and per dealer (with each dealer's
    month by month). Built one month at a time, so each month is exactly what DSR Sale
    Summary shows for it."""
    from api.modules.sales.dealer_sales import dashboard as D
    from api.modules.sales.dealer_sales import executive_monthly as EM
    lines, returns, invoices, rest = _em_inputs(company_id)
    months = sorted(EM.months_with_data(lines, returns, invoices))
    if not months:
        return {'months': [], 'dashboard': None}
    first, last = _data_days(lines, returns, invoices)
    start, end = (start or '').strip(), (end or '').strip()
    if len(start) == 10 or len(end) == 10:
        # From / To dates: each month's part of the days, so the trend stays month by month.
        span = _span(start, end)
        chosen, reports, labels = [], [], {}
        for m in EM.months_between(*span):
            ms, me = EM.month_span(m)
            part = (max(ms, span[0]), min(me, span[1]))
            chosen.append(m)
            reports.append(EM.build(lines, returns, rest['exec_beats'], rest['outlet_beats'], rest['rates'], [],
                                    rest['costs'], rest['dealer_execs'], invoices, **rest['gst'], span=part))
            labels[m] = EM.month_label(m) if part == (ms, me) else EM.span_label(*part)
        dash = D.combine(chosen, reports, labels)
        dash.update(period_label=EM.span_label(*span), **{'from': span[0].isoformat(), 'to': span[1].isoformat()})
        return {'months': [{'month': m, 'label': EM.month_label(m)} for m in reversed(months)],
                'dashboard': dash, 'data_from': first, 'data_to': last}
    end = end if end in months else months[-1]
    start = start if start in months and start <= end else None
    chosen = [m for m in months if (start or '') <= m <= end]
    if not start:
        chosen = chosen[-12:]
    reports = [EM.build(lines, returns, rest['exec_beats'], rest['outlet_beats'], rest['rates'], [m],
                        rest['costs'], rest['dealer_execs'], invoices, **rest['gst']) for m in chosen]
    dash = D.combine(chosen, reports)
    dash.update(**{'from': EM.month_span(chosen[0])[0].isoformat(), 'to': EM.month_span(chosen[-1])[1].isoformat()})
    return {'months': [{'month': m, 'label': EM.month_label(m)} for m in reversed(months)],
            'dashboard': dash, 'data_from': first, 'data_to': last}


def _line_costs(company_id, lines, master, rates, invoices, returns, bill_lines=(), covered=None):
    """(costs, invoice_parts): our cost of what was sold and of every approved return,
    oldest GRN stock first, else _unit_costs, with freight (fifo.FREIGHT_PCT) added —
    dealer_sales/fifo.py. What was sold is each bill's GST Report lines (`bill_lines`) on
    the days a GST Report covers, and the invoiced order lines on other days — never both
    for one bill. invoice_parts {BILL: [(taxable value, cost, {source: units})]}: the
    GST Report bills, costed, as executive_monthly.build reads them."""
    from api.modules.sales.dealer_sales import fifo
    from api.modules.sales.tat_check.schema import ensure_grn_value
    ensure_grn_value()
    grn = mysql_manager.execute_query(
        """SELECT bill_no, sku_code, qty_approved, stock_value, uploaded_date, approved_date
             FROM tat_grn WHERE company_id = %s""", (company_id,)) or []
    covered = covered or (lambda _d: False)
    gst = fifo.gst_report_lines(bill_lines)
    gst_bills = {str(l['bill_no']).strip().upper() for l in gst}
    sold = [l for l in lines
            if str(l.get('bill_no') or '').strip().upper() not in gst_bills and not covered(l.get('fulfilled_date'))]
    costs = fifo.cost_lines(sold + gst, grn, rates, _unit_costs(company_id, master), invoices, returns,
                            freight_pct=fifo.FREIGHT_PCT)
    parts = {}
    for l in gst:
        key = (str(l['order_id']), str(l['sku_id']))
        parts.setdefault(str(l['bill_no']).strip().upper(), []).append(
            (float(l['fulfilled_ex_gst']), *(costs.get(key) or (0.0, {'none': 1.0}))))
    return costs, parts


def _unit_costs(company_id, master):
    """{SKU CODE: (our cost per unit, source)} for a sale no GRN stock covers: the latest Ebco
    invoice uploaded in PO Check (Net Amount ÷ Qty, source 'invoice'), else MRP × (1 − DTR %)
    × (1 − standard %) from PO Builder's settings (source 'standard')."""
    q = mysql_manager.execute_query
    s = (q('SELECT dtr_discount_pct, std_discount_pct FROM pob_settings WHERE company_id = %s',
           (company_id,)) or [{}])[0]
    dtr, std = float(s.get('dtr_discount_pct') or 51.2), float(s.get('std_discount_pct') or 12.0)
    out = {}
    for r in master:
        mrp = float(r['mrp'] or 0)
        if mrp > 0:
            out[r['sku_code'].strip().upper()] = (mrp * (1 - dtr / 100) * (1 - std / 100), 'standard')
    from api.modules.procurement.po_check import service as po
    po.ensure_tables()
    for r in q("""SELECT l.sku_code, l.qty, l.net_amount
                    FROM po_check_line l JOIN po_check_invoice i ON i.id = l.invoice_id
                   WHERE i.company_id = %s AND l.qty > 0
                   ORDER BY i.invoice_date, i.id, l.line_no""", (company_id,)) or []:
        out[r['sku_code'].strip().upper()] = (float(r['net_amount']) / float(r['qty']), 'invoice')  # latest wins
    return out

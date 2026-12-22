# -*- encoding: utf-8 -*-
"""sales.dealer_sales service (Ebco): the DMS Order vs Fulfilment, Secondary Sale Return and
GST Secondary Sales Tax report uploads, and the reports built on them (Sales Executive
Monthly, Dealer Slab Tracker).

Uploads are incremental (the last 30 days' report, uploaded regularly): each order in the
file replaces that order's stored lines — so a later report brings it up to its latest
state — and every other stored order is kept, in one transaction. Nothing is deleted
because it is missing from a file. A month is the order's month (Order_Date), whatever
its state or when it was fulfilled."""

from datetime import datetime

from api.shared.db_manager import mysql_manager
from api.modules.sales.dealer_sales import parser as P
from api.modules.sales.dealer_sales.schema import ensure_tables

FEED = 'order_fulfilment'
FEED_RETURNS = 'sale_returns'
FEED_INVOICES = 'gst_invoices'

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
            _last_upload(company_id, FEED_INVOICES, 'ds_invoice_upload_log', 'invoices')]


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
    line, else its Outlet Master beat. A dealer with neither is left out."""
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
    for name, oids in ids.items():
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


def executive_monthly(company_id, month=None):
    """Sales Executive Monthly: per executive, each dealer's Ordered and Net Fulfilled
    (Fulfilled − Returns) in `month` — '2026-12', several ('2026-11,2026-12'), 'all', or
    none for the latest with data — pre-GST, months added together —
    sales/dealer_sales/executive_monthly.py. Also the months there is data for."""
    from api.modules.sales.dealer_sales import executive_monthly as EM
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
    months = EM.months_with_data(lines, returns, invoices)
    if not months:
        return {'months': [], 'report': None}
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
    outlet_beats = _outlet_beats(company_id)
    master = _sku_master(company_id)
    rates = _gst_rates(master)
    return {'months': [{'month': m, 'label': EM.month_label(m)} for m in months],
            'report': EM.build(lines, returns, bo.exec_beats(company_id), outlet_beats, rates, chosen,
                               _unit_costs(company_id, master), bo.dealer_exec_map(company_id), invoices)}


def _unit_costs(company_id, master):
    """{SKU CODE: (our cost per unit, source)}: the latest Ebco invoice uploaded in PO Check
    (Net Amount ÷ Qty, source 'invoice'), else MRP × (1 − DTR %) × (1 − standard %) from PO
    Builder's settings (source 'standard')."""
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

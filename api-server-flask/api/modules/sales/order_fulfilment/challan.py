# -*- encoding: utf-8 -*-
"""Fulfilment challan: one dealer's fulfillable lines, as the item table of the DMS Order
Challan, printed as Sr. No, Item No., Item Name and Quantity only (render_pdf). The rates,
discounts and amounts below are still worked out by build() but not printed.

Quantity is what the Order Fulfilment page gives the dealer now: `fill` from the same
allocation (rules.allocate, with holds and marks), summed over all of the dealer's open
orders. A held order gives nothing. Lines with nothing to fill are left out.

Rate is the MRP from the latest SKU master, as on the DMS challan. The discount is worked
out from the DMS order itself: the line's amount (with GST, from the Order vs Fulfilment
report) less GST, against quantity x MRP. So Amount = Quantity x Rate x (1 - Discount),
before GST, as the challan prints it. A SKU the master lacks prints its own net rate and no
discount. The same SKU at two different discounts (two orders) prints as two rows."""

import io
from collections import OrderedDict

from api.shared.db_manager import mysql_manager
from api.modules.sales.order_fulfilment import rules as R
from api.modules.sales.order_fulfilment import service as S


def _master(company_id, codes):
    """{SKU CODE: {mrp, gst_pct, uom}} from the latest SKU master (PO Builder's upload)."""
    if not codes:
        return {}
    codes = sorted(codes)
    out = {}
    for k in range(0, len(codes), 500):
        chunk = codes[k:k + 500]
        rows = mysql_manager.execute_query(
            f"""SELECT sku_code, mrp, gst_pct, uom FROM dms_sku_master_item
                WHERE master_id = (SELECT MAX(id) FROM dms_sku_master WHERE company_id = %s)
                  AND sku_code IN ({','.join(['%s'] * len(chunk))})""", (company_id, *chunk)) or []
        for r in rows:
            out[R._code(r['sku_code'])] = r
    return out


def build(company_id, outlet_id):
    """(dealer name, [row]) for one dealer. Raises OrderFulfilmentError when the dealer has
    nothing that can be fulfilled."""
    lines, stock = S._inputs(company_id)
    marked = S.marks(company_id)
    orders, _ = R.allocate(R.open_orders(lines), stock, S.holds(company_id),
                           [(m['order_id'], m['quantities']) for m in marked])
    mine = [o for o in orders if str(o['outlet_id']) == str(outlet_id)]
    if not mine:
        raise S.OrderFulfilmentError('That dealer has no open orders.')
    name = mine[0]['outlet_name']
    filled = [(o, l) for o in mine if o['status'] != R.HELD for l in o['lines'] if l['fill'] > 0]
    if not filled:
        raise S.OrderFulfilmentError(f'Nothing on {name}\'s orders can be fulfilled from the stock now.')

    total_stock = {}
    for c, q in stock.items():
        total_stock[R._code(c)] = total_stock.get(R._code(c), 0.0) + float(q or 0)
    master = _master(company_id, {R._code(l['sku_code']) for _, l in filled})

    rows = OrderedDict()
    for o, l in filled:
        code = R._code(l['sku_code'])
        m = master.get(code) or {}
        gst = float(m.get('gst_pct') or 0)
        # The line's value with GST for what is filled, then without GST.
        incl = l['value'] * l['fill'] / l['need'] if l['need'] else 0.0
        net = incl / (1 + gst / 100.0)
        mrp = float(m.get('mrp') or 0)
        if mrp > 0:
            disc = round(max(0.0, 1 - net / (l['fill'] * mrp)) * 100, 2)
            rate = mrp
        else:
            disc, rate = 0.0, (net / l['fill'] if l['fill'] else 0.0)
        key = (code, disc, rate)
        r = rows.get(key)
        if r is None:
            r = rows[key] = {'sku_code': l['sku_code'], 'sku_name': l['sku_name'], 'gst_pct': gst,
                             'stock': total_stock.get(code, 0.0), 'qty': 0.0, 'uom': m.get('uom') or '',
                             'rate': rate, 'discount': disc, 'amount': 0.0, 'gst_amount': 0.0,
                             'order_ids': []}
        if o['order_id'] not in r['order_ids']:
            r['order_ids'].append(o['order_id'])
        r['qty'] += l['fill']
        amount = l['fill'] * rate * (1 - disc / 100.0)
        r['amount'] += amount
        r['gst_amount'] += amount * gst / 100.0
    return name, list(rows.values())


def _n(v, dp=2):
    return f'{v:,.{dp}f}'


def _q(v):
    return f'{v:,.0f}' if float(v) == int(v) else f'{v:,.3f}'.rstrip('0').rstrip('.')


def render_pdf(rows, dealer=''):
    """On A4: the dealer's name and the order id(s) on top, then the item table — Sr. No,
    Item No., Item Name and Quantity — and the total quantity. A SKU on two rows of `rows`
    (two discounts) prints once, summed."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

    cell = ParagraphStyle('c', fontName='Helvetica', fontSize=9, leading=11)
    head = ParagraphStyle('h', fontName='Helvetica-Bold', fontSize=9, leading=11, alignment=1)
    esc = lambda s: (str(s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))  # noqa: E731

    items = OrderedDict()
    for r in rows:
        key = R._code(r['sku_code'])
        it = items.get(key)
        if it is None:
            it = items[key] = {'sku_code': r['sku_code'], 'sku_name': r['sku_name'], 'qty': 0.0}
        it['qty'] += r['qty']

    order_ids = []
    for r in rows:
        for oid in r.get('order_ids') or []:
            if oid not in order_ids:
                order_ids.append(oid)
    top = ParagraphStyle('t', fontName='Helvetica', fontSize=11, leading=15)
    heading = [Paragraph(f'<b>Dealer:</b> {esc(dealer)}', top),
               Paragraph(f'<b>Order ID{"s" if len(order_ids) > 1 else ""}:</b> '
                         + esc(', '.join(str(o) for o in order_ids)), top),
               Spacer(1, 4 * mm)]

    data = [[Paragraph(c, head) for c in ('Sr. No', 'Item No.', 'Item Name', 'Quantity')]]
    for i, r in enumerate(items.values(), 1):
        data.append([str(i), Paragraph(esc(r['sku_code']), cell), Paragraph(esc(r['sku_name']), cell),
                     _q(r['qty'])])
    data.append(['', '', Paragraph('<b>Total</b>', ParagraphStyle('r', parent=cell, alignment=2)),
                 _q(sum(r['qty'] for r in items.values()))])

    widths = [14, 50, 98, 28]                       # 190 mm: A4 less margins
    table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    last = len(data) - 1
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.black),
        ('BOX', (0, 0), (-1, -1), 0.6, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 1), (0, -1), 'CENTER'),
        ('ALIGN', (3, 1), (3, -1), 'CENTER'),
        ('FONTNAME', (0, last), (-1, last), 'Helvetica-Bold'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=10 * mm, rightMargin=10 * mm,
                      topMargin=10 * mm, bottomMargin=10 * mm, title='Order Challan').build(heading + [table])
    return buf.getvalue()


def filename(name):
    import re
    safe = re.sub(r'[^A-Za-z0-9]+', '_', name or 'dealer').strip('_')
    return f'challan_{safe}.pdf'

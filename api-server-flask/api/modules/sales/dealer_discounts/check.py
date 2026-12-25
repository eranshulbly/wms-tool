"""Upload Orders: is a Tax Invoice billed with the discounts set in Dealer Discounts?

Checked before anything is written (OrderUploadService.before_processing); a wrong
invoice is refused whole, so the operator fixes it in the DMS and uploads it again before
its picklist can be printed.

  Discount %       every line must be exactly the product's own Discount % where one is
                   set (Product Discount %, e.g. 50.2% for every dealer), else the
                   dealer's Discount % (set by hand, else its Outlet Category's). A
                   dealer with none set is refused when a line needs it: the admin has
                   to set it first.
  SD %             every line must be exactly the SD % set by hand for this dealer and
                   product, else its all-products SD %, else the product's SD % for
                   dealers on this dealer's Discount % (SD % by Discount %), else the
                   product's SD % (the scheme file); a product in none must have none (0).
  Cash Discount %  the invoice's Cash Discount, as a % of its Total, must be the dealer's
                   Cash Discount % — none set means none may be given.
  Quantity         a product with a Minimum Selling Qty (sold only in whole boxes, e.g.
                   600 screws) must be billed in multiples of it; the refusal says the
                   quantity to bill instead (the next multiple up). Checked for every
                   party, in the Outlet Master or not: it is the product's rule.

The dealer is found in the Outlet Master by the buyer's GSTIN, else by name; a party that
is not there (a new one) is not checked at all — its invoice uploads as it is. Ebco only:
Dealer Discounts is Ebco's, so other companies' uploads pass through unchecked.
"""
import logging
import math

from api.shared.db_manager import mysql_manager

logger = logging.getLogger(__name__)

_PCT_TOL = 0.005          # printed % are two decimals at most
_CD_AMOUNT_TOL = 1.0      # rupees: the Cash Discount amount is rounded on the invoice


def _f(v, default=0.0):
    try:
        if v is None or v == '':
            return default
        x = float(v)
        return default if x != x else x          # NaN from an empty DataFrame cell
    except (TypeError, ValueError):
        return default


def _s(v):
    if v is None:
        return ''
    s = str(v).strip()
    return '' if s.lower() == 'nan' else s


def _pct_txt(v):
    return f'{v:g}%' if v is not None else 'not set'


def _find_dealer(cid, gstin, name):
    from api.modules.sales.beat_outstanding import parser as P
    rows = mysql_manager.execute_query(
        """SELECT outlet_id, outlet_name, gstin, outlet_category FROM bo_outlet
            WHERE company_id = %s AND outlet_id <> ''""", (cid,)) or []
    g = gstin.upper()
    by_gstin = [r for r in rows if g and (r['gstin'] or '').strip().upper() == g]
    key = P.name_key(name)
    by_name = [r for r in rows if key and P.name_key(r['outlet_name']) == key]
    if len({r['outlet_id'] for r in by_gstin}) == 1:
        return by_gstin[0]
    if by_gstin:                                   # one GSTIN, several outlets: the name decides
        named = [r for r in by_gstin if r in by_name]
        return named[0] if named else by_gstin[0]
    return by_name[0] if by_name else None


def _sd_limits(cid, codes):
    if not codes:
        return {}
    marks = ', '.join(['%s'] * len(codes))
    rows = mysql_manager.execute_query(
        f"""SELECT product_code, sd_pct FROM product_scheme_discount
             WHERE company_id = %s AND product_code IN ({marks})""",
        (cid, *codes)) or []
    return {r['product_code'].strip().upper(): float(r['sd_pct']) for r in rows}


def _dealer_sd(cid, outlet_id, codes):
    """{CODE: SD %} set by hand for this dealer — used instead of the product's own.
    Key '*' (ALL_PRODUCTS) is its SD % on every product without a row of its own."""
    from api.modules.sales.dealer_discounts.service import ALL_PRODUCTS
    codes = [*codes, ALL_PRODUCTS]
    marks = ', '.join(['%s'] * len(codes))
    rows = mysql_manager.execute_query(
        f"""SELECT product_code, sd_pct FROM dealer_product_sd
             WHERE company_id = %s AND outlet_id = %s AND product_code IN ({marks})""",
        (cid, outlet_id, *codes)) or []
    return {r['product_code'].strip().upper(): float(r['sd_pct']) for r in rows}


def _qty_txt(v):
    return f'{v:,.3f}'.rstrip('0').rstrip('.')


def _qty_issues(cid, inv, codes):
    """The lines billed in a quantity that is not a multiple of their product's Minimum
    Selling Qty, each with the quantity to bill: the next multiple up."""
    from api.modules.sales.dealer_discounts import service as dd
    msq = dd.product_min_qty_map(cid, codes)
    if not msq:
        return []
    out = []
    for _, r in inv.iterrows():
        code = _s(r.get('Part #'))
        step = msq.get(code.upper())
        if not step:
            continue
        qty = _f(r.get('Reserved Qty'))
        boxes = qty / step
        if abs(boxes - round(boxes)) <= 1e-6 and round(boxes) >= 1:
            continue
        want = max(1, math.ceil(boxes - 1e-6)) * step
        out.append({'item_code': code, 'item_name': _s(r.get('Part Description')), 'check': 'Quantity',
                    'applied': _qty_txt(qty), 'unit': '',
                    'allowed': f'multiples of {_qty_txt(step)} only — bill {_qty_txt(want)}'})
    return out


def _refusal_msg(invoice_no, party, issues):
    qty = any(i['check'] == 'Quantity' for i in issues)
    disc = any(i['check'] != 'Quantity' for i in issues)
    what = ('Wrong discounts and quantities' if qty and disc
            else 'Wrong quantities' if qty else 'Wrong discounts applied')
    return (f'{what} on invoice {invoice_no} ({party}). Fix them in the DMS and upload the invoice '
            f'again, then print the picklist — nothing was uploaded.')


def _refuse(msg, issues=None):
    return ({'success': False, 'msg': msg, 'discount_issues': issues or [],
             'processed_count': 0, 'error_count': 0}, 400)


def check_invoice_discounts(df, company_id):
    """None when the file is fine (or not checked); else the refusal response."""
    if df is None or df.empty or 'Source Doc' not in df.columns:
        return None
    from api.modules.sales.dealer_discounts import service as dd
    try:
        cid = dd.company_id()
    except Exception:
        return None                                # no Ebco company here: nothing to check
    if company_id is None or int(company_id) != int(cid):
        return None
    inv = df[df['Source Doc'] == 'tax_invoice']
    if inv.empty:
        return None

    first = inv.iloc[0]
    invoice_no = _s(first.get('Invoice #'))
    party = _s(first.get('Account Name'))
    gstin = _s(first.get('Code'))

    codes = sorted({_s(c).upper() for c in inv['Part #'] if _s(c)})
    qty_issues = _qty_issues(cid, inv, codes)

    dealer = _find_dealer(cid, gstin, party)
    if not dealer:
        # A party not in the Outlet Master (a new one): discounts not checked — but a
        # product's Minimum Selling Qty is, as it is the product's rule, not the dealer's.
        logger.info('Invoice %s: %s (GSTIN %s) not in the Outlet Master; discounts not checked',
                    invoice_no, party, gstin)
        if qty_issues:
            return _refuse(_refusal_msg(invoice_no, party, qty_issues), qty_issues)
        return None
    product_disc = dd.product_discount_map(cid, codes)

    setting = dd._settings(cid).get(dealer['outlet_id']) or {}
    override = setting.get('discount_pct')
    expected_disc = (float(override) if override is not None
                     else dd.category_pct(dealer['outlet_category']))
    if expected_disc is None and any(c not in product_disc for c in codes):
        return _refuse(
            f'Invoice {invoice_no}: no Discount % is set for {dealer["outlet_name"]} in Dealer '
            f'Discounts, so the invoice cannot be checked. Ask the admin to set the correct '
            f'Discount % for this dealer, then upload again — nothing was uploaded.')
    expected_disc = float(expected_disc) if expected_disc is not None else None
    cd_set = setting.get('cash_discount_pct')
    expected_cd = float(cd_set) if cd_set is not None else 0.0

    sd_limits = _sd_limits(cid, codes)
    dealer_sd = _dealer_sd(cid, dealer['outlet_id'], codes)
    by_disc = dd.sd_by_discount(cid, codes)
    disc_key = round(expected_disc, 2) if expected_disc is not None else None

    issues = list(qty_issues)
    for _, r in inv.iterrows():
        code = _s(r.get('Part #'))
        desc = _s(r.get('Part Description'))
        disc = _f(r.get('Discount %'))
        sd = _f(r.get('SD %'))
        key = code.upper()
        if key in product_disc:
            want, why_disc = product_disc[key], f'must be {_pct_txt(product_disc[key])} (set for this product)'
        else:
            want, why_disc = expected_disc, f'must be {_pct_txt(expected_disc)}'
        if want is None or abs(disc - want) > _PCT_TOL:
            issues.append({'item_code': code, 'item_name': desc, 'check': 'Discount %',
                           'applied': round(disc, 2), 'allowed': why_disc})
        if key in dealer_sd:
            limit, why = dealer_sd[key], f'must be {_pct_txt(dealer_sd[key])} (set for this dealer)'
        elif '*' in dealer_sd:
            limit, why = dealer_sd['*'], f'must be {_pct_txt(dealer_sd["*"])} (set for this dealer, all products)'
        elif disc_key in by_disc.get(key, {}):
            v = by_disc[key][disc_key]
            limit, why = v, f'must be {_pct_txt(v)} (for {_pct_txt(expected_disc)} Discount dealers)'
        elif key in sd_limits:
            limit, why = sd_limits[key], f'must be {_pct_txt(sd_limits[key])}'
        else:
            limit, why = 0.0, 'must be 0% (product not in the SD % list)'
        if abs(sd - limit) > _PCT_TOL:
            issues.append({'item_code': code, 'item_name': desc, 'check': 'SD %',
                           'applied': round(sd, 2), 'allowed': why})

    total = sum(_f(a) for a in inv['Amount']) if 'Amount' in inv.columns else 0.0
    cd_amount = abs(_f(first.get('Cash Discount')))
    expected_cd_amount = total * expected_cd / 100.0
    if abs(cd_amount - expected_cd_amount) > _CD_AMOUNT_TOL:
        applied_pct = round(cd_amount / total * 100.0, 2) if total else 0.0
        issues.append({'item_code': '', 'item_name': 'Whole invoice', 'check': 'Cash Discount %',
                       'applied': applied_pct,
                       'allowed': (f'must be {_pct_txt(expected_cd)}' if cd_set is not None
                                   else 'none (no Cash Discount set for this dealer)')})

    if not issues:
        return None
    logger.info('Invoice refused: wrong discounts or quantities', extra={
        'invoice_number': invoice_no, 'outlet_id': dealer['outlet_id'], 'issues': len(issues)})
    return _refuse(_refusal_msg(invoice_no, dealer['outlet_name'], issues), issues)

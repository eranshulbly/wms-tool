# -*- encoding: utf-8 -*-
"""Dealer Discounts service. Ebco only (the same company Beat Outstanding acts on).

A dealer is an Active outlet of the Outlet Master (bo_outlet — Beat Outstanding's upload,
one copy shared by every page that reads it). Its discounts:

  Discount %       from its Outlet Category: Special Discount 44, General Discount 42,
                   any other category none. Every Outlet Master upload refreshes the
                   category, so the % follows it — unless a % has been set by hand for
                   that dealer, which then stays until it is cleared. A product with a
                   Discount % of its own (product_discount, e.g. 50.2%) is billed at that
                   for every dealer instead.
  Cash Discount %  set by hand per dealer; none until set.
  SD %             per product: the Scheme Discount to give on that product (the
                   scheme file, product_scheme_discount) — unless an SD % has been set
                   by hand for that dealer and product (dealer_product_sd), which is
                   used instead, higher or lower, on that dealer's invoices only. A row
                   for product ALL_PRODUCTS ('*') is the dealer's SD % on every product
                   it has no row of its own for, products added later included.
                   Products can be added a scheme group at a time (PO Builder's
                   SKU-to-scheme map, SG1, SG2, ...); each becomes a row of its own.
                   Per product, an SD % can also be set for every dealer on one Discount
                   % (product_sd_by_discount: e.g. 44% dealers 22%, 42% dealers 24%). It
                   follows the dealer's Discount % as that changes, and is used instead
                   of the scheme file's; a dealer's own SD % (above) still comes first.

Upload Orders checks every Tax Invoice against these (check.py), hand-set values first.
"""

import csv
import io
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from api.shared.db_manager import mysql_manager

# Outlet Category -> Discount %. A category not here gives no Discount %.
CATEGORY_PCT = {
    'special discount': Decimal('44'),
    'general discount': Decimal('42'),
}

MAX_UPLOAD_BYTES = 5 * 1024 * 1024

# dealer_product_sd.product_code of a dealer's SD % on all products.
ALL_PRODUCTS = '*'


class DealerDiscountError(Exception):
    """Refused, with the reason for the user. Nothing was changed."""


def company_id():
    from api.modules.sales.beat_outstanding import service as bo
    try:
        return bo.ebco_company_id()
    except bo.BeatOutstandingError as e:
        raise DealerDiscountError(str(e))


def category_pct(category):
    return CATEGORY_PCT.get((category or '').strip().lower())


def _num(v):
    return float(v) if v is not None else None


def _pct(value, label):
    """A % typed on the page: None/'' (not set) or 0–100, two decimals."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        d = Decimal(str(value).strip().rstrip('%').strip())
    except Exception:
        raise DealerDiscountError(f'{label} must be a number (e.g. 42 or 2.5).')
    if d.is_nan() or d < 0 or d > 100:
        raise DealerDiscountError(f'{label} must be between 0 and 100.')
    return d.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


# ── dealers ──────────────────────────────────────────────────────────────────

def _outlets(cid):
    from api.modules.sales.beat_outstanding.schema import ensure_outlet_gstin
    ensure_outlet_gstin()                      # makes sure outlet_category exists
    rows = mysql_manager.execute_query(
        """SELECT outlet_id, outlet_name, city, beat_name, outlet_category
             FROM bo_outlet WHERE company_id = %s AND outlet_id <> ''
            ORDER BY outlet_name""", (cid,)) or []
    seen, out = set(), []
    for r in rows:                              # one row per Outlet Id
        if r['outlet_id'] in seen:
            continue
        seen.add(r['outlet_id'])
        out.append(r)
    return out


def _settings(cid):
    rows = mysql_manager.execute_query(
        """SELECT outlet_id, discount_pct, cash_discount_pct, updated_by, updated_at
             FROM dealer_discount WHERE company_id = %s""", (cid,)) or []
    return {r['outlet_id']: r for r in rows}


def _executives(cid):
    """Beat → its sales executives, from the executive beats kept on the Outstanding page
    (bo_exec_beat), matched on beat name the way that page matches them."""
    from api.modules.sales.beat_outstanding import rules as R
    out = {}
    for r in mysql_manager.execute_query(
            'SELECT se_name, beat_name FROM bo_exec_beat WHERE company_id = %s ORDER BY se_name, id',
            (cid,)) or []:
        names = out.setdefault(R.name_match(r['beat_name']), [])
        if r['se_name'] and r['se_name'] not in names:
            names.append(r['se_name'])
    return out


def _executive_for(o, execs):
    from api.modules.sales.beat_outstanding import rules as R
    return ', '.join(execs.get(R.name_match(o['beat_name'] or ''), []))


def _dealer_out(o, s, execs):
    cat = category_pct(o['outlet_category'])
    override = s.get('discount_pct') if s else None
    return {
        'outlet_id': o['outlet_id'],
        'name': o['outlet_name'],
        'city': o['city'] or '',
        'beat_name': o['beat_name'] or '',
        'sales_executive': _executive_for(o, execs),
        'category': o['outlet_category'] or '',
        'category_pct': _num(cat),
        'discount_override': override is not None,
        'discount_pct': _num(override if override is not None else cat),
        'cash_discount_pct': _num(s.get('cash_discount_pct')) if s else None,
        'updated_by': (s or {}).get('updated_by') or '',
        'updated_at': s['updated_at'].isoformat() + 'Z' if s and s.get('updated_at') else None,
    }


def list_dealers(search=''):
    cid = company_id()
    settings = _settings(cid)
    execs = _executives(cid)
    t = (search or '').strip().lower()
    out = []
    for o in _outlets(cid):
        if t and t not in f"{o['outlet_name']} {o['city']} {o['beat_name']} {o['outlet_category']}".lower():
            continue
        out.append(_dealer_out(o, settings.get(o['outlet_id']), execs))
    return out


def set_dealer(outlet_id, payload, user):
    """payload: discount_pct (a %, or null to follow the outlet category) and/or
    cash_discount_pct (a %, or null for none). Only the keys sent are changed."""
    cid = company_id()
    outlet = _outlet(cid, outlet_id)
    if not any(k in payload for k in ('discount_pct', 'cash_discount_pct')):
        raise DealerDiscountError('Nothing to change.')
    current = _settings(cid).get(outlet['outlet_id']) or {}
    disc = _pct(payload['discount_pct'], 'Discount %') if 'discount_pct' in payload else current.get('discount_pct')
    cash = (_pct(payload['cash_discount_pct'], 'Cash Discount %') if 'cash_discount_pct' in payload
            else current.get('cash_discount_pct'))
    mysql_manager.execute_query(
        """INSERT INTO dealer_discount (company_id, outlet_id, outlet_name, discount_pct,
                                        cash_discount_pct, updated_by, updated_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE outlet_name = VALUES(outlet_name),
                                   discount_pct = VALUES(discount_pct),
                                   cash_discount_pct = VALUES(cash_discount_pct),
                                   updated_by = VALUES(updated_by),
                                   updated_at = VALUES(updated_at)""",
        (cid, outlet['outlet_id'], outlet['outlet_name'][:255], disc, cash,
         (user or '')[:100], datetime.utcnow()), fetch=False)
    return _dealer_out(outlet, _settings(cid).get(outlet['outlet_id']), _executives(cid))


def _outlet(cid, outlet_id):
    outlet = next((o for o in _outlets(cid) if o['outlet_id'] == str(outlet_id)), None)
    if not outlet:
        raise DealerDiscountError('That dealer is not in the Outlet Master (Active outlets).')
    return outlet


# ── SD % set by hand for one dealer and product ──────────────────────────────

def _master_items(cid, where, params, limit):
    """Rows of the latest SKU master (PO Builder's upload), with each product's SD %."""
    return mysql_manager.execute_query(
        f"""SELECT i.sku_code, i.description, p.sd_pct
              FROM dms_sku_master_item i
              LEFT JOIN product_scheme_discount p
                     ON p.company_id = %s AND p.product_code = i.sku_code
             WHERE i.master_id = (SELECT MAX(id) FROM dms_sku_master WHERE company_id = %s)
               AND {where}
             ORDER BY i.sku_code LIKE %s DESC, i.sku_code
             LIMIT {int(limit)}""", (cid, cid, *params)) or []


DISCONTINUED = 'Discontinued'  # the SKU master's Category for Ebco's retired codes


def search_products(q, limit=20, hide_discontinued=False):
    """SKU master products whose code or name contains `q`, codes starting with it first:
    code, name and the product's own SD % (None when the scheme file does not list it).
    hide_discontinued leaves out products whose master Category is Discontinued."""
    cid = company_id()
    t = (q or '').strip()
    if not t:
        return []
    where = '(i.sku_code LIKE %s OR i.description LIKE %s)'
    params = (f'%{t}%', f'%{t}%')
    if hide_discontinued:
        where += " AND COALESCE(i.category, '') <> %s"
        params += (DISCONTINUED,)
    rows = _master_items(cid, where, (*params, f'{t}%'), limit)
    return [{'product_code': r['sku_code'], 'description': r['description'] or '',
             'product_sd_pct': _num(r['sd_pct'])} for r in rows]


def _scheme_id(cid):
    """The latest SKU-to-scheme map (PO Builder's upload), or None."""
    rows = mysql_manager.execute_query(
        'SELECT MAX(id) AS id FROM dms_scheme WHERE company_id = %s', (cid,)) or []
    return rows[0]['id'] if rows else None


def scheme_groups():
    """The scheme groups of the latest SKU-to-scheme map: scheme_no (SG1, ...), name,
    category and how many products it has. In the map's order."""
    cid = company_id()
    sid = _scheme_id(cid)
    if not sid:
        return []
    rows = mysql_manager.execute_query(
        """SELECT g.scheme_no, g.name, g.category, COUNT(s.sku_code) AS n
             FROM dms_scheme_group g
             LEFT JOIN dms_scheme_sku s ON s.scheme_group_id = g.id AND s.scheme_id = g.scheme_id
            WHERE g.scheme_id = %s
            GROUP BY g.id, g.scheme_no, g.name, g.category
            ORDER BY g.id""", (sid,)) or []
    return [{'scheme_no': r['scheme_no'], 'name': ' '.join((r['name'] or '').split()),
             'category': r['category'] or '', 'products': int(r['n'] or 0)} for r in rows]


def scheme_group_products(scheme_no):
    """The products of one scheme group: code, name and own SD %. Codes order."""
    cid = company_id()
    sid = _scheme_id(cid)
    if not sid:
        raise DealerDiscountError('No SKU-to-scheme map has been uploaded (Primary Order).')
    rows = mysql_manager.execute_query(
        """SELECT s.sku_code, i.description, p.sd_pct
             FROM dms_scheme_group g
             JOIN dms_scheme_sku s ON s.scheme_group_id = g.id AND s.scheme_id = g.scheme_id
             LEFT JOIN dms_sku_master_item i
                    ON i.master_id = (SELECT MAX(id) FROM dms_sku_master WHERE company_id = %s)
                   AND i.sku_code = s.sku_code
             LEFT JOIN product_scheme_discount p
                    ON p.company_id = %s AND p.product_code = s.sku_code
            WHERE g.scheme_id = %s AND g.scheme_no = %s
            ORDER BY s.sku_code""", (cid, cid, sid, (scheme_no or '').strip())) or []
    return [{'product_code': r['sku_code'], 'description': r['description'] or '',
             'product_sd_pct': _num(r['sd_pct'])} for r in rows]


def all_dealer_sd():
    """Every SD % set by hand, for every dealer: dealer, product, the product's own SD %
    beside it, who set it and when. Ordered by dealer, then product."""
    cid = company_id()
    rows = mysql_manager.execute_query(
        """SELECT d.outlet_id, d.product_code, d.sd_pct, d.updated_by, d.updated_at,
                  p.sd_pct AS product_sd_pct, p.description AS scheme_description
             FROM dealer_product_sd d
             LEFT JOIN product_scheme_discount p
                    ON p.company_id = d.company_id AND p.product_code = d.product_code
            WHERE d.company_id = %s""", (cid,)) or []
    outlets = {o['outlet_id']: o for o in _outlets(cid)}
    names = {}
    codes = sorted({r['product_code'] for r in rows} - {ALL_PRODUCTS})
    for k in range(0, len(codes), 500):
        chunk = codes[k:k + 500]
        names.update({r['sku_code'].upper(): r['description'] or '' for r in _master_items(
            cid, f"i.sku_code IN ({','.join(['%s'] * len(chunk))})", (*chunk, ''), 5000)})
    out = []
    for r in rows:
        o = outlets.get(r['outlet_id'])
        out.append({
            'outlet_id': r['outlet_id'],
            'dealer': o['outlet_name'] if o else f"Outlet {r['outlet_id']} (not in the Outlet Master)",
            'city': (o or {}).get('city') or '',
            'product_code': r['product_code'],
            'all_products': r['product_code'] == ALL_PRODUCTS,
            'description': ('Every product without an SD % of its own below'
                            if r['product_code'] == ALL_PRODUCTS
                            else names.get(r['product_code'].upper()) or r['scheme_description'] or ''),
            'sd_pct': float(r['sd_pct']),
            'product_sd_pct': _num(r['product_sd_pct']),
            'updated_by': r['updated_by'] or '',
            'updated_at': r['updated_at'].isoformat() + 'Z' if r['updated_at'] else None,
        })
    out.sort(key=lambda x: (x['dealer'].casefold(), not x['all_products'], x['product_code']))
    return out


def _product_codes(cid, wanted):
    """Each code as the SKU master (else the scheme file) writes it, in the order given,
    each once. ALL_PRODUCTS passes as it is. Any code in neither: refused, naming it."""
    keys = []
    for c in wanted:
        c = str(c or '').strip()
        if c and c.upper() not in [k.upper() for k in keys]:
            keys.append(c)
    if not keys:
        raise DealerDiscountError('Choose at least one product.')
    found = {ALL_PRODUCTS: ALL_PRODUCTS}
    rest = [k for k in keys if k != ALL_PRODUCTS]
    for k in range(0, len(rest), 500):
        chunk = rest[k:k + 500]
        marks = ','.join(['%s'] * len(chunk))
        for r in _master_items(cid, f'i.sku_code IN ({marks})', (*chunk, ''), 5000):
            found.setdefault(r['sku_code'].upper(), r['sku_code'])
        left = [c for c in chunk if c.upper() not in found]
        if left:
            for r in mysql_manager.execute_query(
                    f"""SELECT product_code FROM product_scheme_discount
                         WHERE company_id = %s AND product_code IN ({','.join(['%s'] * len(left))})""",
                    (cid, *left)) or []:
                found.setdefault(r['product_code'].upper(), r['product_code'])
    unknown = [k for k in keys if k != ALL_PRODUCTS and k.upper() not in found]
    if unknown:
        raise DealerDiscountError(
            f"{', '.join(unknown[:5])}{' and more' if len(unknown) > 5 else ''} "
            f"{'is' if len(unknown) == 1 else 'are'} not in the SKU master or the scheme file. "
            f"Nothing was saved.")
    return [found[ALL_PRODUCTS] if k == ALL_PRODUCTS else found[k.upper()] for k in keys]


def add_dealer_sd(outlet_id, product_codes, sd_pct, user):
    """Set one SD % for a dealer on one or more products (adding them, or changing the %
    of those already set). ALL_PRODUCTS among them sets the dealer's SD % on every
    product. All or nothing: one unknown product and nothing is saved."""
    cid = company_id()
    outlet = _outlet(cid, outlet_id)
    if not isinstance(product_codes, list) or not product_codes:
        raise DealerDiscountError('Choose at least one product.')
    pct = _pct(sd_pct, 'SD %')
    if pct is None:
        raise DealerDiscountError('Enter the SD %.')
    codes = _product_codes(cid, product_codes)
    now, who = datetime.utcnow(), (user or '')[:100]
    with mysql_manager.get_cursor() as cur:
        cur.executemany(
            """INSERT INTO dealer_product_sd (company_id, outlet_id, product_code, sd_pct, updated_by, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE sd_pct = VALUES(sd_pct), updated_by = VALUES(updated_by),
                                       updated_at = VALUES(updated_at)""",
            [(cid, outlet['outlet_id'], code[:100], pct, who, now) for code in codes])
    return len(codes)


def set_dealer_sd(outlet_id, product_code, sd_pct, user):
    """Change one dealer's SD % for one product, or remove it (sd_pct None / '') so the
    product's own SD % applies again. A removed dealer may no longer be in the Outlet
    Master, so removal does not require it."""
    cid = company_id()
    pct = _pct(sd_pct, 'SD %')
    if pct is None:
        mysql_manager.execute_query(
            'DELETE FROM dealer_product_sd WHERE company_id = %s AND outlet_id = %s AND product_code = %s',
            (cid, str(outlet_id), (product_code or '').strip()), fetch=False)
        return
    add_dealer_sd(outlet_id, [product_code], pct, user)


# ── SD % by the dealer's Discount % (per product) ────────────────────────────

def sd_rules(cid=None, codes=None):
    """Every SD % set by Discount %: product, its name, the scheme file's SD % beside it,
    the Discount % and the SD % for dealers on it, who set it and when. `codes` limits it
    to those products. Ordered by product, then Discount %."""
    cid = cid or company_id()
    sql = """SELECT r.product_code, r.discount_pct, r.sd_pct, r.updated_by, r.updated_at,
                    p.sd_pct AS product_sd_pct, p.description AS scheme_description
               FROM product_sd_by_discount r
               LEFT JOIN product_scheme_discount p
                      ON p.company_id = r.company_id AND p.product_code = r.product_code
              WHERE r.company_id = %s"""
    args = [cid]
    if codes is not None:
        if not codes:
            return []
        sql += f" AND r.product_code IN ({','.join(['%s'] * len(codes))})"
        args += list(codes)
    rows = mysql_manager.execute_query(sql + ' ORDER BY r.product_code, r.discount_pct DESC', tuple(args)) or []
    names = {}
    found = sorted({r['product_code'] for r in rows})
    for k in range(0, len(found), 500):
        chunk = found[k:k + 500]
        names.update({r['sku_code'].upper(): r['description'] or '' for r in _master_items(
            cid, f"i.sku_code IN ({','.join(['%s'] * len(chunk))})", (*chunk, ''), 5000)})
    return [{
        'product_code': r['product_code'],
        'description': names.get(r['product_code'].upper()) or r['scheme_description'] or '',
        'discount_pct': float(r['discount_pct']),
        'sd_pct': float(r['sd_pct']),
        'product_sd_pct': _num(r['product_sd_pct']),
        'updated_by': r['updated_by'] or '',
        'updated_at': r['updated_at'].isoformat() + 'Z' if r['updated_at'] else None,
    } for r in rows]


def add_sd_rules(product_codes, discount_pct, sd_pct, user):
    """For dealers on `discount_pct`, give `sd_pct` SD on each of these products (adding
    them, or changing those already set). All or nothing: one unknown product and
    nothing is saved."""
    cid = company_id()
    if not isinstance(product_codes, list) or not product_codes:
        raise DealerDiscountError('Choose at least one product.')
    disc = _pct(discount_pct, 'Dealer Discount %')
    if disc is None:
        raise DealerDiscountError('Enter the dealer Discount % (e.g. 44).')
    pct = _pct(sd_pct, 'SD %')
    if pct is None:
        raise DealerDiscountError('Enter the SD %.')
    codes = [c for c in _product_codes(cid, product_codes) if c != ALL_PRODUCTS]
    if not codes:
        raise DealerDiscountError('Choose at least one product.')
    now, who = datetime.utcnow(), (user or '')[:100]
    with mysql_manager.get_cursor() as cur:
        cur.executemany(
            """INSERT INTO product_sd_by_discount (company_id, product_code, discount_pct, sd_pct, updated_by, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE sd_pct = VALUES(sd_pct), updated_by = VALUES(updated_by),
                                       updated_at = VALUES(updated_at)""",
            [(cid, code[:100], disc, pct, who, now) for code in codes])
    return len(codes)


def set_sd_rule(product_code, discount_pct, sd_pct, user):
    """Change one product's SD % for dealers on one Discount %, or remove it (sd_pct None
    / '') so those dealers get the scheme file's SD % again."""
    cid = company_id()
    disc = _pct(discount_pct, 'Dealer Discount %')
    if disc is None:
        raise DealerDiscountError('Which dealer Discount %?')
    pct = _pct(sd_pct, 'SD %')
    if pct is None:
        mysql_manager.execute_query(
            """DELETE FROM product_sd_by_discount
                WHERE company_id = %s AND product_code = %s AND discount_pct = %s""",
            (cid, (product_code or '').strip(), disc), fetch=False)
        return
    add_sd_rules([product_code], disc, pct, user)


def sd_by_discount(cid, codes):
    """{CODE: {Discount %: SD %}} for these products — what check.py and the bot read."""
    out = {}
    for r in sd_rules(cid, codes):
        out.setdefault(r['product_code'].strip().upper(), {})[round(r['discount_pct'], 2)] = r['sd_pct']
    return out


# ── Discount % per product (for every dealer) ───────────────────────────────

def product_discounts(cid=None, codes=None):
    """Every product with a Discount % of its own: product, its name, the %, who set it
    and when. `codes` limits it to those products. Ordered by product."""
    cid = cid or company_id()
    sql = """SELECT product_code, discount_pct, updated_by, updated_at
               FROM product_discount WHERE company_id = %s"""
    args = [cid]
    if codes is not None:
        if not codes:
            return []
        sql += f" AND product_code IN ({','.join(['%s'] * len(codes))})"
        args += list(codes)
    rows = mysql_manager.execute_query(sql + ' ORDER BY product_code', tuple(args)) or []
    names = {}
    found = sorted({r['product_code'] for r in rows})
    for k in range(0, len(found), 500):
        chunk = found[k:k + 500]
        names.update({r['sku_code'].upper(): r['description'] or '' for r in _master_items(
            cid, f"i.sku_code IN ({','.join(['%s'] * len(chunk))})", (*chunk, ''), 5000)})
    return [{
        'product_code': r['product_code'],
        'description': names.get(r['product_code'].upper(), ''),
        'discount_pct': float(r['discount_pct']),
        'updated_by': r['updated_by'] or '',
        'updated_at': r['updated_at'].isoformat() + 'Z' if r['updated_at'] else None,
    } for r in rows]


def add_product_discounts(product_codes, discount_pct, user):
    """Bill these products at `discount_pct` for every dealer (adding them, or changing
    those already set). All or nothing: one unknown product and nothing is saved."""
    cid = company_id()
    if not isinstance(product_codes, list) or not product_codes:
        raise DealerDiscountError('Choose at least one product.')
    disc = _pct(discount_pct, 'Discount %')
    if disc is None:
        raise DealerDiscountError('Enter the Discount %.')
    codes = [c for c in _product_codes(cid, product_codes) if c != ALL_PRODUCTS]
    if not codes:
        raise DealerDiscountError('Choose at least one product.')
    now, who = datetime.utcnow(), (user or '')[:100]
    with mysql_manager.get_cursor() as cur:
        cur.executemany(
            """INSERT INTO product_discount (company_id, product_code, discount_pct, updated_by, updated_at)
               VALUES (%s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE discount_pct = VALUES(discount_pct), updated_by = VALUES(updated_by),
                                       updated_at = VALUES(updated_at)""",
            [(cid, code[:100], disc, who, now) for code in codes])
    return len(codes)


def set_product_discount(product_code, discount_pct, user):
    """Change one product's Discount %, or remove it (None / '') so each dealer's own
    Discount % applies to it again."""
    cid = company_id()
    disc = _pct(discount_pct, 'Discount %')
    if disc is None:
        mysql_manager.execute_query(
            'DELETE FROM product_discount WHERE company_id = %s AND product_code = %s',
            (cid, (product_code or '').strip()), fetch=False)
        return
    add_product_discounts([product_code], disc, user)


def product_discount_map(cid, codes):
    """{CODE: Discount %} for these products — what check.py reads."""
    return {r['product_code'].strip().upper(): r['discount_pct'] for r in product_discounts(cid, codes)}


# ── Pack Size per product ─────────────────────────────────────────

def _qty(value):
    """A Pack Size: a number above 0 (whole, or up to 3 decimals); None when blank."""
    if value is None or str(value).strip() == '':
        return None
    try:
        q = round(float(str(value).strip()), 3)
    except ValueError:
        raise DealerDiscountError('Enter the Pack Size as a number, e.g. 600.')
    if not q > 0:
        raise DealerDiscountError('The Pack Size must be more than 0.')
    return q


def product_min_qtys(cid=None, codes=None):
    """Every product with a Pack Size: product, its name, the qty, who set it
    and when. `codes` limits it to those products. Ordered by product."""
    cid = cid or company_id()
    sql = """SELECT product_code, min_qty, updated_by, updated_at
               FROM product_min_qty WHERE company_id = %s"""
    args = [cid]
    if codes is not None:
        if not codes:
            return []
        sql += f" AND product_code IN ({','.join(['%s'] * len(codes))})"
        args += list(codes)
    rows = mysql_manager.execute_query(sql + ' ORDER BY product_code', tuple(args)) or []
    names = {}
    found = sorted({r['product_code'] for r in rows})
    for k in range(0, len(found), 500):
        chunk = found[k:k + 500]
        names.update({r['sku_code'].upper(): r['description'] or '' for r in _master_items(
            cid, f"i.sku_code IN ({','.join(['%s'] * len(chunk))})", (*chunk, ''), 5000)})
    return [{
        'product_code': r['product_code'],
        'description': names.get(r['product_code'].upper(), ''),
        'min_qty': float(r['min_qty']),
        'updated_by': r['updated_by'] or '',
        'updated_at': r['updated_at'].isoformat() + 'Z' if r['updated_at'] else None,
    } for r in rows]


def add_product_min_qtys(product_codes, min_qty, user):
    """Sell these products only in multiples of `min_qty` (adding them, or changing those
    already set). All or nothing: one unknown product and nothing is saved."""
    cid = company_id()
    if not isinstance(product_codes, list) or not product_codes:
        raise DealerDiscountError('Choose at least one product.')
    q = _qty(min_qty)
    if q is None:
        raise DealerDiscountError('Enter the Pack Size.')
    codes = [c for c in _product_codes(cid, product_codes) if c != ALL_PRODUCTS]
    if not codes:
        raise DealerDiscountError('Choose at least one product.')
    now, who = datetime.utcnow(), (user or '')[:100]
    with mysql_manager.get_cursor() as cur:
        cur.executemany(
            """INSERT INTO product_min_qty (company_id, product_code, min_qty, updated_by, updated_at)
               VALUES (%s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE min_qty = VALUES(min_qty), updated_by = VALUES(updated_by),
                                       updated_at = VALUES(updated_at)""",
            [(cid, code[:100], q, who, now) for code in codes])
    return len(codes)


def set_product_min_qty(product_code, min_qty, user):
    """Change one product's Pack Size, or remove it (None / '') so any quantity
    may be billed again."""
    cid = company_id()
    q = _qty(min_qty)
    if q is None:
        mysql_manager.execute_query(
            'DELETE FROM product_min_qty WHERE company_id = %s AND product_code = %s',
            (cid, (product_code or '').strip()), fetch=False)
        return
    add_product_min_qtys([product_code], q, user)


def product_min_qty_map(cid, codes):
    """{CODE: Pack Size} for these products — what check.py reads."""
    return {r['product_code'].strip().upper(): r['min_qty'] for r in product_min_qtys(cid, codes)}


# ── scheme discounts (SD % per product) ──────────────────────────────────────

def _rows_of(data, filename):
    """The file's rows as lists of cells: .xlsx / .xls / .csv."""
    name = (filename or '').lower()
    if name.endswith('.csv'):
        text = data.decode('utf-8-sig', errors='replace')
        return [list(r) for r in csv.reader(io.StringIO(text))]
    if name.endswith('.xlsx') or name.endswith('.xlsm'):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    if name.endswith('.xls'):
        import pandas as pd
        df = pd.read_excel(io.BytesIO(data), header=None, dtype=object)
        return df.where(df.notna(), None).values.tolist()
    raise DealerDiscountError('Upload the scheme file as .xlsx, .xls or .csv.')


def parse_scheme(data, filename):
    """[{product_code, description, sd_pct}], warnings. The header row is the one with
    "Product Code"; the % column is the one whose header says discount (e.g. "Schem
    Discount"). Values written as fractions (0.07) are read as % (7); a file of whole
    numbers (7) is read as it is."""
    rows = _rows_of(data, filename)
    head_i = code_i = desc_i = pct_i = None
    for i, r in enumerate(rows[:20]):
        cells = [str(c or '').strip().lower() for c in r]
        if any(c in ('product code', 'item code', 'sku code', 'product_code') for c in cells):
            head_i = i
            code_i = next(j for j, c in enumerate(cells) if c in ('product code', 'item code', 'sku code', 'product_code'))
            desc_i = next((j for j, c in enumerate(cells) if 'desc' in c or c in ('product name', 'item name')), None)
            pct_i = next((j for j, c in enumerate(cells) if 'discount' in c or c in ('sd', 'sd %', 'sd%')), None)
            break
    if head_i is None or pct_i is None:
        raise DealerDiscountError('No header row with "Product Code" and a discount column (e.g. '
                                  '"Schem Discount") in the first 20 rows — nothing was changed.')
    warnings, raw = [], []
    for n, r in enumerate(rows[head_i + 1:], start=head_i + 2):
        cell = lambda j: r[j] if j is not None and j < len(r) else None
        code = str(cell(code_i) or '').strip()
        if not code:
            if any(c not in (None, '') for c in r):
                warnings.append(f'Row {n}: no Product Code — skipped')
            continue
        v = cell(pct_i)
        if v is None or (isinstance(v, str) and not v.strip()):
            warnings.append(f'Row {n}: {code} has no discount — skipped')
            continue
        try:
            pct_given = isinstance(v, str) and v.strip().endswith('%')
            d = Decimal(str(v).strip().rstrip('%').strip())
        except Exception:
            warnings.append(f'Row {n}: {code} discount "{v}" is not a number — skipped')
            continue
        raw.append((n, code, str(cell(desc_i) or '').strip(), d, pct_given))
    if not raw:
        raise DealerDiscountError('No product with a discount in this file — nothing was changed.')
    as_fraction = max(d for _, _, _, d, given in raw if not given) <= 1 if any(not g for *_, g in raw) else False
    out, seen = {}, {}
    for n, code, desc, d, given in raw:
        pct = d if given or not as_fraction else d * 100
        pct = pct.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if pct < 0 or pct > 100:
            warnings.append(f'Row {n}: {code} discount {pct}% is outside 0–100 — skipped')
            continue
        key = code.upper()
        if key in seen:
            warnings.append(f'Row {n}: {code} repeats row {seen[key]} — this row kept')
        seen[key] = n
        out[key] = {'product_code': code, 'description': desc[:255], 'sd_pct': pct}
    if not out:
        raise DealerDiscountError('No usable discount in this file — nothing was changed.')
    return list(out.values()), warnings


def upload_scheme(data, filename, user):
    if len(data) > MAX_UPLOAD_BYTES:
        raise DealerDiscountError('The file is over 5 MB — nothing was changed.')
    rows, warnings = parse_scheme(data, filename)
    cid = company_id()
    with mysql_manager.get_cursor() as cur:
        cur.execute("""INSERT INTO scheme_discount_upload (company_id, filename, row_count, uploaded_by)
                       VALUES (%s, %s, %s, %s)""", (cid, (filename or '')[:255], len(rows), (user or '')[:100]))
        upload_id = cur.lastrowid
        cur.execute('DELETE FROM product_scheme_discount WHERE company_id = %s', (cid,))
        cur.executemany(
            """INSERT INTO product_scheme_discount (company_id, upload_id, product_code, description, sd_pct)
               VALUES (%s, %s, %s, %s, %s)""",
            [(cid, upload_id, r['product_code'][:100], r['description'], r['sd_pct']) for r in rows])
    with_sd = sum(1 for r in rows if r['sd_pct'] > 0)
    return {'filename': filename, 'products': len(rows), 'with_sd': with_sd,
            'warnings': warnings[:50], 'warning_count': len(warnings)}


def scheme_status():
    cid = company_id()
    last = mysql_manager.execute_query(
        """SELECT filename, row_count, uploaded_by, uploaded_on FROM scheme_discount_upload
            WHERE company_id = %s ORDER BY id DESC LIMIT 1""", (cid,)) or []
    if not last:
        return None
    r = last[0]
    return {'filename': r['filename'], 'products': r['row_count'], 'uploaded_by': r['uploaded_by'],
            'uploaded_on': r['uploaded_on'].isoformat() + 'Z' if r['uploaded_on'] else None}


def list_schemes(search='', limit=2000):
    cid = company_id()
    sql = """SELECT product_code, description, sd_pct FROM product_scheme_discount
              WHERE company_id = %s"""
    params = [cid]
    t = (search or '').strip()
    if t:
        sql += " AND (product_code LIKE %s OR description LIKE %s)"
        params += [f'%{t}%', f'%{t}%']
    sql += " ORDER BY product_code LIMIT %s"
    params.append(max(1, min(int(limit), 5000)))
    return [{'product_code': r['product_code'], 'description': r['description'],
             'sd_pct': float(r['sd_pct'])}
            for r in mysql_manager.execute_query(sql, tuple(params)) or []]

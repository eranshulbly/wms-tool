# -*- encoding: utf-8 -*-
"""Dealer Discounts service. Ebco only (the same company Beat Outstanding acts on).

A dealer is an Active outlet of the Outlet Master (bo_outlet — Beat Outstanding's upload,
one copy shared by every page that reads it). Its discounts:

  Discount %       from its Outlet Category: Special Discount 44, General Discount 42,
                   any other category none. Every Outlet Master upload refreshes the
                   category, so the % follows it — unless a % has been set by hand for
                   that dealer, which then stays until it is cleared.
  Cash Discount %  set by hand per dealer; none until set.
  SD %             per product, not per dealer: the most Scheme Discount allowed on that
                   product (the scheme file, product_scheme_discount).

Nothing here checks an invoice yet — this is the place the % are kept and shown.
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
    outlet = next((o for o in _outlets(cid) if o['outlet_id'] == str(outlet_id)), None)
    if not outlet:
        raise DealerDiscountError('That dealer is not in the Outlet Master (Active outlets).')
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

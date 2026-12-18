# -*- encoding: utf-8 -*-
"""Delivery routes (Supply Sheet → Routes): which dealers go out together.

A route is a name and a set of dealers from the dealer table. A dealer is on at most one
route (delivery_route_dealer.uq_drd_dealer), so no invoice can be listed under two routes.
The supply sheet is made for one route (route_sheet.py).

Kept by hand on the Routes tab — add/rename/deactivate a route, add a dealer to it (a
dealer on another route is moved only when the user confirms), take one off — or by one
upload: the Excel downloaded from the tab is the whole current mapping, and the file
uploaded back REPLACES the whole mapping (recorded as a new mapping, delivery_route_mapping).

Matching an uploaded row to a dealer, first that answers:
  Dealer ID  → that dealer.
  GSTIN      → the dealer with it; else the Outlet Master outlet with it (a new dealer).
  Outlet Id  → the dealer with the outlet's GSTIN or name; else the outlet (a new dealer).
  Dealer Name → the one dealer whose name matches, ignoring case, spaces, punctuation and
               'M/S' — or that starts with it / that it starts with (Bizom's invoices cut
               names short); else the one Outlet Master outlet so named (a new dealer).
A dealer not in the dealer table but in the Outlet Master is created from it (name, GSTIN,
town). Anything else is refused, row by row, and nothing is saved until every row is good.

Every change — by hand or by upload — is written to delivery_route_log.
"""

import re
from datetime import datetime
from io import BytesIO

from api.db_manager import mysql_manager
from api.core.logging import get_logger
from api.modules.platform.catalog.dealer_business import normalize_gstin

logger = get_logger(__name__)

MAX_NAME = 100
MAX_UPLOAD_ROWS = 5000


class RouteError(Exception):
    """Refused, with the reason for the user. Nothing was changed. `code` lets the page
    act (e.g. 'on_other_route': ask before moving); `data` carries what it needs."""

    def __init__(self, msg, code='invalid', data=None):
        super().__init__(msg)
        self.code = code
        self.data = data or {}


# ── helpers ──────────────────────────────────────────────────────────────────

def _in(ids):
    return ','.join(['%s'] * len(ids))


def norm_name(name):
    """A dealer name compared: upper case, no 'M/S', letters and digits only."""
    s = (name or '').upper().strip()
    s = re.sub(r'^M\s*/\s*S\.?\s*', '', s)
    return re.sub(r'[^A-Z0-9]', '', s)


def _clean_route_name(name):
    name = ' '.join(str(name or '').split())
    if not name:
        raise RouteError('Enter the route name.')
    if len(name) > MAX_NAME:
        raise RouteError(f'A route name can be at most {MAX_NAME} characters.')
    return name


def _who(user):
    return getattr(user, 'id', None), (getattr(user, 'name', '') or '')[:100]


def _log(c, action, user, route=None, dealer=None, detail='', mapping_id=None):
    uid, uname = _who(user)
    c.execute(
        """INSERT INTO delivery_route_log (action, route_id, route_name, dealer_id, dealer_name,
                                           detail, mapping_id, user_id, user_name, at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (action, (route or {}).get('route_id'), ((route or {}).get('name') or '')[:100],
         (dealer or {}).get('dealer_id'), ((dealer or {}).get('name') or '')[:255],
         (detail or '')[:500], mapping_id, uid, uname, datetime.utcnow()))


def towns_by_gstin(gstins):
    """{GSTIN: city} from the Outlet Master, for GSTINs with one city there."""
    gstins = sorted({g for g in gstins if g})
    if not gstins:
        return {}
    rows = mysql_manager.execute_query(
        f"""SELECT UPPER(gstin) AS g, MIN(city) AS city FROM bo_outlet
             WHERE UPPER(gstin) IN ({_in(gstins)}) AND city IS NOT NULL AND city <> ''
             GROUP BY UPPER(gstin) HAVING COUNT(DISTINCT city) = 1""", tuple(gstins)) or []
    return {r['g']: r['city'] for r in rows}


def _dealer_out(r, towns):
    g = normalize_gstin(r.get('gstin'))
    return {'dealer_id': r['dealer_id'], 'name': r['name'] or '', 'gstin': g or '',
            'town': towns.get(g) or (r.get('town') or '')}


def _route(route_id):
    rows = mysql_manager.execute_query(
        'SELECT route_id, name, is_active FROM delivery_route WHERE route_id = %s', (route_id,)) or []
    if not rows:
        raise RouteError('That route does not exist (any more) — refresh.', 'not_found')
    return rows[0]


def _dealer(dealer_id):
    rows = mysql_manager.execute_query(
        'SELECT dealer_id, name, gstin, town FROM dealer WHERE dealer_id = %s', (dealer_id,)) or []
    if not rows:
        raise RouteError('That dealer does not exist (any more) — refresh.', 'not_found')
    return rows[0]


# ── reading ──────────────────────────────────────────────────────────────────

def list_routes():
    """Every route, active ones first, with how many dealers it has."""
    rows = mysql_manager.execute_query(
        """SELECT r.route_id, r.name, r.is_active, COUNT(d.id) AS dealer_count
             FROM delivery_route r LEFT JOIN delivery_route_dealer d ON d.route_id = r.route_id
            GROUP BY r.route_id, r.name, r.is_active
            ORDER BY r.is_active DESC, r.name""") or []
    return [{'route_id': r['route_id'], 'name': r['name'], 'is_active': bool(r['is_active']),
             'dealer_count': int(r['dealer_count'] or 0)} for r in rows]


def route_dealers(route_id):
    """The dealers on a route, by name."""
    route = _route(route_id)
    rows = mysql_manager.execute_query(
        """SELECT d.dealer_id, d.name, d.gstin, d.town FROM delivery_route_dealer rd
             JOIN dealer d ON d.dealer_id = rd.dealer_id
            WHERE rd.route_id = %s ORDER BY d.name""", (route_id,)) or []
    towns = towns_by_gstin(normalize_gstin(r['gstin']) for r in rows)
    return {'route': {'route_id': route['route_id'], 'name': route['name'],
                      'is_active': bool(route['is_active'])},
            'dealers': [_dealer_out(r, towns) for r in rows]}


def search_dealers(q, limit=20):
    """Dealers whose name or GSTIN contains `q`, each with the route it is on (if any)."""
    q = ' '.join(str(q or '').split())
    if len(q) < 2:
        return []
    like = f'%{q}%'
    rows = mysql_manager.execute_query(
        f"""SELECT d.dealer_id, d.name, d.gstin, d.town, r.route_id, r.name AS route_name
              FROM dealer d
              LEFT JOIN delivery_route_dealer rd ON rd.dealer_id = d.dealer_id
              LEFT JOIN delivery_route r ON r.route_id = rd.route_id
             WHERE d.name LIKE %s OR d.gstin LIKE %s
             ORDER BY d.name LIKE %s DESC, d.name LIMIT {int(limit)}""",
        (like, like, f'{q}%')) or []
    towns = towns_by_gstin(normalize_gstin(r['gstin']) for r in rows)
    return [{**_dealer_out(r, towns), 'route_id': r['route_id'], 'route_name': r['route_name'] or ''}
            for r in rows]


def unrouted_dealers():
    """Dealers on no route, by name."""
    rows = mysql_manager.execute_query(
        """SELECT d.dealer_id, d.name, d.gstin, d.town FROM dealer d
            WHERE NOT EXISTS (SELECT 1 FROM delivery_route_dealer rd WHERE rd.dealer_id = d.dealer_id)
            ORDER BY d.name""") or []
    towns = towns_by_gstin(normalize_gstin(r['gstin']) for r in rows)
    return [_dealer_out(r, towns) for r in rows]


def last_mapping():
    rows = mysql_manager.execute_query(
        'SELECT * FROM delivery_route_mapping ORDER BY mapping_id DESC LIMIT 1') or []
    if not rows:
        return None
    r = rows[0]
    return {'mapping_id': r['mapping_id'], 'filename': r['filename'], 'route_count': r['route_count'],
            'dealer_count': r['dealer_count'], 'created_dealers': r['created_dealers'],
            'uploaded_by': r['uploaded_by_name'],
            'uploaded_at': r['uploaded_at'].isoformat() + 'Z' if r['uploaded_at'] else None}


def history(limit=200):
    """The latest changes to routes, newest first."""
    rows = mysql_manager.execute_query(
        f'SELECT * FROM delivery_route_log ORDER BY id DESC LIMIT {max(1, min(int(limit), 1000))}') or []
    return [{'action': r['action'], 'route_name': r['route_name'], 'dealer_name': r['dealer_name'],
             'detail': r['detail'], 'user_name': r['user_name'],
             'at': r['at'].isoformat() + 'Z' if r['at'] else None} for r in rows]


# ── changing by hand ─────────────────────────────────────────────────────────

def create_route(name, user):
    name = _clean_route_name(name)
    if mysql_manager.execute_query('SELECT 1 FROM delivery_route WHERE name = %s', (name,)):
        raise RouteError(f'There is already a route named {name}.', 'exists')
    with mysql_manager.get_cursor() as c:
        c.execute('INSERT INTO delivery_route (name, is_active, created_by) VALUES (%s, 1, %s)',
                  (name, _who(user)[0]))
        rid = c.lastrowid
        _log(c, 'create', user, {'route_id': rid, 'name': name})
    return {'route_id': rid, 'name': name, 'is_active': True, 'dealer_count': 0}


def rename_route(route_id, name, user):
    route = _route(route_id)
    name = _clean_route_name(name)
    if name == route['name']:
        return
    clash = mysql_manager.execute_query(
        'SELECT route_id FROM delivery_route WHERE name = %s AND route_id <> %s', (name, route_id))
    if clash:
        raise RouteError(f'There is already a route named {name}.', 'exists')
    with mysql_manager.get_cursor() as c:
        c.execute('UPDATE delivery_route SET name = %s WHERE route_id = %s', (name, route_id))
        _log(c, 'rename', user, {'route_id': route_id, 'name': name}, detail=f"was {route['name']}")


def set_active(route_id, active, user):
    """An inactive route is not offered for supply sheets. Only an empty route can be made
    inactive: its dealers would otherwise drop out of every sheet unnoticed."""
    route = _route(route_id)
    if bool(route['is_active']) == bool(active):
        return
    if not active:
        n = mysql_manager.execute_query(
            'SELECT COUNT(*) AS n FROM delivery_route_dealer WHERE route_id = %s', (route_id,))[0]['n']
        if n:
            raise RouteError(f"{route['name']} still has {n} dealer(s). Move or remove them first.",
                             'not_empty')
    with mysql_manager.get_cursor() as c:
        c.execute('UPDATE delivery_route SET is_active = %s WHERE route_id = %s', (1 if active else 0, route_id))
        _log(c, 'activate' if active else 'deactivate', user, route)


def add_dealer(route_id, dealer_id, user, move=False):
    """Put a dealer on a route. On another route already: refused with code
    'on_other_route' unless `move` (the user confirmed), then moved."""
    route = _route(route_id)
    if not route['is_active']:
        raise RouteError(f"{route['name']} is inactive. Make it active first.", 'inactive')
    dealer = _dealer(dealer_id)
    cur = mysql_manager.execute_query(
        """SELECT r.route_id, r.name FROM delivery_route_dealer rd
             JOIN delivery_route r ON r.route_id = rd.route_id WHERE rd.dealer_id = %s""",
        (dealer_id,)) or []
    if cur and cur[0]['route_id'] == route['route_id']:
        return {'moved_from': None}
    if cur and not move:
        raise RouteError(f"{dealer['name']} is on route {cur[0]['name']}. Move it to {route['name']}?",
                         'on_other_route', {'from_route': cur[0]['name'], 'dealer_name': dealer['name']})
    with mysql_manager.get_cursor() as c:
        if cur:
            c.execute('UPDATE delivery_route_dealer SET route_id = %s, added_by = %s, added_at = %s '
                      'WHERE dealer_id = %s', (route_id, _who(user)[0], datetime.utcnow(), dealer_id))
            _log(c, 'move', user, route, dealer, detail=f"from {cur[0]['name']}")
        else:
            c.execute('INSERT INTO delivery_route_dealer (route_id, dealer_id, added_by, added_at) '
                      'VALUES (%s, %s, %s, %s)', (route_id, dealer_id, _who(user)[0], datetime.utcnow()))
            _log(c, 'add', user, route, dealer)
    return {'moved_from': cur[0]['name'] if cur else None}


def remove_dealer(route_id, dealer_id, user):
    route = _route(route_id)
    dealer = _dealer(dealer_id)
    with mysql_manager.get_cursor() as c:
        c.execute('DELETE FROM delivery_route_dealer WHERE route_id = %s AND dealer_id = %s',
                  (route_id, dealer_id))
        if c.rowcount:
            _log(c, 'remove', user, route, dealer)


# ── the whole mapping as Excel ───────────────────────────────────────────────

HEADERS = ['Route', 'Dealer ID', 'Dealer Name', 'GSTIN', 'Town']


def export_xlsx():
    """The current mapping, ready to edit and upload back: sheet 'Routes' (one row per
    dealer; a route with no dealers is one row with the route only), with 'Dealers on no
    route' and 'Outlets not yet dealers' (Outlet Master) to copy rows from."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    rows = mysql_manager.execute_query(
        """SELECT r.name AS route, d.dealer_id, d.name, d.gstin, d.town
             FROM delivery_route r
             LEFT JOIN delivery_route_dealer rd ON rd.route_id = r.route_id
             LEFT JOIN dealer d ON d.dealer_id = rd.dealer_id
            WHERE r.is_active = 1 ORDER BY r.name, d.name""") or []
    towns = towns_by_gstin(normalize_gstin(r['gstin']) for r in rows)
    free = unrouted_dealers()
    dealer_gst = {normalize_gstin(r['gstin']) for r in mysql_manager.execute_query(
        "SELECT gstin FROM dealer WHERE gstin IS NOT NULL AND gstin <> ''") or []}
    dealer_names = {norm_name(r['name']) for r in mysql_manager.execute_query('SELECT name FROM dealer') or []}
    outlets = [o for o in mysql_manager.execute_query(
        """SELECT outlet_id, outlet_name, gstin, city, beat_name FROM bo_outlet ORDER BY outlet_name""") or []
        if normalize_gstin(o['gstin']) not in dealer_gst and norm_name(o['outlet_name']) not in dealer_names]

    wb = Workbook()
    ws = wb.active
    ws.title = 'Routes'
    ws.append(HEADERS)
    for r in rows:
        g = normalize_gstin(r['gstin'])
        ws.append([r['route'], r['dealer_id'], r['name'] or '', g or '',
                   (towns.get(g) or r['town'] or '') if r['dealer_id'] else ''])
    w2 = wb.create_sheet('Dealers on no route')
    w2.append(['Dealer ID', 'Dealer Name', 'GSTIN', 'Town'])
    for d in free:
        w2.append([d['dealer_id'], d['name'], d['gstin'], d['town']])
    w3 = wb.create_sheet('Outlets not yet dealers')
    w3.append(['Outlet Id', 'Outlet Name', 'GSTIN', 'City', 'Beat'])
    for o in outlets:
        w3.append([o['outlet_id'], o['outlet_name'], normalize_gstin(o['gstin']) or '', o['city'] or '',
                   o['beat_name'] or ''])
    w4 = wb.create_sheet('How to use')
    for line in [
        ['Edit the Routes sheet and upload it back: it REPLACES the whole route mapping.'],
        ['One row per dealer: Route, and the dealer by Dealer ID, GSTIN or Dealer Name.'],
        ['A dealer not yet in the system: copy its row from "Outlets not yet dealers" (Outlet Id, name, GSTIN).'],
        ['A dealer can be on one route only. A route not in the file becomes inactive.'],
        ['Dealers left out of the file are taken off their route.'],
    ]:
        w4.append(line)
    for sheet in (ws, w2, w3):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for i, width in enumerate([24, 11, 44, 18, 18], 1):
            sheet.column_dimensions[get_column_letter(i)].width = width
        sheet.freeze_panes = 'A2'
    w4.column_dimensions['A'].width = 110
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── upload: read, check, replace ─────────────────────────────────────────────

_ALIASES = {
    'route': ('route', 'route name', 'routename'),
    'dealer_id': ('dealer id', 'dealerid', 'dealer_id'),
    'name': ('dealer name', 'dealer', 'name', 'party', 'party name', 'outlet name'),
    'gstin': ('gstin', 'gst', 'gst no', 'gstin no', 'gst number'),
    'outlet_id': ('outlet id', 'outletid', 'outlet_id', 'dms outlet id'),
}


def _read(data, filename):
    """The uploaded rows: [{row, route, dealer_id, name, gstin, outlet_id}]."""
    import pandas as pd
    fn = (filename or '').lower()
    try:
        if fn.endswith('.csv'):
            df = pd.read_csv(BytesIO(data), dtype=str, encoding='utf-8-sig')
        elif fn.endswith(('.xlsx', '.xls')):
            book = pd.read_excel(BytesIO(data), dtype=str, sheet_name=None)
            df = book.get('Routes')
            if df is None:
                df = next(iter(book.values()))
        else:
            raise RouteError('Upload the Excel (.xlsx) or a CSV file.')
    except RouteError:
        raise
    except Exception as e:  # noqa: BLE001 — a file we cannot read is the user's to fix
        raise RouteError(f'Could not read {filename}: {e}')
    cols = {}
    for c in df.columns:
        key = ' '.join(str(c).strip().lower().replace('_', ' ').split())
        for field, names in _ALIASES.items():
            if key in names and field not in cols:
                cols[field] = c
    if 'route' not in cols:
        raise RouteError('The file has no "Route" column. Download the current mapping and edit that file.')
    if not ({'dealer_id', 'name', 'gstin', 'outlet_id'} & set(cols)):
        raise RouteError('The file needs a dealer column: "Dealer ID", "GSTIN", "Outlet Id" or "Dealer Name".')
    out = []
    for i, rec in enumerate(df.to_dict('records'), start=2):
        def get(field):
            v = rec.get(cols[field]) if field in cols else None
            v = '' if v is None or (isinstance(v, float) and v != v) else str(v)
            return ' '.join(v.split())
        row = {'row': i, 'route': get('route'), 'dealer_id': get('dealer_id'), 'name': get('name'),
               'gstin': get('gstin'), 'outlet_id': get('outlet_id')}
        if not any(row[k] for k in ('route', 'dealer_id', 'name', 'gstin', 'outlet_id')):
            continue                                   # blank line
        out.append(row)
    if len(out) > MAX_UPLOAD_ROWS:
        raise RouteError(f'The file has {len(out)} rows; at most {MAX_UPLOAD_ROWS}.')
    return out


class _Lookup:
    """The dealer table and the Outlet Master, loaded once per upload."""

    def __init__(self):
        self.dealers = {r['dealer_id']: r for r in mysql_manager.execute_query(
            'SELECT dealer_id, name, gstin, town FROM dealer') or []}
        self.by_gstin, self.by_name = {}, {}
        for d in self.dealers.values():
            g = normalize_gstin(d['gstin'])
            if g:
                self.by_gstin.setdefault(g, []).append(d['dealer_id'])
            self.by_name.setdefault(norm_name(d['name']), []).append(d['dealer_id'])
        self.outlets = mysql_manager.execute_query(
            'SELECT outlet_id, outlet_name, gstin, city FROM bo_outlet') or []
        self.o_by_id, self.o_by_gstin, self.o_by_name = {}, {}, {}
        for o in self.outlets:
            self.o_by_id[str(o['outlet_id']).strip().upper()] = o
            g = normalize_gstin(o['gstin'])
            if g:
                self.o_by_gstin.setdefault(g, []).append(o)
            self.o_by_name.setdefault(norm_name(o['outlet_name']), []).append(o)

    def dealer_by_name(self, name):
        """Dealer ids for a name: exact (normalised), else the unique prefix match either way."""
        n = norm_name(name)
        if not n:
            return []
        if n in self.by_name:
            return self.by_name[n]
        if len(n) < 8:
            return []
        hits = [i for k, ids in self.by_name.items() if len(k) >= 8 and (k.startswith(n) or n.startswith(k))
                for i in ids]
        return sorted(set(hits))

    def _outlet(self, o):
        """An Outlet Master outlet: the dealer already made from it (same GSTIN, else same
        name and no other GSTIN), else the outlet itself, to create the dealer from."""
        og = normalize_gstin(o['gstin'])
        ids = self.by_gstin.get(og, []) if og else []
        if not ids:
            ids = [i for i in self.dealer_by_name(o['outlet_name'])
                   if not og or not normalize_gstin(self.dealers[i]['gstin'])]
        if len(ids) == 1:
            return ids[0], None, None
        if len(ids) > 1:
            return None, None, f"{len(ids)} dealers match outlet {o['outlet_name']}; use the Dealer ID."
        return None, o, None

    def resolve(self, row):
        """(dealer_id or None, outlet to create from or None, error or None)."""
        if row['dealer_id']:
            try:
                did = int(float(row['dealer_id']))
            except ValueError:
                return None, None, f"Dealer ID {row['dealer_id']} is not a number."
            if did not in self.dealers:
                return None, None, f"No dealer with Dealer ID {did}."
            return did, None, None
        g = normalize_gstin(row['gstin'])
        if row['gstin'] and not g:
            return None, None, f"{row['gstin']} is not a GSTIN."
        if g:
            ids = self.by_gstin.get(g, [])
            if len(ids) == 1:
                return ids[0], None, None
            if len(ids) > 1:
                return None, None, f'{len(ids)} dealers have GSTIN {g}.'
            outs = self.o_by_gstin.get(g, [])
            if outs:
                return self._outlet(outs[0])
            if not row['name'] and not row['outlet_id']:
                return None, None, f'No dealer or Outlet Master outlet has GSTIN {g}.'
        if row['outlet_id']:
            o = self.o_by_id.get(row['outlet_id'].upper())
            if not o:
                return None, None, f"No outlet with Outlet Id {row['outlet_id']} in the Outlet Master."
            return self._outlet(o)
        if row['name']:
            ids = self.dealer_by_name(row['name'])
            if len(ids) == 1:
                return ids[0], None, None
            if len(ids) > 1:
                names = ', '.join(sorted(self.dealers[i]['name'] for i in ids)[:4])
                return None, None, f'{len(ids)} dealers match "{row["name"]}" ({names}); use the Dealer ID.'
            outs = self.o_by_name.get(norm_name(row['name']), [])
            if len(outs) == 1:
                return None, outs[0], None
            if len(outs) > 1:
                return None, None, f'{len(outs)} Outlet Master outlets are named "{row["name"]}"; use the Outlet Id.'
            return None, None, f'"{row["name"]}" is neither a dealer nor in the Outlet Master.'
        return None, None, 'No dealer given.'


def check_upload(data, filename):
    """The upload checked against the dealers and the current mapping — changes nothing.
    {rows: [...], errors: n, summary: {...}, removed: [...], ...}."""
    rows = _read(data, filename)
    if not rows:
        raise RouteError(f'{filename} has no rows.')
    look = _Lookup()
    current = {r['dealer_id']: r for r in mysql_manager.execute_query(
        """SELECT rd.dealer_id, r.name AS route FROM delivery_route_dealer rd
             JOIN delivery_route r ON r.route_id = rd.route_id""") or []}
    existing_routes = {r['name'].upper(): r for r in mysql_manager.execute_query(
        'SELECT route_id, name, is_active FROM delivery_route') or []}

    out, seen, new_outlets = [], {}, {}
    route_names = {}
    for row in rows:
        res = {'row': row['row'], 'route': row['route'],
               'given': row['name'] or row['gstin'] or row['outlet_id'] or row['dealer_id'],
               'status': 'ok', 'message': '', 'dealer_id': None, 'dealer_name': '', 'from_route': ''}
        if not row['route']:
            res.update(status='error', message='No route.')
            out.append(res)
            continue
        if len(row['route']) > MAX_NAME:
            res.update(status='error', message=f'Route name longer than {MAX_NAME} characters.')
            out.append(res)
            continue
        route_key = row['route'].upper()
        route_names.setdefault(route_key, existing_routes.get(route_key, {}).get('name') or row['route'])
        res['route'] = route_names[route_key]
        if not (row['dealer_id'] or row['name'] or row['gstin'] or row['outlet_id']):
            res['status'] = 'route_only'                 # a route with no dealers (yet)
            out.append(res)
            continue
        did, outlet, err = look.resolve(row)
        if err:
            res.update(status='error', message=err)
            out.append(res)
            continue
        if outlet is not None:
            okey = str(outlet['outlet_id']).strip().upper()
            res.update(status='new', dealer_name=outlet['outlet_name'], outlet_id=okey,
                       message='New dealer from the Outlet Master.')
            key = ('o', okey)
            new_outlets[okey] = outlet
        else:
            d = look.dealers[did]
            res.update(dealer_id=did, dealer_name=d['name'])
            key = ('d', did)
            was = current.get(did)
            if was and was['route'].upper() != route_key:
                res.update(status='move', from_route=was['route'], message=f"Moves from {was['route']}.")
            elif not was:
                res.update(status='add', message='Added to the route.')
        if key in seen:
            first = seen[key]
            if first['route'].upper() == route_key:
                res.update(status='duplicate', message=f"Same dealer as row {first['row']}; counted once.")
            else:
                res.update(status='error',
                           message=f"Also on {first['route']} (row {first['row']}). A dealer can be on one route only.")
        else:
            seen[key] = res
        out.append(res)

    in_file = {k[1] for k in seen if k[0] == 'd'}
    names = {d['dealer_id']: d['name'] for d in look.dealers.values()}
    removed = sorted(({'dealer_id': did, 'dealer_name': names.get(did, ''), 'route': r['route']}
                      for did, r in current.items() if did not in in_file),
                     key=lambda x: (x['route'], x['dealer_name']))
    file_routes = set(route_names)
    deactivated = sorted(r['name'] for k, r in existing_routes.items() if r['is_active'] and k not in file_routes)
    errors = sum(1 for r in out if r['status'] == 'error')
    summary = {
        'rows': len(out),
        'routes': len(file_routes),
        'new_routes': sorted(n for k, n in route_names.items() if k not in existing_routes),
        'dealers': len(seen),
        'added': sum(1 for r in out if r['status'] == 'add'),
        'moved': sum(1 for r in out if r['status'] == 'move'),
        'new_dealers': len(new_outlets),
        'unchanged': sum(1 for r in out if r['status'] == 'ok'),
        'removed': len(removed),
        'deactivated_routes': deactivated,
        'errors': errors,
    }
    return {'filename': filename, 'rows': out, 'removed': removed, 'summary': summary,
            '_plan': {'route_names': route_names, 'seen': seen, 'new_outlets': new_outlets}}


def apply_upload(data, filename, user):
    """Replace the whole mapping with the file's, as one new mapping. Refused (nothing
    changes) while any row is in error."""
    chk = check_upload(data, filename)
    if chk['summary']['errors']:
        raise RouteError(f"{chk['summary']['errors']} row(s) have errors — fix them and upload again.",
                         'errors', {'check': {k: v for k, v in chk.items() if k != '_plan'}})
    plan = chk['_plan']
    uid, uname = _who(user)
    now = datetime.utcnow()
    with mysql_manager.get_cursor() as c:
        c.execute("""INSERT INTO delivery_route_mapping (filename, route_count, dealer_count, created_dealers,
                                                        uploaded_by, uploaded_by_name, uploaded_at)
                     VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                  ((filename or '')[:255], chk['summary']['routes'], chk['summary']['dealers'],
                   chk['summary']['new_dealers'], uid, uname, now))
        mapping_id = c.lastrowid

        # Routes: the file's, created or made active; every other route made inactive.
        c.execute('SELECT route_id, name, is_active FROM delivery_route')
        by_key = {r['name'].upper(): r for r in c.fetchall()}
        route_id = {}
        for key, name in plan['route_names'].items():
            r = by_key.get(key)
            if r:
                route_id[key] = r['route_id']
                if not r['is_active']:
                    c.execute('UPDATE delivery_route SET is_active = 1 WHERE route_id = %s', (r['route_id'],))
            else:
                c.execute('INSERT INTO delivery_route (name, is_active, created_by) VALUES (%s, 1, %s)', (name, uid))
                route_id[key] = c.lastrowid
                _log(c, 'create', user, {'route_id': c.lastrowid, 'name': name}, mapping_id=mapping_id)
        for key, r in by_key.items():
            if key not in plan['route_names'] and r['is_active']:
                c.execute('UPDATE delivery_route SET is_active = 0 WHERE route_id = %s', (r['route_id'],))
                _log(c, 'deactivate', user, r, detail='not in the uploaded mapping', mapping_id=mapping_id)

        # New dealers from the Outlet Master.
        created = {}
        for okey, o in plan['new_outlets'].items():
            c.execute("""INSERT INTO dealer (name, gstin, town, created_at, updated_at)
                         VALUES (%s, %s, %s, %s, %s)""",
                      ((o['outlet_name'] or '').strip()[:255], normalize_gstin(o['gstin']),
                       (o['city'] or '')[:100] or None, now, now))
            created[okey] = c.lastrowid
            _log(c, 'new_dealer', user, dealer={'dealer_id': c.lastrowid, 'name': o['outlet_name']},
                 detail=f'from Outlet Master {okey}', mapping_id=mapping_id)

        # The mapping itself: all of it replaced.
        c.execute('DELETE FROM delivery_route_dealer')
        values = []
        for (kind, k), res in plan['seen'].items():
            did = k if kind == 'd' else created[k]
            values.append((route_id[res['route'].upper()], did, uid, now))
        if values:
            c.executemany('INSERT INTO delivery_route_dealer (route_id, dealer_id, added_by, added_at) '
                          'VALUES (%s, %s, %s, %s)', values)
        for res in chk['rows']:
            if res['status'] in ('add', 'move', 'new'):
                did = res['dealer_id'] if res['status'] != 'new' else created[res['outlet_id']]
                _log(c, 'move' if res['status'] == 'move' else 'add', user,
                     {'route_id': route_id[res['route'].upper()], 'name': res['route']},
                     {'dealer_id': did, 'name': res['dealer_name']},
                     detail=f"from {res['from_route']}" if res['status'] == 'move' else 'upload',
                     mapping_id=mapping_id)
        for x in chk['removed']:
            _log(c, 'remove', user, {'name': x['route']}, {'dealer_id': x['dealer_id'], 'name': x['dealer_name']},
                 detail='not in the uploaded mapping', mapping_id=mapping_id)
    logger.info('Route mapping replaced', extra={'mapping_id': mapping_id, 'routes': chk['summary']['routes'],
                                                 'dealers': chk['summary']['dealers'], 'user_id': uid})
    return {'mapping_id': mapping_id, 'summary': chk['summary']}

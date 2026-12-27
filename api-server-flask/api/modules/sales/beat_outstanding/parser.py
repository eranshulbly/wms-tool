# -*- encoding: utf-8 -*-
"""Parsers for the three Beat Outstanding uploads. Pure functions — no database.

  outlets      DMS Outlet Master (.csv/.xlsx)         -> outlet rows (outlet -> beat, city);
               the outlet report with "Outlet Id", "Outlet Name", "Outlet Status", "Beat Id",
               "Beat Name", "City" (and "GST NO") — Inactive outlets are not kept
  beat_plan    DMS User Beat Details (.csv/.xlsx)     -> plan rows (executive x date x beat)
  outstanding  Tally Bills Receivable export (.xlsx)  -> bill rows, plus whose report it is

Every feed replaces what is stored, so a file is checked for its own columns BEFORE
anything is replaced: a beat plan dropped into the Outlet Master slot is refused rather
than wiping every outlet.
"""

import csv
import io
import re
from datetime import date, datetime


class ParseError(Exception):
    pass


FEED_OUTLETS = 'outlets'
FEED_BEAT_PLAN = 'beat_plan'
FEED_OUTSTANDING = 'outstanding'

FEED_LABELS = {
    FEED_OUTLETS: 'Outlet Master',
    FEED_BEAT_PLAN: 'Beat Plan',
    FEED_OUTSTANDING: 'Outstanding Report',
}

# Only the columns read here are required, so an export that gains a column still loads.
OUTLET_COLS = ['Outlet Id', 'Outlet Name', 'Outlet Status', 'Beat Id', 'Beat Name', 'City']
BEAT_PLAN_COLS = ['SEName', 'Date', 'BeatId', 'BeatName']


# ── low-level helpers ────────────────────────────────────────────────────────

def _s(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _int(v):
    try:
        return int(float(_s(v).replace(',', '') or 0))
    except ValueError:
        return 0


def _date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _s(v)
    if not s or s.startswith('0000'):
        return None
    for fmt in ('%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%d-%m-%Y', '%d/%m/%Y', '%d-%b-%y',
                '%d-%b-%Y', '%d.%m.%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def name_key(name):
    """A party/outlet name reduced to what identifies it, so Tally's ledger name and the
    DMS outlet name meet: 'M/S UPKAR  HARDWARE  STORE' and 'M/s Upkar Hardware Store'
    -> 'UPKAR HARDWARE STORE'. Case, the 'M/S' prefix, '&' vs 'AND', punctuation and
    repeated spaces are all ignored, and initials are one word ('V.K.', 'V K' and 'VK'
    -> 'VK'); nothing else is — no fuzzy matching, because a near-miss would hand one
    dealer's dues to another beat's executive."""
    s = _s(name).upper().replace('&', ' AND ')
    s = re.sub(r'^\s*M\s*/\s*S\b\.?', '', s)
    s = re.sub(r'[^A-Z0-9]+', ' ', s)
    words = []
    for w in s.split():
        # a run of single letters is one word of initials
        if len(w) == 1 and words and words[-1][1]:
            words[-1] = (words[-1][0] + w, True)
        else:
            words.append((w, len(w) == 1))
    return ' '.join(w for w, _ in words)


# Cash sales: an outlet or Tally party by this name is a counter sale, not a dealer, so it
# is never handed to a sales executive (Executive Beats, DSR Sale Summary, Dealer Payments)
# whatever beat the Outlet Master puts it on.
CASH_NAMES = frozenset({'CASH', 'CASH SALE', 'CASH SALES'})
WHY_CASH = 'Cash sale: not given to any executive'


def is_cash(name):
    """True for a cash-sale outlet or party ('CASH', 'Cash Sales', ...)."""
    return name_key(name) in CASH_NAMES


def gstin_key(v):
    """A GSTIN as compared: the DMS export's leading quote ("'09AOLPA4280M2ZL"), spaces
    and case dropped. '' when there is none."""
    return re.sub(r'[^0-9A-Z]', '', _s(v).upper())


# Stop-gap until the names are fixed in DMS / Tally: a Tally party's name_key -> the
# name_key of its outlet in the Outlet Master. Used only when the party's own name is no
# outlet's (rules.place_parties, dealer_payments.beats.assign), so once a name is fixed
# the entry is simply unused. Remove an entry when its name is fixed.
OUTLET_ALIASES = {
    'MOHAN HARDWARE': 'MOHAN HARDWARE STORE',                         # outlet 5500, Chandausi
    'ANSHU PLYWOOD STORE': 'ANSHU PLY WOOD STORE',                    # outlet 5299, Bazpur
    'AGGARWAL MATAL AND HARDWARE': 'AGGARWAL MATAL AND HARDWARE STOR',  # outlet 5698, Meerut
    'MAP V HOME INTERIROS': 'MAP V HOME INTERIORS',                   # outlet 6343, Kashipur
}


def _table(data, filename):
    """Header and rows of a single-table export (.csv, or the first sheet of an .xlsx)."""
    name = (filename or '').lower()
    if name.endswith(('.xlsx', '.xlsm')):
        ws = _workbook(data).worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = [_s(h) for h in next(it, [])]
        return header, [dict(zip(header, r)) for r in it if any(c not in (None, '') for c in r)]
    if name.endswith('.csv') or not name:
        text = data.decode('utf-8-sig', errors='replace')
        reader = csv.reader(io.StringIO(text))
        header = [h.strip() for h in next(reader, [])]
        return header, [dict(zip(header, r)) for r in reader if any(c.strip() for c in r)]
    raise ParseError('Upload the report as .csv or .xlsx.')


def _workbook(data, read_only=True):
    from openpyxl import load_workbook
    try:
        return load_workbook(io.BytesIO(data), read_only=read_only, data_only=True)
    except Exception as e:
        raise ParseError(f'Could not read this file as an Excel workbook — {e}')


def _require(header, cols, label):
    missing = [c for c in cols if c not in header]
    if missing:
        raise ParseError(f'Not a {label} — missing column(s): {", ".join(missing)}. '
                         'Nothing was changed.')


# ── DMS feeds ────────────────────────────────────────────────────────────────

def parse_outlets(data, filename):
    """Active outlets go in 'outlets' (what is stored); Inactive ones in 'inactive', only
    to be named in the warnings."""
    header, rows = _table(data, filename)
    _require(header, OUTLET_COLS, FEED_LABELS[FEED_OUTLETS])
    out, inactive, warnings = [], [], []
    for i, r in enumerate(rows, start=2):
        name = _s(r.get('Outlet Name'))
        if not name:
            warnings.append(f'Row {i}: no Outlet Name — skipped')
            continue
        beat_id = _s(r.get('Beat Id'))
        row = {
            'outlet_id': _s(r.get('Outlet Id')),
            'outlet_name': name,
            'name_key': name_key(name),
            'beat_id': '' if beat_id == '0' else beat_id,
            'beat_name': _s(r.get('Beat Name')),
            'city': _s(r.get('City')),
            'distributor': _s(r.get('Warehouse')),
            'gstin': gstin_key(r.get('GST NO')),
            # Its discount class (Special / General Discount, …): Admin → Dealer Discounts
            # reads the dealer's Discount % from it. Absent in older exports: blank.
            'outlet_category': _s(r.get('Outlet Category'))[:64],
        }
        if _s(r.get('Outlet Status')).lower() == 'inactive':
            inactive.append(row)
            continue
        if not row['beat_id']:
            warnings.append(f'Row {i}: {name} is on no beat')
        out.append(row)
    if inactive:
        warnings.append(f'{len(inactive)} Inactive outlet(s) not kept: '
                        + ', '.join(f"{o['outlet_name']} ({o['outlet_id']})" for o in inactive[:20])
                        + (' …' if len(inactive) > 20 else ''))
    return {'outlets': out, 'inactive': inactive}, warnings, {}


def parse_beat_plan(data, filename):
    header, rows = _table(data, filename)
    _require(header, BEAT_PLAN_COLS, FEED_LABELS[FEED_BEAT_PLAN])
    out, warnings = [], []
    for i, r in enumerate(rows, start=2):
        se, beat_id, plan_date = _s(r.get('SEName')), _s(r.get('BeatId')), _date(r.get('Date'))
        if not se or not beat_id or not plan_date:
            warnings.append(f'Row {i}: no SEName, BeatId or Date — skipped')
            continue
        out.append({
            'user_id': _s(r.get('UserID')),
            'se_name': se,
            'plan_date': plan_date,
            'beat_id': beat_id,
            'beat_name': _s(r.get('BeatName')),
            'total_outlets': _int(r.get('Total_Outlets')),
        })
    return {'beat_plan': out}, warnings, {}


# ── Tally Bills Receivable ───────────────────────────────────────────────────
#
# Tally's export is a printed report, not a flat table:
#
#   Ebco Anmol Associates                  <- the distributor whose books these are
#   ...
#   1-Apr-26 to 17-Oct-26                  <- the period; its end is the report date
#   Date | Ref. No. | Party's Name | Pending Amount | Due on | Overdue by days
#        |          | CLASSIC HARDWARE  |          |        |          <- a party
#   12-Sep-26 | 26-27-EB-INV-10 |  | 104929 | 12-Sep-26 | 35          <- its bills
#        |          |                   | 104929   |        |          <- party subtotal
#   ...                                   | 2428314  |                <- grand total
#
# A row is a bill when it carries BOTH a date and a reference number; a party header
# carries a name and neither; subtotals carry neither and no name. Columns are found by
# their header text, so the layout with Opening / Pending / Final Balance columns (some
# companies' Tally prints those) reads too — Final Balance is then the amount. There a
# party header reads 'Name | Division | Town': the whole text is kept as the party's name,
# exactly as Tally prints it, and only the part before the first '|' is matched to the
# Outlet Master. That layout starts 'Group : <group> ... 1-Apr-26 to 6-Nov-26' on one
# row, so the group is taken as whose report it is, and the period is looked for in
# every cell above the header.

def _find_columns(header):
    """{role: index} from Tally's header row, or None if this row is not it."""
    texts = [_s(h).lower() for h in header]

    def col(pred):
        return next((i for i, t in enumerate(texts) if pred(t)), None)

    cols = {
        'date': col(lambda t: t == 'date'),
        'ref': col(lambda t: t.startswith('ref')),
        'party': col(lambda t: t.startswith('party')),
        'amount': col(lambda t: t.startswith('final balance')),
        'due': col(lambda t: t.startswith('due on')),
        'opening': col(lambda t: t.startswith('opening')),
    }
    if cols['amount'] is None:
        cols['amount'] = col(lambda t: t.startswith('pending'))
    if cols['date'] is None or cols['party'] is None or cols['amount'] is None:
        return None
    return cols


def _cell(row, i):
    return row[i] if i is not None and i < len(row) else None


def _signed(cell):
    """A bill's amount — negative for a credit. Tally prints every amount as a positive
    number and keeps the sign in the cell's number format (a literal 'Cr' suffix)."""
    if cell is None or cell.value in (None, ''):
        return None
    try:
        amount = float(cell.value)
    except (TypeError, ValueError):
        return None
    return -amount if 'Cr' in (cell.number_format or '') else amount


def _opening(row, cols):
    if cols.get('opening') is None:
        return None
    v = _signed(_cell(row, cols['opening']))
    return None if v is None else round(v, 2)


_PERIOD = re.compile(r'^\s*(\S+)\s+to\s+(\S+)\s*$', re.I)


def parse_outstanding(data, filename):
    if not (filename or '').lower().endswith(('.xlsx', '.xlsm')):
        raise ParseError('Upload the Tally outstanding report as .xlsx. Nothing was changed.')
    ws = _workbook(data).worksheets[0]

    distributor, report_to, cols = '', None, None
    party, bills, warnings, last_total = None, [], [], None
    for n, row in enumerate(ws.iter_rows(), start=1):
        values = [c.value for c in row]
        if cols is None:
            texts = [_s(v) for v in values if _s(v)]
            if not distributor and texts:
                distributor = texts[0]
                if distributor.rstrip(':').strip().lower() == 'group':
                    distributor = texts[1] if len(texts) > 1 else ''
            for t in texts:
                m = _PERIOD.match(t)
                if m and report_to is None:
                    report_to = _date(m.group(2))
            cols = _find_columns(values)
            continue

        bill_date = _date(_cell(values, cols['date']))
        ref = _s(_cell(values, cols['ref']))
        name = _s(_cell(values, cols['party']))
        if bill_date is None and not ref:
            amount = _signed(_cell(row, cols['amount']))
            if name and amount is None:
                party = name
            elif not name and amount is not None:
                last_total = amount
            continue
        if bill_date is None or not ref or not party:
            warnings.append(f'Row {n}: half a bill (date or reference missing) — skipped')
            continue
        amount = _signed(_cell(row, cols['amount']))
        if amount is None:
            warnings.append(f'Row {n}: bill {ref} has no amount — skipped')
            continue
        bills.append({
            'party_name': party,
            'name_key': name_key(party.split('|')[0]),
            # 'Name | Ebco | Town': the town settles a name on two beats (rules.place_parties)
            'town': party.split('|')[-1].strip() if party.count('|') >= 2 else '',
            'bill_date': bill_date,
            'ref_no': ref,
            'amount': round(amount, 2),
            'opening': _opening(row, cols),
            'due_on': _date(_cell(values, cols['due'])) or bill_date,
        })

    if cols is None:
        raise ParseError("Not a Tally outstanding report — no header row with Date, Party's "
                         'Name and Pending / Final Balance. Nothing was changed.')
    if not bills:
        raise ParseError('No pending bills found in this report. Nothing was changed.')
    total = round(sum(b['amount'] for b in bills), 2)
    if last_total is not None and abs(round(last_total, 2) - total) > 0.01:
        warnings.append(f'Bills add up to {total:,.2f} but the report total is '
                        f'{last_total:,.2f} — check the export')
    return {'bills': bills}, warnings, {'distributor': distributor, 'report_to': report_to,
                                        'total': total}


# ── Executive beats (bulk fill of the table on the Executive Beats page) ─────

# Header names accepted, compared without case or spaces. The DMS beat plan's own names
# are accepted too, so a User Beat Details export can be dropped in as it is.
EXEC_BEAT_USER = ('user', 'sename', 'executive', 'username')
EXEC_BEAT_BEAT = ('beat', 'beatname')


def parse_exec_beats(data, filename):
    """([{se_name, beat_name}], warnings) from a file with a User and a Beat column.
    Nothing is stored here: the rows go back to the page to be checked and saved."""
    header, rows = _table(data, filename)
    norm = {re.sub(r'[\s_]+', '', h).lower(): h for h in header if h}
    user = next((norm[k] for k in EXEC_BEAT_USER if k in norm), None)
    beat = next((norm[k] for k in EXEC_BEAT_BEAT if k in norm), None)
    if not user or not beat:
        raise ParseError('The file needs two columns: User and Beat.')
    out, seen, warnings = [], set(), []
    for i, r in enumerate(rows, start=2):
        se, b = _s(r.get(user)), _s(r.get(beat))
        if not se or not b:
            warnings.append(f'Row {i}: {"no User" if not se else "no Beat"} — skipped')
            continue
        key = (se.casefold(), b.casefold())
        if key in seen:
            continue
        seen.add(key)
        out.append({'se_name': se, 'beat_name': b})
    if not out:
        raise ParseError('No User / Beat rows in this file.')
    return out, warnings


PARSERS = {
    FEED_OUTLETS: parse_outlets,
    FEED_BEAT_PLAN: parse_beat_plan,
    FEED_OUTSTANDING: parse_outstanding,
}


def parse(feed, stream, filename):
    """({table_key: rows}, warnings, meta). Raises ParseError on the wrong file or no rows."""
    if feed not in PARSERS:
        raise ParseError(f'Unknown upload type: {feed}')
    tables, warnings, meta = PARSERS[feed](stream.read(), filename)
    if not any(tables.values()):
        raise ParseError(f'No usable rows in this {FEED_LABELS[feed]}. Nothing was changed.')
    return tables, warnings, meta

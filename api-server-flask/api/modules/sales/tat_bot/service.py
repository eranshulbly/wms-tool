# -*- encoding: utf-8 -*-
"""tat_bot — answers product codes sent in Ebco's WhatsApp group with TAT Check's status.

The WhatsApp side is whatsapp-bridge/ (Node + Baileys), a dumb pipe: it forwards every
text message from the configured group to /api/internal/wa/inbound and sends back
whatever reply this module returns. All decisions are here.

Which messages get a reply — decided by the SKU master, not by how a word looks
  A whole message that is one code, spaces and brackets and all ('ZDWS 3519 ZB',
  '1/5/P35 PB', 'ZDWS 3519 (NP)': 492 codes have them) — compared as the code without its
  spaces, hyphens, slashes, dots and brackets, so 'zdws3519zb' and 'ZDWS-3519-ZB' are it
  too. Otherwise a message of 1 to MAX_CODES words, each 3-40 characters of letters,
  digits and - / . inside, with at least one letter (every Ebco code has one), where every
  word is found in the SKU master's codes: the exact code ('SWLCL-BL', 'hs-45-zw'), the
  same code typed without its punctuation ('HS45ZW'), the start of codes ('cbss',
  'PLBF-EMR', 'ZDWS-3519') or part of a code — all compared without punctuation and
  spaces. Product names are not searched, so chat words never match.
  A word found nowhere makes the message ordinary chat ('ok thanks', 'send ATL'): no
  reply, nothing stored — unless the word looks like a code (a hyphen, slash or dot, or
  a digit and 5+ characters: 'PLBF-9999'), which gets "No product with code ...".

What the reply says (Stock Link's answer, without the bin location)
  Per code: the product's name, its TAT status, its SD % (the scheme file's; 0 when it is
  not there; and, where Dealer Discounts sets another for dealers on a Discount %, that
  too: 'SD: 24% · 44% dealers: 22%') and the quantity in stock, in transit (with
  the expected arrival) and in PO — no bin location, PO numbers, plants or the supplier's
  invoice numbers. A code with no exact product gets close matches
  instead (the same code with the hyphens left out counts as exact), or "not found".
  One to MAX_CHOICES close matches come as a numbered list (a separate message). Someone
  who answers with a number — replying to that list, or as their next message — gets
  that code's normal answer: the bridge forwards the number as if the code had been
  typed. More matches than that: a reply asking for the specific code.

The quantities and status come from sales.tat_check.service — the same functions the TAT
Check page and Stock Link use — so a change to the TAT rules reaches the bot by itself.

Config (api-server-flask/.env):
  WA_BOT_SECRET     shared with the bridge's .env (X-Bot-Secret header)
  WA_BOT_ENABLED    1 to answer; anything else and /inbound answers 503
  WA_BOT_GROUP_JID  the group to answer in ('...@g.us'); `node bridge.js --list-groups`
                    prints the ids of the groups the bot number is in
"""

import json
import logging
import os
import re
from datetime import date, datetime, timedelta

from api.shared.db_manager import mysql_manager

logger = logging.getLogger(__name__)

MAX_CODES = 10
MAX_CHOICES = 12             # longest numbered list of close matches
_CODE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9\-/.]*[A-Za-z0-9])?$')
_STRIP = '.,;:!?()[]{}"\'*_~`'
_IST = timedelta(hours=5, minutes=30)


# ── config ───────────────────────────────────────────────────────────────────

def enabled():
    return os.environ.get('WA_BOT_ENABLED', '').strip().lower() in ('1', 'true', 'yes', 'on')


def secret():
    return os.environ.get('WA_BOT_SECRET', '').strip()


def group_jid():
    return os.environ.get('WA_BOT_GROUP_JID', '').strip() or None


def _set_state(k, v):
    mysql_manager.execute_query(
        """INSERT INTO tat_bot_state (k, v, updated_at) VALUES (%s, %s, %s)
           ON DUPLICATE KEY UPDATE v = VALUES(v), updated_at = VALUES(updated_at)""",
        (k, v, datetime.utcnow()), fetch=False)


def record_tick(status, bot_jid=None, groups=None):
    """The bridge's heartbeat. Returns the group to answer in and whether to answer."""
    _set_state('bridge_status', str(status or '')[:32])
    _set_state('bot_jid', str(bot_jid or '')[:128])
    if isinstance(groups, list):
        _set_state('groups', json.dumps(
            [{'jid': str(g.get('jid', ''))[:128], 'name': str(g.get('name', ''))[:128]}
             for g in groups if isinstance(g, dict)][:200]))
    return {'group_jid': group_jid(), 'enabled': enabled()}


# ── which messages are product codes ─────────────────────────────────────────

def codes_in(text):
    """The words of a message that could be product codes, or [] when it cannot be a code
    query. Whether they are codes is the SKU master's to say (answer())."""
    words = [w.strip(_STRIP) for w in re.split(r'[\s,;]+', text or '')]
    words = [w for w in words if w]
    if not words or len(words) > MAX_CODES:
        return []
    out = []
    for w in words:
        if not (3 <= len(w) <= 40 and _CODE.match(w) and re.search(r'[A-Za-z]', w)):
            return []            # one ordinary word makes the whole message ordinary chat
        if w.upper() not in (c.upper() for c in out):
            out.append(w)
    return out


def _code_shaped(word):
    """Looks like a code even though no code matches it: a mistyped code is told 'not
    found' rather than ignored ('PLBF-9999', 'HS45ZZ'; not '10am' or 'send')."""
    return bool(re.search(r'[-/.]', word) or (re.search(r'\d', word) and len(word) >= 5))


# ── TAT Check ────────────────────────────────────────────────────────────────

def _tat():
    from api.modules.sales.tat_check import service as tat
    return tat


def _norm(code):
    """A code as compared: letters and digits only ('ZDWS 3519 (NP)' -> 'ZDWS3519NP')."""
    return re.sub(r'[^A-Z0-9]', '', (code or '').upper())


_CODES = {}                  # {master_id: [(code, normalised code)]}, by code


def _master_codes(company_id):
    """Every code of the SKU master in use, with its normalised form (read once per master:
    a new master upload is a new master_id)."""
    master_id = _tat()._master_id(company_id)
    if master_id not in _CODES:
        rows = mysql_manager.execute_query(
            'SELECT sku_code FROM dms_sku_master_item WHERE master_id = %s ORDER BY sku_code', (master_id,)) or []
        _CODES.clear()
        _CODES[master_id] = [(r['sku_code'], _norm(r['sku_code'])) for r in rows if r['sku_code']]
    return _CODES[master_id]


def resolve(company_id, code):
    """(exact code or None, [close matches], how many close matches in all) for one
    asked-for code, from the SKU master's codes (never product names), first that answers:
    the code itself (any case); the same code without its spaces/punctuation ('HS45ZW',
    'zdws3519zb'); codes starting with it ('cbss', 'PLBF-EMR', 'ZDWS-3519'); codes
    containing it."""
    codes = _master_codes(company_id)
    up, n = ' '.join(code.split()).upper(), _norm(code)
    hit = next((c for c, _ in codes if c.upper() == up), None)
    if hit:
        return hit, [], 0
    if not n:
        return None, [], 0
    same = [c for c, k in codes if k == n]
    if len(same) == 1:
        return same[0], [], 0
    if same:
        return None, same[:MAX_CHOICES], len(same)
    close = [c for c, k in codes if k.startswith(n)] or [c for c, k in codes if n in k]
    return None, close[:MAX_CHOICES], len(close)


def whole_code(company_id, text):
    """The message as one code when it has a space in it and is a code ('ZDWS 3519 ZB', a
    numbered list's pick sent back) or the start of codes ('ZDWS 3532', 'ZDWS 35': answered
    with the list of them, as 'ZDWS3532' is), else None — word by word would read it as
    several (and '3532', no letter, as chat). Only codes STARTING with it count here, so
    chat such as 'ok 35' is not read as a code."""
    t = ' '.join((text or '').split()).strip(_STRIP)
    if not (3 <= len(t) <= 60) or ' ' not in t or not re.search(r'[A-Za-z]', t):
        return None
    hit, _close, _total = resolve(company_id, t)
    if hit:
        return hit
    n = _norm(t)
    return t if n and any(k.startswith(n) for _c, k in _master_codes(company_id)) else None


def _q(v):
    v = float(v or 0)
    return f'{v:,.0f}' if v == int(v) else f'{v:,.2f}'.rstrip('0').rstrip('.')


def _day(v):
    if not v:
        return ''
    if isinstance(v, str):
        try:
            v = date.fromisoformat(v[:10])
        except ValueError:
            return v
    return f'{v.day} {v:%b}'


def _when(iso_utc):
    """'15 Dec, 1:01 pm' in India time, from TAT Check's ISO UTC 'uploaded_on'."""
    try:
        t = datetime.fromisoformat(str(iso_utc).rstrip('Z')) + _IST
    except (TypeError, ValueError):
        return ''
    return f"{t.day} {t:%b}, {t.strftime('%I').lstrip('0')}:{t:%M} {t.strftime('%p').lower()}"


def _sd_line(sd, rules):
    """'SD: *24%*', plus the SD % for dealers on a Discount % where it differs
    ('SD: *24%* · 44% dealers: *22%*')."""
    base = float(sd) if sd is not None else 0.0              # not in the scheme file: 0
    line = f'SD: *{_q(base)}%*'
    for disc, pct in sorted((rules or {}).items(), reverse=True):
        if abs(float(pct) - base) > 0.005:
            line += f' · {_q(disc)}% dealers: *{_q(pct)}%*'
    return line


def _block(r, rules=None):
    lines = [f"*{r['sku_code']}*" + (f" — {r['sku_name']}" if r.get('sku_name') else '')]
    eta = _day(r.get('eta'))
    lines.append(f"Status: *{r['status']}*" + (f' (expected {eta})' if eta and r['status'] == 'In transit' else ''))
    lines.append(_sd_line(r.get('sd_pct'), rules))
    for b in r.get('buckets') or []:
        text = f"{b['label']}: {_q(b['qty'])}"
        if b['key'] == 'transit' and float(b['qty'] or 0) > 0 and b.get('eta'):
            first, last = _day(b.get('eta')), _day(b.get('eta_last'))
            text += f' — expected {first}' + (f' to {last}' if last and last != first else '')
        lines.append(text)
    return '\n'.join(lines)


def _choice(code, close):
    """A numbered list of close matches; the bridge maps a number answered to its code."""
    lines = ['*Select a number:*']
    lines += [f'{i}. {c}' for i, c in enumerate(close, 1)]
    return {'text': '\n'.join(lines), 'options': list(close)}


def _too_many(code, close, total):
    """More matches than a list holds: ask for the specific code."""
    code = code.upper()
    # A code with a space would be read as two words if sent back: pick one without.
    example = next((c for c in close if not re.search(r'\s', c)), close[0])
    # A longer start to send for a list, e.g. CBSS -> CBSS-30 (from CBSS-3012-ZW).
    hint = example[:len(code) + 3]
    text = (f'*{code}* matches {total} products. Please send the specific code, '
            f'for example *{example}*.')
    if len(hint) > len(code) and hint != example and not re.search(r'\s', hint):
        text += f'\nOr send more of it, like *{hint}*, to choose from a list.'
    return text


def _sd_by_discount(company_id, codes):
    """{CODE: {Discount %: SD %}} from Dealer Discounts' SD % by Discount %; {} if unreadable."""
    if not codes:
        return {}
    try:
        from api.modules.sales.dealer_discounts import service as dd
        return dd.sd_by_discount(company_id, codes)
    except Exception:
        logger.warning('tat_bot: SD %% by Discount %% not read', exc_info=True)
        return {}


def answer(company_id, codes):
    """(reply text, choices) for these codes: one text block per code in the order asked,
    and a numbered list [{text, options}] for each unknown code with close matches."""
    tat = _tat()
    resolved = [(code, *resolve(company_id, code)) for code in codes]
    # A word no code matches, and that does not look like a code, makes it chat: no reply.
    if any(not hit and not close and not _code_shaped(code) for code, hit, close, _t in resolved):
        return '', []
    exact = []
    for _, hit, _close, _total in resolved:
        if hit and hit not in exact:
            exact.append(hit)
    names = {}
    for c in exact:
        names.update(tat._matching_codes(company_id, c))
    results = ({r['sku_code']: r for r in tat.summaries(company_id, {c: names.get(c, '') for c in exact})}
               if exact else {})

    by_disc = _sd_by_discount(company_id, exact)

    blocks, choices, shown = [], [], set()
    for code, hit, close, total in resolved:
        if not hit:
            if total > MAX_CHOICES:
                blocks.append(_too_many(code, close, total))
                continue
            if close:
                choices.append(_choice(code, close))
                continue
            blocks.append(f'No product with code *{code.upper()}*.')
        elif hit not in shown and hit in results:
            shown.add(hit)
            blocks.append(_block(results[hit], by_disc.get(hit.upper())))
    if shown:
        inv = next((s for s in tat.sources(company_id) if s['key'] == 'inventory'), None)
        when = _when(((inv or {}).get('last_upload') or {}).get('uploaded_on'))
        if when:
            blocks.append(f'_Stock as of {when}_')
    return '\n\n'.join(blocks), choices


# ── a group message ──────────────────────────────────────────────────────────

# tat_bot_query.reply holds the text; a reply that also has numbered lists is stored as
# JSON {"text": ..., "choices": [...]} instead, so a re-forwarded message gets the same lists.
def _store(text, choices):
    return json.dumps({'text': text, 'choices': choices}, ensure_ascii=False) if choices else text


def _load(stored):
    if stored and stored.startswith('{"text"'):
        try:
            d = json.loads(stored)
            return d.get('text') or '', d.get('choices') or []
        except ValueError:
            pass
    return stored or '', []


def _reply(text, choices):
    return ({'action': 'reply', 'text': text, 'choices': choices} if (text or choices)
            else {'action': 'none'})


def _prior(wa_message_id):
    rows = mysql_manager.execute_query(
        'SELECT reply FROM tat_bot_query WHERE wa_message_id = %s', (wa_message_id,))
    return rows[0]['reply'] if rows else None


def handle_inbound(msg):
    """{action: 'reply', text, choices} for a code query from the configured group, else
    {action: 'none'}. text may be '' when the whole answer is numbered lists. Answering the same
    WhatsApp message twice gives the same reply."""
    configured = group_jid()
    if not configured or msg.get('group_jid') != configured:
        return {'action': 'none'}
    text = (msg.get('text') or '').strip()
    codes = codes_in(text)
    try:
        whole = whole_code(_tat().ebco_company_id(), text)
    except Exception:
        logger.warning('tat_bot: whole-message code not checked', exc_info=True)
        whole = None
    if whole:
        codes = [whole]
    if not codes:
        return {'action': 'none'}
    wa_id = (msg.get('wa_message_id') or '').strip()
    if wa_id:
        prior = _prior(wa_id)
        if prior is not None:
            return _reply(*_load(prior))

    tat = _tat()
    try:
        reply, choices = answer(tat.ebco_company_id(), codes)
    except tat.TatCheckError as e:
        reply, choices = f'Stock information is not available right now ({e}).', []
    if wa_id and (reply or choices):          # a word that starts no code was chat: not stored
        mysql_manager.execute_query(
            """INSERT IGNORE INTO tat_bot_query
                   (wa_message_id, group_jid, sender_pn, sender_name, text, codes, reply, asked_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (wa_id[:128], (msg.get('group_jid') or '')[:128], (msg.get('sender_pn') or '')[:64],
             (msg.get('sender_name') or '')[:128], text[:500], ', '.join(codes)[:255],
             _store(reply, choices), datetime.utcnow()), fetch=False)
    return _reply(reply, choices)

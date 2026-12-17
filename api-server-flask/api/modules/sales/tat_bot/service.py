# -*- encoding: utf-8 -*-
"""tat_bot — answers product codes sent in Ebco's WhatsApp group with TAT Check's status.

The WhatsApp side is whatsapp-bridge/ (Node + Baileys), a dumb pipe: it forwards every
text message from the configured group to /api/internal/wa/inbound and sends back
whatever reply this module returns. All decisions are here.

Which messages get a reply
  Only a message made entirely of product-code-like words: 1 to MAX_CODES words, each
  letters AND digits (hyphens, slashes and dots allowed inside), 3-40 characters —
  'HS-45-ZW', 'hs-45-zw', 'PLC-08-SC-AT HGR6-ZW'. Ordinary chat ('ok thanks', 'call me
  at 5') never matches, and nothing about it is stored.
  One exception: a message that is a single word with no digits ('cbss', 'PLBF-EMR') is
  the start of a code when some product code starts with it; otherwise it is chat and
  gets no reply.

What the reply says (Stock Link's answer, without the bin location)
  Per code: the product's name, its TAT status, its SD % (the scheme file's) and the quantity in stock, in transit (with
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
import os
import re
from datetime import date, datetime, timedelta

from api.shared.db_manager import mysql_manager

MAX_CODES = 5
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

def _no_digits(code):
    """A word with letters but no digits ('cbss', 'PLBF-EMR'): only ever the start of a code."""
    return not re.search(r'\d', code)


def codes_in(text):
    """The product codes a message asks about, or [] when it is not a code query."""
    words = [w.strip(_STRIP) for w in re.split(r'[\s,;]+', text or '')]
    words = [w for w in words if w]
    if not words or len(words) > MAX_CODES:
        return []
    w = words[0]
    if len(words) == 1 and 3 <= len(w) <= 40 and _CODE.match(w) and _no_digits(w):
        return words             # the start of a code ('cbss', 'PLBF-EMR'); resolve() decides
    out = []
    for w in words:
        if not (3 <= len(w) <= 40 and _CODE.match(w)
                and re.search(r'[A-Za-z]', w) and re.search(r'\d', w)):
            return []            # one ordinary word makes the whole message ordinary chat
        if w.upper() not in (c.upper() for c in out):
            out.append(w)
    return out


# ── TAT Check ────────────────────────────────────────────────────────────────

def _tat():
    from api.modules.sales.tat_check import service as tat
    return tat


def _norm(code):
    return re.sub(r'[^A-Z0-9]', '', (code or '').upper())


def _starting_with(company_id, prefix):
    """(codes starting with `prefix`, up to a list's worth; how many there are in all)."""
    tat = _tat()
    # _CODE allows only letters, digits, - / . : no LIKE wildcards to escape.
    args = (tat._master_id(company_id), prefix.upper() + '%')
    total = (mysql_manager.execute_query(
        'SELECT COUNT(*) AS n FROM dms_sku_master_item WHERE master_id = %s AND UPPER(sku_code) LIKE %s',
        args) or [{'n': 0}])[0]['n']
    rows = mysql_manager.execute_query(
        f"""SELECT sku_code FROM dms_sku_master_item
             WHERE master_id = %s AND UPPER(sku_code) LIKE %s
             ORDER BY sku_code LIMIT {MAX_CHOICES}""", args) or []
    return [r['sku_code'] for r in rows], int(total or 0)


def resolve(company_id, code):
    """(exact code or None, [close matches], how many close matches in all) for one
    asked-for code, from the SKU master. A word with no digits ('cbss', 'PLBF-EMR') is
    matched only against the start of codes, never against product names."""
    if _no_digits(code):
        close, total = _starting_with(company_id, code)
        return None, close, total
    tat = _tat()
    found = tat._matching_codes(company_id, code)          # exact, else partial matches
    exact = next((c for c in found if c.upper() == code.upper()), None)
    if exact:
        return exact, [], 0
    # The same code typed without its hyphens/slashes ('HS45ZW') is that product.
    rows = mysql_manager.execute_query(
        """SELECT sku_code FROM dms_sku_master_item
            WHERE master_id = %s
              AND REPLACE(REPLACE(REPLACE(UPPER(sku_code), '-', ''), '/', ''), '.', '') = %s
            LIMIT 2""", (tat._master_id(company_id), _norm(code))) or []
    if len(rows) == 1:
        return rows[0]['sku_code'], [], 0
    close = [r['sku_code'] for r in rows] or list(found)
    total = len(close)
    if total > MAX_CHOICES:
        # TAT Check's search stops at its own limit; count the same matches in full.
        like = f'%{code}%'
        total = int((mysql_manager.execute_query(
            """SELECT COUNT(*) AS n FROM dms_sku_master_item
                WHERE master_id = %s AND (sku_code LIKE %s OR description LIKE %s)""",
            (tat._master_id(company_id), like, like)) or [{'n': total}])[0]['n'] or total)
    return None, close[:MAX_CHOICES], total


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


def _block(r):
    lines = [f"*{r['sku_code']}*" + (f" — {r['sku_name']}" if r.get('sku_name') else '')]
    eta = _day(r.get('eta'))
    lines.append(f"Status: *{r['status']}*" + (f' (expected {eta})' if eta and r['status'] == 'In transit' else ''))
    sd = r.get('sd_pct')
    lines.append(f'SD: *{_q(sd)}%*' if sd is not None else 'SD: not in the scheme file')
    for b in r.get('buckets') or []:
        text = f"{b['label']}: {_q(b['qty'])}"
        if b['key'] == 'transit' and float(b['qty'] or 0) > 0 and b.get('eta'):
            first, last = _day(b.get('eta')), _day(b.get('eta_last'))
            text += f' — expected {first}' + (f' to {last}' if last and last != first else '')
        lines.append(text)
    return '\n'.join(lines)


def _choice(code, close):
    """A numbered list of close matches; the bridge maps a number answered to its code."""
    lines = [f'No product with code *{code.upper()}*. Which one did you mean?']
    lines += [f'{i}. {c}' for i, c in enumerate(close, 1)]
    lines.append('_Reply with the number._')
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


def answer(company_id, codes):
    """(reply text, choices) for these codes: one text block per code in the order asked,
    and a numbered list [{text, options}] for each unknown code with close matches."""
    tat = _tat()
    resolved = [(code, *resolve(company_id, code)) for code in codes]
    exact = []
    for _, hit, _close, _total in resolved:
        if hit and hit not in exact:
            exact.append(hit)
    names = {}
    for c in exact:
        names.update(tat._matching_codes(company_id, c))
    results = ({r['sku_code']: r for r in tat.summaries(company_id, {c: names.get(c, '') for c in exact})}
               if exact else {})

    blocks, choices, shown = [], [], set()
    for code, hit, close, total in resolved:
        if not hit:
            # A short word with no hyphen that matches nothing ('10am', '2nd') was chat,
            # not a code: no "not found" for it. Nor for a word without digits that starts no code.
            if not close and (_no_digits(code) or (len(code) < 5 and not re.search(r'[-/.]', code))):
                continue
            if total > MAX_CHOICES:
                blocks.append(_too_many(code, close, total))
                continue
            if close:
                choices.append(_choice(code, close))
                continue
            blocks.append(f'No product with code *{code.upper()}*.')
        elif hit not in shown and hit in results:
            shown.add(hit)
            blocks.append(_block(results[hit]))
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

# -*- encoding: utf-8 -*-
"""
convertor_bot — service layer.

Design (docs/WHATSAPP_PART_CONVERTOR_BOT.md):
  * Posting is DERIVED FROM ORDER STATE on every /next poll — nothing is queued by
    events, so a missed event or a bridge outage can never lose a post.
  * Inbound files are matched to an order, checked, and applied through the same
    order/part_convertor.apply_part_convertor() the web upload uses.
  * All timestamps written by this module are UTC (utcnow()). Note submitted_orders
    .submitted_at is IST (now_local()), so WA_BOT_START_AT is IST too.
"""

import base64
import json
import os
import re
from datetime import datetime, timedelta

from api.shared.db_manager import mysql_manager
from api.shared.logging import get_logger

logger = get_logger(__name__)

AWAITING_STAGES = ('submitted', 're_submitted')
CLAIM_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 5
BACKOFF_MIN = [1, 2, 5, 10, 30]          # minutes before retry N of a failed post
HEARTBEAT_STALE = timedelta(minutes=2)
MAX_XLSX_BYTES = 5 * 1024 * 1024
CAPTION_MAX = 900
IMAGE_MIMES = {'image/jpeg', 'image/jpg', 'image/png'}   # anything else goes as a document
XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

ORD_RE = re.compile(r'\bORD[\s\-_#:.]*0*(\d{1,9})\b', re.IGNORECASE)


# --------------------------------------------------------------------------- #
# Config / state                                                              #
# --------------------------------------------------------------------------- #

def enabled():
    return os.environ.get('WA_BOT_ENABLED', '').strip().lower() in ('1', 'true', 'yes', 'on')


def secret():
    return os.environ.get('WA_BOT_SECRET', '').strip()


def start_at():
    """Only orders submitted at/after this (IST, like submitted_at) are posted, so the
    go-live backlog is not flooded into the group. Unset -> nothing is posted (fail safe)."""
    raw = os.environ.get('WA_BOT_START_AT', '').strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        logger.error("WA_BOT_START_AT=%r is not an ISO datetime; posting is paused", raw)
        return None


def get_state(key, default=None):
    rows = mysql_manager.execute_query(
        "SELECT state_value FROM wa_bot_state WHERE state_key = %s", (key,))
    return rows[0]['state_value'] if rows else default


def set_state(key, value):
    mysql_manager.execute_query(
        """INSERT INTO wa_bot_state (state_key, state_value, updated_at) VALUES (%s, %s, %s)
           ON DUPLICATE KEY UPDATE state_value = VALUES(state_value),
                                   updated_at = VALUES(updated_at)""",
        (key, value, datetime.utcnow()), fetch=False)


def configured_group():
    return get_state('group_jid') or None


def _utc_iso(dt):
    """Naive UTC datetime -> ISO string with Z so browsers convert it to local time."""
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ') if dt else None


# --------------------------------------------------------------------------- #
# Identity helpers                                                            #
# --------------------------------------------------------------------------- #

def normalise_phone(raw, default_cc='91'):
    """'+91 98123-45678' / '098123 45678' / '9812345678' -> '919812345678'. None if empty."""
    digits = re.sub(r'\D', '', str(raw or ''))
    if not digits:
        return None
    if len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) == 10:
        digits = default_cc + digits
    return digits


def jid_to_wa_id(jid):
    """WhatsApp JID -> our wa_id. '919812345678:3@s.whatsapp.net' -> '919812345678';
    '12345678901234@lid' -> 'lid:12345678901234'. None for anything else."""
    if not jid:
        return None
    jid = str(jid)
    user, _, server = jid.partition('@')
    user = user.split(':')[0]
    if not user:
        return None
    if server == 'lid':
        return f"lid:{user}"
    if server in ('s.whatsapp.net', 'c.us', ''):
        return normalise_phone(user)
    return None


# Any member of the configured group may send a part-convertor file (decided 2026-12-07:
# group membership IS the access control; there is no allowlist). Senders are therefore
# not WMS users — they are identified by their WhatsApp number / LID, and shown by their
# WhatsApp display name.

def sender_ids(*jids):
    """Every identity a sender is known by (phone digits and/or 'lid:<n>')."""
    return {w for w in (jid_to_wa_id(j) for j in jids) if w}


def display_sender(name, pn_jid=None, jid=None):
    """'Ravi (+919812345678)' / 'Ravi' / '+919812345678' — for history and replies."""
    phone = next((w for w in (jid_to_wa_id(pn_jid), jid_to_wa_id(jid))
                  if w and not w.startswith('lid:')), None)
    name = (name or '').strip()
    if name and phone:
        return f"{name} (+{phone})"
    return name or (f"+{phone}" if phone else 'a group member')


def last_whatsapp_conversion(order_id):
    """The latest WhatsApp file that converted this order, or None."""
    rows = mysql_manager.execute_query(
        """SELECT sender_jid, sender_pn, sender_name, received_at FROM wa_inbound
            WHERE submitted_order_id = %s AND outcome = 'applied'
            ORDER BY wa_inbound_id DESC LIMIT 1""", (order_id,))
    return rows[0] if rows else None


# --------------------------------------------------------------------------- #
# Outbound: what to post                                                      #
# --------------------------------------------------------------------------- #

def _pending_orders():
    """Orders that are candidates for a post, with their current post_key parts."""
    since = start_at()
    if since is None:
        return []
    ph = ",".join(["%s"] * len(AWAITING_STAGES))
    return mysql_manager.execute_query(
        f"""SELECT so.submitted_order_id AS order_id, so.order_number, so.dms_status,
                   so.reject_note, so.notes, so.submitted_at,
                   d.name AS dealer_name, w.name AS warehouse_name,
                   (SELECT MAX(a.attachment_id) FROM submitted_order_attachments a
                     WHERE a.submitted_order_id = so.submitted_order_id) AS attachment_id,
                   (SELECT COALESCE(MAX(h.id), 0) FROM submitted_order_status_history h
                     WHERE h.submitted_order_id = so.submitted_order_id
                       AND h.status = 're_submitted') AS reject_id
              FROM submitted_orders so
              LEFT JOIN dealer d    ON d.dealer_id    = so.dealer_id
              LEFT JOIN warehouse w ON w.warehouse_id = so.warehouse_id
             WHERE so.dms_status IN ({ph}) AND so.submitted_at >= %s
             ORDER BY so.submitted_at, so.submitted_order_id""",
        tuple(AWAITING_STAGES) + (since,)) or []


def _posts_for(order_ids):
    if not order_ids:
        return {}
    ph = ",".join(["%s"] * len(order_ids))
    rows = mysql_manager.execute_query(
        f"""SELECT * FROM wa_posts WHERE submitted_order_id IN ({ph}) ORDER BY wa_post_id""",
        tuple(order_ids)) or []
    out = {}
    for r in rows:
        out.setdefault(r['submitted_order_id'], []).append(r)
    return out


def _post_is_due(row, now):
    """Whether an existing wa_posts row for the CURRENT key should be (re)claimed."""
    if row['status'] == 'sent':
        return False
    if row['status'] == 'claimed':
        expired = row['claimed_at'] is None or now - row['claimed_at'] > CLAIM_TTL
        return expired and (row['attempts'] or 0) < MAX_ATTEMPTS
    if row['status'] == 'failed':
        if (row['attempts'] or 0) >= MAX_ATTEMPTS:
            return False
        return row['next_attempt_at'] is None or row['next_attempt_at'] <= now
    return False


def _kind(order, previous_sent):
    """'new' | 'photo_updated' | 'resubmit' — compared with the last post that went out."""
    if previous_sent is None:
        return 'resubmit' if order['reject_id'] else 'new'
    prev_reject = int(previous_sent['post_key'].split(':')[1])
    if order['reject_id'] and order['reject_id'] != prev_reject:
        return 'resubmit'
    return 'photo_updated'


def build_caption(order, kind):
    lines = []
    if kind == 'resubmit':
        lines.append(f"🔁 REJECTED: {order.get('reject_note') or '(no note)'}")
    elif kind == 'photo_updated':
        lines.append("📸 UPDATED photo")
    lines.append(f"*{order['order_number']}*")
    if order.get('dealer_name'):
        lines.append(f"Dealer: {order['dealer_name']}")
    if order.get('warehouse_name'):
        lines.append(f"Warehouse: {order['warehouse_name']}")
    if order.get('notes'):
        lines.append(f"Notes: {order['notes']}")
    # No "reply to this message": the filled file is matched by its file name.
    footer = "Fill this Excel and send it back in the group (keep the file name)."
    body = "\n".join(lines)
    room = CAPTION_MAX - len(footer) - 2
    if len(body) > room:
        body = body[:room - 1] + "…"
    return f"{body}\n\n{footer}"


def claim_next():
    """Claim the next due post (oldest order first) and return the payload the bridge
    sends, or None. One at a time: the bridge paces sends anyway, and photos can be MBs."""
    group = configured_group()
    if not group:
        return None
    now = datetime.utcnow()
    orders = [o for o in _pending_orders() if o['attachment_id']]
    if not orders:
        return None
    posts = _posts_for([o['order_id'] for o in orders])

    for o in orders:
        key = f"{o['attachment_id']}:{o['reject_id']}"
        rows = posts.get(o['order_id'], [])
        current = next((r for r in rows if r['post_key'] == key), None)
        if current is not None and not _post_is_due(current, now):
            # Claimed over and over with no ack: the bridge keeps dying mid-send. Surface
            # it as failed (admin can retry) instead of leaving it 'claimed' forever.
            if (current['status'] == 'claimed' and (current['attempts'] or 0) >= MAX_ATTEMPTS
                    and current['claimed_at'] and now - current['claimed_at'] > CLAIM_TTL):
                record_ack(current['wa_post_id'], error='no acknowledgement from the bridge')
            continue
        previous_sent = None
        for r in rows:
            if r['status'] == 'sent' and r['post_key'] != key:
                previous_sent = r          # rows are in id order: keeps the latest
        kind = _kind(o, previous_sent)

        with mysql_manager.get_cursor() as cursor:
            # A newer photo / rejection supersedes posts of older rounds that never went
            # out, so they stop counting as failures and can't be retried pointlessly.
            cursor.execute(
                """UPDATE wa_posts SET status = 'superseded', updated_at = %s
                    WHERE submitted_order_id = %s AND post_key <> %s
                      AND status IN ('claimed', 'failed')""",
                (now, o['order_id'], key))
            cursor.execute(
                """INSERT INTO wa_posts (submitted_order_id, post_key, kind, status, attempts,
                                         group_jid, claimed_at, created_at, updated_at)
                   VALUES (%s, %s, %s, 'claimed', 1, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE status = 'claimed', attempts = attempts + 1,
                                           group_jid = VALUES(group_jid),
                                           claimed_at = VALUES(claimed_at),
                                           updated_at = VALUES(updated_at)""",
                (o['order_id'], key, kind, group, now, now, now))
            cursor.execute(
                "SELECT wa_post_id FROM wa_posts WHERE submitted_order_id = %s AND post_key = %s",
                (o['order_id'], key))
            post_id = cursor.fetchone()['wa_post_id']

        att = mysql_manager.execute_query(
            "SELECT file_path, mime_type FROM submitted_order_attachments WHERE attachment_id = %s",
            (o['attachment_id'],))
        from api.shared import media
        data = media.read_bytes(att[0]['file_path']) if att else None
        if data is None:
            record_ack(post_id, error='order photo file is missing on the server')
            continue

        # The post is an Excel: fill-in columns plus the order photo (template.py). The
        # group sends the same file back and it is matched by the ORD number in its name.
        from api.modules.fulfillment.convertor_bot import template
        note = None
        if kind == 'resubmit':
            note = f"REJECTED: {o.get('reject_note') or '(no note)'}"
        try:
            xlsx, embedded = template.build_template(
                o['order_number'], o.get('dealer_name'), data, note=note)
        except Exception as e:  # noqa: BLE001
            logger.exception("wa bot: could not build the Excel for %s", o['order_number'])
            record_ack(post_id, error=f"could not build the Excel: {e}")
            continue

        payload = {
            'post_id': post_id,
            'order_id': o['order_id'],
            'order_number': o['order_number'],
            'kind': kind,
            'group_jid': group,
            'caption': build_caption(o, kind),
            'send_as': 'document',
            'mime_type': template.XLSX_MIME,
            'file_name': template.file_name_for(o['order_number'], o.get('dealer_name')),
            # Field name kept from when the post was the bare photo: it is "the file to send".
            'photo_b64': base64.b64encode(xlsx).decode('ascii'),
            'attachments': [],
        }
        if not embedded:
            # A photo Pillow cannot decode (HEIC) rides along as its own file instead.
            mime = (att[0]['mime_type'] or 'image/jpeg').lower()
            ext = os.path.splitext(att[0]['file_path'])[1] or '.jpg'
            payload['attachments'].append({
                'send_as': 'image' if mime in IMAGE_MIMES else 'document',
                'mime_type': mime,
                'file_name': f"{o['order_number']}{ext}",
                'b64': base64.b64encode(data).decode('ascii'),
            })
        return payload
    return None


def record_ack(post_id, wa_message_id=None, error=None):
    now = datetime.utcnow()
    if wa_message_id:
        mysql_manager.execute_query(
            """UPDATE wa_posts SET status = 'sent', wa_message_id = %s, sent_at = %s,
                                   error = NULL, updated_at = %s
               WHERE wa_post_id = %s""",
            (wa_message_id, now, now, post_id), fetch=False)
        return
    row = mysql_manager.execute_query(
        "SELECT attempts FROM wa_posts WHERE wa_post_id = %s", (post_id,))
    attempts = row[0]['attempts'] if row else 1
    wait = BACKOFF_MIN[min(max(attempts, 1), len(BACKOFF_MIN)) - 1]
    mysql_manager.execute_query(
        """UPDATE wa_posts SET status = 'failed', error = %s, next_attempt_at = %s,
                               updated_at = %s
           WHERE wa_post_id = %s""",
        ((error or 'unknown error')[:2000], now + timedelta(minutes=wait), now, post_id),
        fetch=False)


def retry_post(post_id):
    """Admin: give a failed post a fresh set of attempts."""
    mysql_manager.execute_query(
        """UPDATE wa_posts SET status = 'failed', attempts = 0, next_attempt_at = NULL
           WHERE wa_post_id = %s AND status = 'failed'""", (post_id,), fetch=False)


# --------------------------------------------------------------------------- #
# Inbound: a document in the group                                            #
# --------------------------------------------------------------------------- #

def _reply(text):
    return {'action': 'reply', 'text': text}


REACT_OK = {'action': 'react', 'emoji': '✅'}
NONE = {'action': 'none'}


def _order_by_number(n):
    rows = mysql_manager.execute_query(
        "SELECT submitted_order_id, order_number FROM submitted_orders WHERE order_number = %s",
        (f"ORD-{int(n):06d}",))
    return rows[0] if rows else None


def _ord_numbers(text):
    return {int(m) for m in ORD_RE.findall(text or '')}


def resolve_order(quoted_message_id, quoted_from_bot, quoted_caption, caption, file_name):
    """-> (order_row | None, problem | None). problem in ('no_match', 'ambiguous').

    The FILE NAME decides first: the bot posts "ORD-000423 - Dealer.xlsx" and the group
    sends that same file back, so nobody has to reply to a particular message. The older
    signals (quoted post, caption) remain as fallbacks for a renamed or hand-made file.
    """
    # 0. ORD number in the file name.
    nums = _ord_numbers(file_name)
    if len(nums) > 1:
        return None, 'ambiguous'
    if len(nums) == 1:
        row = _order_by_number(nums.pop())
        return (row, None) if row else (None, 'no_match')
    # 1. A reply to one of our posts (any round of the order).
    if quoted_message_id:
        rows = mysql_manager.execute_query(
            """SELECT so.submitted_order_id, so.order_number FROM wa_posts p
                 JOIN submitted_orders so ON so.submitted_order_id = p.submitted_order_id
                WHERE p.wa_message_id = %s LIMIT 1""", (quoted_message_id,))
        if rows:
            return rows[0], None
    # 2. A reply to a bot message we have no record of (ack lost): its caption has the number.
    if quoted_from_bot:
        nums = _ord_numbers(quoted_caption)
        if len(nums) == 1:
            row = _order_by_number(nums.pop())
            if row:
                return row, None
    # 3. ORD number in the file's caption.
    nums = _ord_numbers(caption)
    if len(nums) > 1:
        return None, 'ambiguous'
    if len(nums) == 1:
        row = _order_by_number(nums.pop())
        return (row, None) if row else (None, 'no_match')
    return None, 'no_match'


def _is_xlsx(file_name, mime_type):
    name = (file_name or '').lower()
    return name.endswith('.xlsx') or (mime_type or '').lower() == XLSX_MIME


def _parse_utc(raw):
    """Bridge sends the WhatsApp message timestamp as epoch seconds (UTC)."""
    try:
        return datetime.utcfromtimestamp(int(float(raw)))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _store_inbound(msg, outcome, reply, detail=None, user_id=None, order_id=None):
    """Record the outcome. Returns the reply that should be sent — which is the
    ALREADY-stored one if a concurrent retry got there first."""
    try:
        mysql_manager.execute_query(
            """INSERT INTO wa_inbound (wa_message_id, sender_jid, sender_pn, sender_name,
                                       user_id, submitted_order_id, outcome, detail,
                                       reply_json, file_name, wa_sent_at, received_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (msg['wa_message_id'], msg.get('sender_jid'), msg.get('sender_pn'),
             (msg.get('sender_name') or '')[:128] or None, user_id, order_id, outcome,
             (detail or '')[:4000] or None, json.dumps(reply), (msg.get('file_name') or '')[:255],
             msg.get('wa_sent_at_dt'), datetime.utcnow()),
            fetch=False)
    except Exception as e:  # duplicate key from a concurrent retry
        prior = _prior_reply(msg['wa_message_id'])
        if prior is not None:
            return prior
        logger.exception("could not store wa_inbound for %s: %s", msg.get('wa_message_id'), e)
    return reply


def _prior_reply(wa_message_id):
    rows = mysql_manager.execute_query(
        "SELECT reply_json FROM wa_inbound WHERE wa_message_id = %s", (wa_message_id,))
    if not rows:
        return None
    try:
        return json.loads(rows[0]['reply_json'] or 'null') or NONE
    except ValueError:
        return NONE


def handle_inbound(msg, file_bytes):
    """Process one document from the group. `msg` holds the bridge's form fields.
    Returns the action the bridge should take (react / reply / none)."""
    if not msg.get('wa_message_id'):
        return NONE

    # 1. Retried message: same answer again, never a second apply.
    prior = _prior_reply(msg['wa_message_id'])
    if prior is not None:
        return prior

    # 2. Only the configured group; never our own messages.
    group = configured_group()
    if not group or msg.get('group_jid') != group or msg.get('from_me'):
        return NONE

    msg['wa_sent_at_dt'] = _parse_utc(msg.get('wa_sent_at'))
    file_name = msg.get('file_name') or ''

    # 3. No sender check: every member of the configured group may send (decided).
    #    The sender is recorded by WhatsApp identity; history's changed_by stays NULL.
    me = sender_ids(msg.get('sender_pn'), msg.get('sender_jid'), msg.get('sender_lid'))
    user_id = None

    # 4. File type / size.
    if not _is_xlsx(file_name, msg.get('mime_type')):
        return _store_inbound(msg, 'not_xlsx',
                              _reply("Please send the part-convertor as an .xlsx file."))
    if file_bytes is None or len(file_bytes) > MAX_XLSX_BYTES:
        return _store_inbound(msg, 'too_large', _reply("That file is too large (max 5 MB)."))

    # 5. Which order.
    order, problem = resolve_order(msg.get('quoted_message_id'), msg.get('quoted_from_bot'),
                                   msg.get('quoted_caption'), msg.get('caption'), file_name)
    if not order and problem != 'ambiguous':
        # Renamed file: the bot's own Excel also carries the order number inside it.
        from api.modules.fulfillment.convertor_bot import template
        inside = template.order_number_in_file(file_bytes)
        if inside is not None:
            order = _order_by_number(inside)
    if not order:
        return _store_inbound(
            msg, problem or 'no_match',
            _reply("Which order is this? Send back the Excel I posted for the order "
                   "without renaming it (the file name starts with the order number, "
                   "e.g. ORD-000123)."))
    order_id, number = order['submitted_order_id'], order['order_number']

    # 6–9. Parse and apply under the shared stage rule.
    from io import BytesIO
    from api.modules.fulfillment.order import dms
    from api.modules.fulfillment.order import part_convertor as pc
    try:
        items = dms.parse_part_convertor(BytesIO(file_bytes))
    except dms.PartConvertorError as e:
        return _store_inbound(msg, 'parse_error', _reply(f"❌ {number}: {e}"),
                              detail=str(e), order_id=order_id)
    def same_converter(conv):
        # Only a WhatsApp conversion (changed_by NULL) by this same number may be
        # replaced from WhatsApp. A web conversion, or an itemised order, may not.
        if not conv or conv.get('changed_by') is not None:
            return False
        last = last_whatsapp_conversion(order_id)
        return bool(last and me & sender_ids(last['sender_pn'], last['sender_jid']))

    try:
        result = pc.apply_part_convertor(order_id, items, None,
                                         only_converter_may_replace=True,
                                         is_same_converter=same_converter,
                                         file_sent_at_utc=msg['wa_sent_at_dt'])
    except pc.OrderNotFound:
        return _store_inbound(msg, 'no_match', _reply(f"{number} was not found."))
    except pc.WrongStage as e:
        if e.reason == 'done':
            text = (f"{number} has already been sent to DMS. "
                    "To change it, reject it from the Download DMS tab on the web.")
        elif e.reason == 'changed_since':
            text = (f"{number} changed (rejected or new photo) after this file was sent. "
                    "Please reply to the latest post of this order.")
        elif e.converted_by_name:            # converted on the web by a WMS user
            text = f"{number} was already converted on the web by {e.converted_by_name}."
        else:
            last = last_whatsapp_conversion(order_id)
            if last:
                who = display_sender(last['sender_name'], last['sender_pn'], last['sender_jid'])
                text = (f"{number} was already converted by {who}. "
                        "Only they can send a corrected file (until it is downloaded).")
            else:
                text = f"{number} is {e}."
        return _store_inbound(msg, e.reason, _reply(text), detail=str(e), order_id=order_id)

    logger.info("wa bot: %s converted via WhatsApp by %s (%s lines, was %s)",
                number, display_sender(msg.get('sender_name'), msg.get('sender_pn'),
                                       msg.get('sender_jid')),
                result['item_count'], result['previous_stage'])
    return _store_inbound(msg, 'applied', REACT_OK,
                          detail=f"{result['item_count']} lines; was {result['previous_stage']}",
                          order_id=order_id)


# --------------------------------------------------------------------------- #
# Bridge heartbeat                                                            #
# --------------------------------------------------------------------------- #

def record_tick(status, bot_jid=None, groups=None):
    set_state('bridge_status', (status or 'unknown')[:32])
    set_state('bridge_heartbeat_at', datetime.utcnow().isoformat())
    if bot_jid:
        set_state('bot_jid', bot_jid[:128])
    if groups is not None:
        clean = [{'jid': str(g.get('jid')), 'name': str(g.get('name') or '')[:200]}
                 for g in groups if isinstance(g, dict) and g.get('jid')]
        set_state('bridge_groups', json.dumps(clean))
    return {'group_jid': configured_group(), 'enabled': enabled()}


def health():
    hb_raw = get_state('bridge_heartbeat_at')
    hb = None
    if hb_raw:
        try:
            hb = datetime.fromisoformat(hb_raw)
        except ValueError:
            hb = None
    status = get_state('bridge_status') or 'never_connected'
    stale = hb is None or datetime.utcnow() - hb > HEARTBEAT_STALE
    failed = mysql_manager.execute_query(
        """SELECT COUNT(*) AS c FROM wa_posts p
             JOIN submitted_orders so ON so.submitted_order_id = p.submitted_order_id
            WHERE p.status = 'failed' AND p.attempts >= %s
              AND so.dms_status IN ('submitted','re_submitted')""",
        (MAX_ATTEMPTS,)) or [{'c': 0}]
    return {
        'enabled': enabled(),
        'group_configured': bool(configured_group()),
        'status': status,
        'heartbeat_at': _utc_iso(hb),
        'stale': stale,
        # The banner shows when the bot is meant to be working but isn't.
        'offline': enabled() and (stale or status != 'connected'),
        'failed_posts': failed[0]['c'],
    }


# --------------------------------------------------------------------------- #
# Read model for the Submitted Orders tab                                     #
# --------------------------------------------------------------------------- #

def wa_status_for(order_ids):
    """{order_id: {...}} — latest post and latest WhatsApp conversion per order."""
    if not order_ids:
        return {}
    ph = ",".join(["%s"] * len(order_ids))
    posts = mysql_manager.execute_query(
        f"""SELECT p.submitted_order_id, p.kind, p.status, p.sent_at, p.attempts
              FROM wa_posts p
              JOIN (SELECT submitted_order_id, MAX(wa_post_id) AS mx FROM wa_posts
                     WHERE submitted_order_id IN ({ph}) GROUP BY submitted_order_id) x
                ON x.mx = p.wa_post_id""",
        tuple(order_ids)) or []
    conv = mysql_manager.execute_query(
        f"""SELECT i.submitted_order_id, i.received_at, i.sender_name, i.sender_pn, i.sender_jid
              FROM wa_inbound i
              JOIN (SELECT submitted_order_id, MAX(wa_inbound_id) AS mx FROM wa_inbound
                     WHERE outcome = 'applied' AND submitted_order_id IN ({ph})
                     GROUP BY submitted_order_id) x ON x.mx = i.wa_inbound_id""",
        tuple(order_ids)) or []
    out = {}
    for p in posts:
        out.setdefault(p['submitted_order_id'], {}).update({
            'wa_post_kind': p['kind'],
            'wa_post_status': p['status'],
            'wa_posted_at': _utc_iso(p['sent_at']),
            'wa_post_failed': p['status'] == 'failed' and (p['attempts'] or 0) >= MAX_ATTEMPTS,
        })
    for c in conv:
        out.setdefault(c['submitted_order_id'], {}).update({
            'wa_converted_by': display_sender(c['sender_name'], c['sender_pn'], c['sender_jid']),
            'wa_converted_at': _utc_iso(c['received_at']),
        })
    return out


# --------------------------------------------------------------------------- #
# Admin                                                                       #
# --------------------------------------------------------------------------- #

def conversion_log(limit=500):
    """Every file the group sent and what the bot did with it, newest first. Shown on
    Order Tracking -> Converted Order Tracking (there is no sender allowlist, so this is
    the record of who converted what)."""
    rows = mysql_manager.execute_query(
        """SELECT i.wa_inbound_id, i.sender_name, i.sender_pn, i.sender_jid, i.outcome,
                  i.detail, i.file_name, i.received_at, so.order_number, so.dms_status,
                  d.name AS dealer_name
             FROM wa_inbound i
             LEFT JOIN submitted_orders so ON so.submitted_order_id = i.submitted_order_id
             LEFT JOIN dealer d ON d.dealer_id = so.dealer_id
            ORDER BY i.wa_inbound_id DESC LIMIT %s""", (int(limit),)) or []
    return [{
        'id': r['wa_inbound_id'],
        'sender': display_sender(r['sender_name'], r['sender_pn'], r['sender_jid']),
        'outcome': r['outcome'], 'detail': r['detail'], 'file_name': r['file_name'],
        'order_number': r['order_number'], 'dealer_name': r['dealer_name'],
        'dms_status': r['dms_status'], 'received_at': _utc_iso(r['received_at']),
    } for r in rows]


def admin_overview():
    groups = []
    try:
        groups = json.loads(get_state('bridge_groups') or '[]')
    except ValueError:
        pass
    failed = mysql_manager.execute_query(
        """SELECT p.wa_post_id, p.submitted_order_id, so.order_number, p.kind, p.attempts,
                  p.error, p.updated_at
             FROM wa_posts p JOIN submitted_orders so
               ON so.submitted_order_id = p.submitted_order_id
            WHERE p.status = 'failed' AND so.dms_status IN ('submitted','re_submitted')
            ORDER BY p.updated_at DESC LIMIT 50""") or []
    return {
        'health': health(),
        'group_jid': configured_group(),
        'group_name': get_state('group_name'),
        'groups': groups,
        'start_at': os.environ.get('WA_BOT_START_AT', '') or None,
        'failed_posts': [{
            'wa_post_id': f['wa_post_id'], 'order_id': f['submitted_order_id'],
            'order_number': f['order_number'], 'kind': f['kind'], 'attempts': f['attempts'],
            'error': f['error'], 'updated_at': _utc_iso(f['updated_at']),
        } for f in failed],
    }


class AdminError(Exception):
    pass


def set_group(group_jid):
    if not group_jid:
        set_state('group_jid', '')
        set_state('group_name', '')
        return
    try:
        groups = json.loads(get_state('bridge_groups') or '[]')
    except ValueError:
        groups = []
    match = next((g for g in groups if g.get('jid') == group_jid), None)
    if match is None:
        raise AdminError("the bot is not a member of that group")
    set_state('group_jid', group_jid)
    set_state('group_name', match.get('name') or '')

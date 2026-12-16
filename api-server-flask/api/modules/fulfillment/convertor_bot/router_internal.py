# -*- encoding: utf-8 -*-
"""
convertor_bot — internal API for the WhatsApp bridge (whatsapp-bridge/, Node + Baileys).

NOT for browsers. Every route needs the X-Bot-Secret header. nginx proxies /api/ from
the internet, and through nginx remote_addr is 127.0.0.1 as well, so an IP check would
be worthless — the secret is the gate. The vhost should also `return 404` for
/api/internal/ (deploy step); the bridge talks to gunicorn on 127.0.0.1 directly.

    POST /api/internal/wa/tick     heartbeat + groups the bot is in -> configured group
    POST /api/internal/wa/next     claim the next photo post (or {post: null})
    POST /api/internal/wa/ack      {post_id, wa_message_id} | {post_id, error}
    POST /api/internal/wa/inbound  multipart: one document from the group -> action

tick works whenever the secret is set (so the admin can pick the group before go-live);
next / inbound answer 503 while WA_BOT_ENABLED is off.
"""

import hmac
from functools import wraps

from flask import request
from flask_restx import Resource

from api.extensions import rest_api
from api.modules.fulfillment.convertor_bot import schema as _schema  # noqa: F401  (registers DDL)
from api.modules.fulfillment.convertor_bot import service as svc
from api.shared.logging import get_logger

logger = get_logger(__name__)


def _bot_auth(require_enabled=True):
    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            expected = svc.secret()
            given = request.headers.get('X-Bot-Secret', '')
            if not expected:
                return {'detail': 'bot not configured'}, 503
            if not hmac.compare_digest(given.encode(), expected.encode()):
                return {'detail': 'forbidden'}, 403
            if require_enabled and not svc.enabled():
                return {'detail': 'bot disabled'}, 503
            return f(*args, **kwargs)
        return wrapper
    return deco


def _flag(v):
    return str(v or '').strip().lower() in ('1', 'true', 'yes', 'on')


@rest_api.route('/api/internal/wa/tick', doc=False)
class WaTick(Resource):
    @_bot_auth(require_enabled=False)
    def post(self):
        body = request.get_json(silent=True) or {}
        return svc.record_tick(body.get('status'), body.get('bot_jid'), body.get('groups')), 200


@rest_api.route('/api/internal/wa/next', doc=False)
class WaNext(Resource):
    @_bot_auth()
    def post(self):
        try:
            return {'post': svc.claim_next()}, 200
        except Exception as e:  # noqa: BLE001 — log and let the bridge retry later
            logger.exception("wa bot: /next failed")
            return {'detail': str(e)}, 500


@rest_api.route('/api/internal/wa/ack', doc=False)
class WaAck(Resource):
    @_bot_auth()
    def post(self):
        body = request.get_json(silent=True) or {}
        post_id = body.get('post_id')
        if not isinstance(post_id, int):
            return {'detail': 'post_id is required'}, 422
        svc.record_ack(post_id, wa_message_id=body.get('wa_message_id'), error=body.get('error'))
        return {'ok': True}, 200


@rest_api.route('/api/internal/wa/inbound', doc=False)
class WaInbound(Resource):
    @_bot_auth()
    def post(self):
        form = request.form
        f = request.files.get('file')
        # Read at most one byte past the limit: enough to know it is too large without
        # pulling an arbitrary upload into memory.
        data = f.read(svc.MAX_XLSX_BYTES + 1) if f is not None else None
        msg = {
            'wa_message_id':     form.get('wa_message_id'),
            'group_jid':         form.get('group_jid'),
            'sender_jid':        form.get('sender_jid'),
            'sender_pn':         form.get('sender_pn'),
            'sender_lid':        form.get('sender_lid'),
            'sender_name':       form.get('sender_name'),
            'from_me':           _flag(form.get('from_me')),
            'quoted_message_id': form.get('quoted_message_id') or None,
            'quoted_from_bot':   _flag(form.get('quoted_from_bot')),
            'quoted_caption':    form.get('quoted_caption') or '',
            'caption':           form.get('caption') or '',
            'file_name':         form.get('file_name') or (f.filename if f else ''),
            'mime_type':         form.get('mime_type') or (f.mimetype if f else ''),
            'wa_sent_at':        form.get('wa_sent_at'),
        }
        try:
            return svc.handle_inbound(msg, data), 200
        except Exception as e:  # noqa: BLE001 — bridge keeps the message and retries
            logger.exception("wa bot: /inbound failed for %s", msg.get('wa_message_id'))
            return {'detail': str(e)}, 500

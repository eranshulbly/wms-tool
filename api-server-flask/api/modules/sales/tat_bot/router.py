# -*- encoding: utf-8 -*-
"""tat_bot — internal API for the WhatsApp bridge (whatsapp-bridge/, Node + Baileys).

NOT for browsers. Every route needs the X-Bot-Secret header: through nginx remote_addr
is 127.0.0.1 too, so an IP check would be worthless — the secret is the gate. The bridge
talks to gunicorn on 127.0.0.1 directly, and nginx answers 404 for /api/internal/.

    POST /api/internal/wa/tick     heartbeat + groups the bot is in -> {group_jid, enabled}
    POST /api/internal/wa/inbound  JSON: one text message from the group -> {action, text, choices}

tick works whenever the secret is set (so the group can be found before go-live);
inbound answers 503 while WA_BOT_ENABLED is off, and the bridge keeps the message.
"""

import hmac
from functools import wraps

from flask import request
from flask_restx import Resource

from api.extensions import rest_api
from api.modules.sales.tat_bot import schema as _schema  # noqa: F401  (registers DDL)
from api.modules.sales.tat_bot import service as svc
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


@rest_api.route('/api/internal/wa/tick', doc=False)
class TatBotTick(Resource):
    @_bot_auth(require_enabled=False)
    def post(self):
        body = request.get_json(silent=True) or {}
        return svc.record_tick(body.get('status'), body.get('bot_jid'), body.get('groups')), 200


@rest_api.route('/api/internal/wa/inbound', doc=False)
class TatBotInbound(Resource):
    @_bot_auth()
    def post(self):
        body = request.get_json(silent=True) or {}
        msg = {k: str(body.get(k) or '') for k in (
            'wa_message_id', 'group_jid', 'sender_jid', 'sender_pn', 'sender_name', 'text')}
        try:
            return svc.handle_inbound(msg), 200
        except Exception as e:  # noqa: BLE001 — the bridge keeps the message and retries
            logger.exception('tat bot: /inbound failed for %s', msg.get('wa_message_id'))
            return {'detail': str(e)}, 500

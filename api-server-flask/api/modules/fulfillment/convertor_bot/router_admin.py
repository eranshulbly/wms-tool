# -*- encoding: utf-8 -*-
"""
convertor_bot — web endpoints.

    GET    /api/orders/wa-bot-health                 any active user (Submitted Orders banner)
    GET    /api/admin/wa-bot                         admin: status, group, recent files, failed posts
    PUT    /api/admin/wa-bot/group                   admin: {group_jid | null}
    POST   /api/admin/wa-bot/posts/<id>/retry        admin

There is no sender allowlist: every member of the configured group may send files.
"""

from functools import wraps

from flask import request
from flask_restx import Resource

from api.core.auth import token_required, active_required
from api.extensions import rest_api
from api.modules.fulfillment.convertor_bot import service as svc
from api.shared.logging import get_logger

logger = get_logger(__name__)


def _admin_required(f):
    """Same rule as the other admin endpoints: the user's role is 'admin'."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        current_user = args[1] if len(args) > 1 else kwargs.get('current_user')
        if not current_user or current_user.role != 'admin':
            return {'success': False, 'msg': 'Admin access required.'}, 403
        return f(*args, **kwargs)
    return wrapper


@rest_api.route('/api/orders/wa-bot-health')
class WaBotHealth(Resource):
    @token_required
    @active_required
    def get(self, current_user):
        return {'success': True, 'health': svc.health()}, 200


@rest_api.route('/api/orders/wa-conversions')
class WaConversions(Resource):
    """Order Tracking -> Converted Order Tracking: files the WhatsApp group sent and what
    the bot did with each. Any active user, like the rest of the Order Tracking pages."""

    @token_required
    @active_required
    def get(self, current_user):
        return {'success': True, 'files': svc.conversion_log()}, 200


@rest_api.route('/api/admin/wa-bot')
class WaBotAdmin(Resource):
    @token_required
    @active_required
    @_admin_required
    def get(self, current_user):
        return {'success': True, **svc.admin_overview()}, 200


@rest_api.route('/api/admin/wa-bot/group')
class WaBotGroup(Resource):
    @token_required
    @active_required
    @_admin_required
    def put(self, current_user):
        body = request.get_json(silent=True) or {}
        try:
            svc.set_group(body.get('group_jid') or None)
        except svc.AdminError as e:
            return {'success': False, 'msg': str(e)}, 422
        return {'success': True}, 200


@rest_api.route('/api/admin/wa-bot/posts/<int:post_id>/retry')
class WaBotRetry(Resource):
    @token_required
    @active_required
    @_admin_required
    def post(self, current_user, post_id):
        svc.retry_post(post_id)
        return {'success': True}, 200

# -*- encoding: utf-8 -*-
"""Dealer Discounts API (Admin → Dealer Discounts). Ebco only; admin only.

  GET  /api/dealer-discounts/dealers                ?search= — every Active outlet with its
                                                    Discount % and Cash Discount %
  PUT  /api/dealer-discounts/dealers/<outlet_id>    {discount_pct?, cash_discount_pct?} —
                                                    a % or null (Discount: back to the
                                                    category's; Cash: none)
  GET  /api/dealer-discounts/schemes                ?search= — SD % per product, and the
                                                    last scheme upload
  POST /api/dealer-discounts/schemes/upload         form field file — replaces the SD %

The Outlet Master itself is uploaded through Beat Outstanding's upload (feed=outlets), so
there is one copy, shared with the Outstanding page.
"""

from functools import wraps

from flask import request
from flask_restx import Resource

from api.extensions import rest_api
from api.core.auth import token_required, active_required
from api.core.logging import get_logger
from api.modules.sales.dealer_discounts import service as svc

logger = get_logger(__name__)

BASE = '/api/dealer-discounts'


def _admin(f):
    @wraps(f)
    def wrapper(self, current_user, *args, **kwargs):
        if not current_user or current_user.role != 'admin':
            return {'success': False, 'msg': 'Admin access required.'}, 403
        try:
            return f(self, current_user, *args, **kwargs)
        except svc.DealerDiscountError as e:
            return {'success': False, 'msg': str(e)}, 400
        except Exception:
            logger.exception('dealer-discounts %s %s failed', request.method, request.path)
            return {'success': False, 'msg': 'Something went wrong — nothing was changed. See logs.'}, 500
    return token_required(active_required(wrapper))


def _who(user):
    return getattr(user, 'name', None) or getattr(user, 'email', None) or ''


@rest_api.route(f'{BASE}/dealers')
class DealerDiscountList(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'dealers': svc.list_dealers(request.args.get('search') or ''),
                'category_pct': {k.title(): float(v) for k, v in svc.CATEGORY_PCT.items()}}, 200


@rest_api.route(f'{BASE}/dealers/<string:outlet_id>')
class DealerDiscountOne(Resource):
    @_admin
    def put(self, current_user, outlet_id):
        payload = request.get_json(silent=True) or {}
        return {'success': True, 'dealer': svc.set_dealer(outlet_id, payload, _who(current_user))}, 200


@rest_api.route(f'{BASE}/schemes')
class SchemeDiscountList(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'last_upload': svc.scheme_status(),
                'products': svc.list_schemes(request.args.get('search') or '')}, 200


@rest_api.route(f'{BASE}/schemes/upload')
class SchemeDiscountUpload(Resource):
    @_admin
    def post(self, current_user):
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'Choose the scheme discount file to upload.'}, 400
        return {'success': True, **svc.upload_scheme(f.read(), f.filename, _who(current_user))}, 200

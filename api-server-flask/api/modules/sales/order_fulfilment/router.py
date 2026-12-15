# -*- encoding: utf-8 -*-
"""Order Fulfilment API (Order Tracking, Ebco only — the server works out the company).
Admin and the Ebco ops manager.

  GET  /api/order-fulfilment/report   each dealer's open DMS orders, checked against stock
  POST /api/order-fulfilment/hold     {order_id, hold: true|false} — put an order on hold
                                      (it takes no stock) or release it
  POST /api/order-fulfilment/mark     {order_id, mark: true|false} — mark an order to fulfil
                                      (it takes its stock first, until DMS shows it billed)
                                      or unmark it
  GET  /api/order-fulfilment/challan?outlet_id=   every line of one dealer's open orders as a
                                      PDF, the ones not fully given marked "Not fulfillable"
                                      (challan.py)
"""

from functools import wraps

from flask import request, make_response
from flask_restx import Resource

from api.extensions import rest_api
from api.core.auth import token_required, active_required
from api.core.logging import get_logger
from api.shared.db_manager import _OPS_MANAGER_ROLE_NAME
from api.modules.sales.order_fulfilment import service as svc
from api.modules.sales.order_fulfilment import challan

logger = get_logger(__name__)

BASE = '/api/order-fulfilment'
# The React route lets the same roles in (EXTRA_ROLES_FOR_PATH in utils/roleScope.js).
ROLES = {'admin', _OPS_MANAGER_ROLE_NAME}


def _guard(f):
    @wraps(f)
    def wrapper(self, current_user, *args, **kwargs):
        if not current_user or current_user.role not in ROLES:
            return {'success': False, 'msg': 'Admin access required.'}, 403
        try:
            return f(self, current_user, *args, **kwargs)
        except svc.OrderFulfilmentError as e:
            return {'success': False, 'msg': str(e)}, 400
        except Exception:
            logger.exception('order-fulfilment %s %s failed', request.method, request.path)
            return {'success': False, 'msg': 'Something went wrong. See logs.'}, 500
    return token_required(active_required(wrapper))


@rest_api.route(f'{BASE}/report')
class OrderFulfilmentReport(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.report(svc.ebco_company_id())}, 200


@rest_api.route(f'{BASE}/hold')
class OrderFulfilmentHold(Resource):
    @_guard
    def post(self, current_user):
        body = request.get_json(silent=True) or {}
        user = getattr(current_user, 'username', None) or getattr(current_user, 'email', '') or ''
        return {'success': True, **svc.set_hold(svc.ebco_company_id(), body.get('order_id'),
                                                bool(body.get('hold')), user)}, 200


@rest_api.route(f'{BASE}/mark')
class OrderFulfilmentMark(Resource):
    @_guard
    def post(self, current_user):
        body = request.get_json(silent=True) or {}
        user = getattr(current_user, 'username', None) or getattr(current_user, 'email', '') or ''
        return {'success': True, **svc.set_mark(svc.ebco_company_id(), body.get('order_id'),
                                                bool(body.get('mark')), user)}, 200


@rest_api.route(f'{BASE}/challan')
class OrderFulfilmentChallan(Resource):
    @_guard
    def get(self, current_user):
        outlet_id = (request.args.get('outlet_id') or '').strip()
        if not outlet_id:
            return {'success': False, 'msg': 'Choose the dealer.'}, 400
        name, rows = challan.build(svc.ebco_company_id(), outlet_id)
        resp = make_response(challan.render_pdf(rows, name))
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'attachment; filename={challan.filename(name)}'
        resp.headers['Access-Control-Expose-Headers'] = 'Content-Disposition'
        return resp

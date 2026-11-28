# -*- encoding: utf-8 -*-
"""Dealer Monthly Sales API (Analytics, Ebco only — the server works out the company).
Admin only: it is each dealer's sales — except that the Ebco ops manager may see when the
report was last uploaded and upload it (on Order Fulfilment, which reads it).

  GET  /api/dealer-sales/status    when the Order vs Fulfilment report was last uploaded
  GET  /api/dealer-sales/report    each dealer's orders by month and order state
  GET  /api/dealer-sales/products  each product's orders by month, order state and dealer
  POST /api/dealer-sales/upload    form field file (the DMS Order vs Fulfilment report)
  GET  /api/dealer-sales/scheme    ?key= — every dealer against a scheme's slabs (Scheme
                                   Tracker); the first scheme when no key
  GET  /api/dealer-sales/scheme/export  ?key= — the same, as an .xlsx (all statuses)
"""

import io
from functools import wraps

from flask import request, send_file
from flask_restx import Resource

from api.extensions import rest_api
from api.core.auth import token_required, active_required
from api.core.logging import get_logger
from api.shared.db_manager import _OPS_MANAGER_ROLE_NAME
from api.modules.sales.beat_outstanding.parser import ParseError
from api.modules.sales.dealer_sales import exports, service as svc

logger = get_logger(__name__)

BASE = '/api/dealer-sales'


# Who may upload the report besides admin (Order Fulfilment's upload row).
UPLOAD_ROLES = {'admin', _OPS_MANAGER_ROLE_NAME}


def _guard(f=None, *, roles=None):
    if f is None:
        return lambda g: _guard(g, roles=roles)
    allowed = roles or {'admin'}

    @wraps(f)
    def wrapper(self, current_user, *args, **kwargs):
        if not current_user or current_user.role not in allowed:
            return {'success': False, 'msg': 'Admin access required.'}, 403
        try:
            return f(self, current_user, *args, **kwargs)
        except (svc.DealerSalesError, ParseError) as e:
            return {'success': False, 'msg': str(e)}, 400
        except Exception:
            logger.exception('dealer-sales %s %s failed', request.method, request.path)
            return {'success': False, 'msg': 'Something went wrong — nothing was changed. See logs.'}, 500
    return token_required(active_required(wrapper))


@rest_api.route(f'{BASE}/status')
class DealerSalesStatus(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def get(self, current_user):
        return {'success': True, 'feeds': svc.feed_status(svc.ebco_company_id())}, 200


@rest_api.route(f'{BASE}/report')
class DealerSalesReport(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.report(svc.ebco_company_id())}, 200


@rest_api.route(f'{BASE}/products')
class DealerSalesProducts(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.products(svc.ebco_company_id())}, 200


@rest_api.route(f'{BASE}/upload')
class DealerSalesUpload(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def post(self, current_user):
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'No file uploaded'}, 400
        out = svc.ingest(f.stream, f.filename, svc.ebco_company_id(), current_user.username)
        return {'success': True, 'result': out}, 200


@rest_api.route(f'{BASE}/scheme')
class DealerSalesScheme(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.scheme_report(svc.ebco_company_id(), request.args.get('key'))}, 200


@rest_api.route(f'{BASE}/scheme/export')
class DealerSalesSchemeExport(Resource):
    @_guard
    def get(self, current_user):
        rep = svc.scheme_report(svc.ebco_company_id(), request.args.get('key'))
        name = f"Scheme_Tracker_{rep['scheme']['key']}_{rep['today']}.xlsx"
        return send_file(io.BytesIO(exports.scheme_workbook(rep)), as_attachment=True, download_name=name,
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

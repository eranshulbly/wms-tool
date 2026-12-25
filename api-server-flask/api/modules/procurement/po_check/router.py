# -*- encoding: utf-8 -*-
"""PO Check API (Ebco; admin only): Ebco's SAP tax invoices, line by line.

  POST /api/po-check/upload     form field files (one or more invoice PDFs) — each stored,
                                replacing an invoice with the same number; a result per file
  GET  /api/po-check/lines      every line, with its invoice's number, date and SAP Ref
  GET  /api/po-check/invoices   the invoices uploaded
  GET  /api/po-check/export     the lines as an .xlsx (Invoiced Material)
"""

import io
from datetime import date
from functools import wraps

from flask import request, send_file
from flask_restx import Resource

from api.extensions import rest_api
from api.core.auth import token_required, active_required
from api.core.logging import get_logger
from api.modules.procurement.po_check import service as svc

logger = get_logger(__name__)

BASE = '/api/po-check'


# Who may see the lines (and download them): admin, and the Ebco ops manager (allowed the
# same GETs in shared/auth.py). Uploading invoices stays admin only.
VIEW_ROLES = ('admin', 'ebco_opsmanager')


def _admin(f, roles=('admin',)):
    @wraps(f)
    def wrapper(self, current_user, *args, **kwargs):
        if not current_user or current_user.role not in roles:
            return {'success': False, 'msg': 'Admin access required.'}, 403
        try:
            return f(self, current_user, *args, **kwargs)
        except svc.PoCheckError as e:
            return {'success': False, 'msg': str(e)}, 400
        except Exception:
            logger.exception('po-check %s %s failed', request.method, request.path)
            return {'success': False, 'msg': 'Something went wrong — nothing was changed. See logs.'}, 500
    return token_required(active_required(wrapper))


def _viewer(f):
    return _admin(f, VIEW_ROLES)


def _who(user):
    return getattr(user, 'name', None) or getattr(user, 'email', None) or ''


@rest_api.route(f'{BASE}/upload')
class PoCheckUpload(Resource):
    @_admin
    def post(self, current_user):
        files = [(f.filename or 'invoice.pdf', f.read()) for f in request.files.getlist('files')]
        results = svc.upload(files, _who(current_user))
        return {'success': True, 'results': results}, 200


@rest_api.route(f'{BASE}/lines')
class PoCheckLines(Resource):
    @_viewer
    def get(self, current_user):
        return {'success': True, 'lines': svc.lines()}, 200


@rest_api.route(f'{BASE}/invoices')
class PoCheckInvoices(Resource):
    @_viewer
    def get(self, current_user):
        return {'success': True, 'invoices': svc.invoices()}, 200


@rest_api.route(f'{BASE}/export')
class PoCheckExport(Resource):
    @_viewer
    def get(self, current_user):
        name = f'Ebco_Invoiced_SKU_Discounts_{date.today():%d-%b-%Y}.xlsx'
        return send_file(io.BytesIO(svc.workbook(svc.lines())), as_attachment=True, download_name=name,
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

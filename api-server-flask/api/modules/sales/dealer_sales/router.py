# -*- encoding: utf-8 -*-
"""Dealer sales API (Analytics, Ebco only — the server works out the company).
Admin only: it is each dealer's sales — except that the Ebco ops manager may see when the
report was last uploaded and upload it (on Order Fulfilment, which reads it).

  GET  /api/dealer-sales/status    when the Order vs Fulfilment and Sale Return reports were last uploaded
  POST /api/dealer-sales/upload    form field file (the DMS Order vs Fulfilment report)
  POST /api/dealer-sales/returns/upload  form field file (the DMS Secondary Sale Return report)
  POST /api/dealer-sales/invoices/upload  form field file (the DMS GST Secondary Sales Tax Report)
  POST /api/dealer-sales/invoice-lines/upload  form field file (the DMS GST Report: each invoice's
                                   products, for Margin)
  GET  /api/dealer-sales/slab      Dealer Slab Tracker: each dealer's pre-GST order value in
                                   the scheme months against the slabs, per salesperson
  GET  /api/dealer-sales/slab/export  the same, as an .xlsx (a sheet per salesperson, Unmapped)
  GET  /api/dealer-sales/executive-monthly   ?month=2026-12 (or 2026-11,2026-12, or all; the
                                   months added together) — Sales Executive Monthly: per
                                   executive, each dealer's pre-GST Ordered and Net Fulfilled
                                   (Fulfilled − Returns) in the month; and the months with data
  GET  /api/dealer-sales/executive-monthly/export  ?month=&se= — the same, as an .xlsx (a sheet
                                   per executive, and Unassigned; se: that executive's only)
  GET  /api/dealer-sales/dealer-executives  dealers given by hand to another executive than their
                                   beat's owner; the executives; the Outlet Master's dealers
  PUT  /api/dealer-sales/dealer-executives  {outlet_id, se_name} — se_name null/'' removes it.
                                   Read by Sales Executive Monthly and Dealer Payments.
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


# Who may upload the reports besides admin (Order Fulfilment's upload row, and every file
# on Analytics → Upload Reports).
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


@rest_api.route(f'{BASE}/sources')
class DealerSalesSources(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def get(self, current_user):
        return {'success': True, 'sources': svc.sources(svc.ebco_company_id())}, 200


@rest_api.route(f'{BASE}/upload')
class DealerSalesUpload(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def post(self, current_user):
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'No file uploaded'}, 400
        out = svc.ingest(f.stream, f.filename, svc.ebco_company_id(), current_user.username)
        return {'success': True, 'result': out}, 200


@rest_api.route(f'{BASE}/returns/upload')
class DealerSalesReturnsUpload(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def post(self, current_user):
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'No file uploaded'}, 400
        out = svc.ingest_returns(f.stream, f.filename, svc.ebco_company_id(), current_user.username)
        return {'success': True, 'result': out}, 200


@rest_api.route(f'{BASE}/invoices/upload')
class DealerSalesInvoicesUpload(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def post(self, current_user):
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'No file uploaded'}, 400
        out = svc.ingest_invoices(f.stream, f.filename, svc.ebco_company_id(), current_user.username)
        return {'success': True, 'result': out}, 200


@rest_api.route(f'{BASE}/invoice-lines/upload')
class DealerSalesInvoiceLinesUpload(Resource):
    @_guard(roles=UPLOAD_ROLES)
    def post(self, current_user):
        f = request.files.get('file')
        if not f:
            return {'success': False, 'msg': 'No file uploaded'}, 400
        out = svc.ingest_invoice_lines(f.stream, f.filename, svc.ebco_company_id(), current_user.username)
        return {'success': True, 'result': out}, 200


@rest_api.route(f'{BASE}/slab')
class DealerSalesSlab(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.slab_report(svc.ebco_company_id(), request.args.get('as_of'))}, 200


@rest_api.route(f'{BASE}/slab/export')
class DealerSalesSlabExport(Resource):
    @_guard
    def get(self, current_user):
        rep = svc.slab_report(svc.ebco_company_id(), request.args.get('as_of'))
        upto = f"end_{rep['as_of']}" if rep['as_of'] else rep['latest_order_date'] or 'empty'
        name = f"Dealer_Slab_Tracker_{upto}.xlsx"
        return send_file(io.BytesIO(exports.slab_workbook(rep)), as_attachment=True, download_name=name,
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@rest_api.route(f'{BASE}/executive-monthly')
class DealerSalesExecutiveMonthly(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.executive_monthly(svc.ebco_company_id(), request.args.get('month') or None,
                                                         start=request.args.get('from'), end=request.args.get('to'))}, 200


@rest_api.route(f'{BASE}/master-dashboard')
class DealerSalesMasterDashboard(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **svc.master_dashboard(svc.ebco_company_id(), request.args.get('from'),
                                                        request.args.get('to'))}, 200


def _dealer_execs_page(cid):
    from api.modules.sales.beat_outstanding import service as bo
    from api.shared.db_manager import mysql_manager
    outlets = mysql_manager.execute_query(
        "SELECT outlet_id, outlet_name, beat_name FROM bo_outlet WHERE company_id = %s AND outlet_id <> '' "
        'ORDER BY outlet_name', (cid,)) or []
    return {'rows': bo.dealer_execs(cid),
            'executives': sorted({r['se_name'] for r in bo.exec_beats(cid)}, key=str.casefold),
            'outlets': [{'outlet_id': str(o['outlet_id']), 'outlet_name': o['outlet_name'],
                         'beat_name': o['beat_name'] or ''} for o in outlets]}


@rest_api.route(f'{BASE}/dealer-executives')
class DealerSalesDealerExecutives(Resource):
    @_guard
    def get(self, current_user):
        return {'success': True, **_dealer_execs_page(svc.ebco_company_id())}, 200

    @_guard
    def put(self, current_user):
        from api.modules.sales.beat_outstanding import service as bo
        body = request.get_json(silent=True) or {}
        cid = svc.ebco_company_id()
        try:
            bo.set_dealer_exec(cid, body.get('outlet_id'), body.get('se_name'),
                               getattr(current_user, 'email', '') or '')
        except bo.BeatOutstandingError as e:
            return {'success': False, 'msg': str(e)}, 400
        return {'success': True, **_dealer_execs_page(cid)}, 200


@rest_api.route(f'{BASE}/executive-monthly/export')
class DealerSalesExecutiveMonthlyExport(Resource):
    @_guard
    def get(self, current_user):
        out = svc.executive_monthly(svc.ebco_company_id(), request.args.get('month') or None,
                                    by_month=True, start=request.args.get('from'), end=request.args.get('to'))
        rep = out['report']
        if not rep:
            return {'success': False, 'msg': 'No orders or returns uploaded yet.'}, 400
        se = (request.args.get('se') or '').strip()
        if se:
            sheets = [s for s in rep['sheets'] if s['name'] == se]
            if not sheets:
                return {'success': False, 'msg': f'No sales executive {se} in {rep["month_label"]}.'}, 400
            rep = {**rep, 'sheets': sheets}
        who = f"{se.replace(' ', '_')}_" if se else ''
        span = rep['month_label'] if rep.get('single', True) or len(rep['months']) <= 3 else \
            f"{rep['months'][0]}_to_{rep['months'][-1]}"
        if request.args.get('from') or request.args.get('to'):
            span = f"{rep['from']}_to_{rep['to']}"
        name = f"DSR_Sale_Summary_{who}{span.replace(', ', '_').replace(' ', '_')}.xlsx"
        return send_file(io.BytesIO(exports.executive_monthly_workbook(rep)), as_attachment=True,
                         download_name=name,
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

# -*- encoding: utf-8 -*-
"""Dealer Discounts API (Admin → Dealer Discounts). Ebco only; admin only.

  GET  /api/dealer-discounts/dealers                ?search= — every Active outlet with its
                                                    Discount % and Cash Discount %
  PUT  /api/dealer-discounts/dealers/<outlet_id>    {discount_pct?, cash_discount_pct?} —
                                                    a % or null (Discount: back to the
                                                    category's; Cash: none)
  GET  /api/dealer-discounts/dealer-sd              every SD % set by hand, dealer x product
  POST /api/dealer-discounts/dealer-sd              {outlet_id, product_codes[], sd_pct} —
                                                    one % for a dealer on several products;
                                                    product code '*' is all products
  PUT  /api/dealer-discounts/dealer-sd              {outlet_id, product_code, sd_pct} — a %
                                                    or null (removed: the product's SD %)
  GET  /api/dealer-discounts/sd-rules               every SD % set by dealer Discount %, per product
  POST /api/dealer-discounts/sd-rules               {product_codes[], discount_pct, sd_pct} — for
                                                    dealers on that Discount %, on these products
  PUT  /api/dealer-discounts/sd-rules               {product_code, discount_pct, sd_pct} — a % or
                                                    null (removed: the scheme file's SD %)
  GET  /api/dealer-discounts/product-discounts      every product with a Discount % of its own
  POST /api/dealer-discounts/product-discounts      {product_codes[], discount_pct} — every
                                                    dealer billed at that % on these products
  PUT  /api/dealer-discounts/product-discounts      {product_code, discount_pct} — a % or null
                                                    (removed: each dealer's own Discount %)
  GET  /api/dealer-discounts/products               ?search= — SKU master products, with
                                                    their own SD %
  GET  /api/dealer-discounts/scheme-groups          scheme groups (SG1, ...) of PO Builder's
                                                    SKU-to-scheme map, with product counts
  GET  /api/dealer-discounts/scheme-groups/<no>/products  one group's products, own SD %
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


@rest_api.route(f'{BASE}/dealer-sd')
class DealerProductSd(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'rows': svc.all_dealer_sd()}, 200

    @_admin
    def post(self, current_user):
        body = request.get_json(silent=True) or {}
        n = svc.add_dealer_sd(body.get('outlet_id'), body.get('product_codes'), body.get('sd_pct'),
                              _who(current_user))
        return {'success': True, 'saved': n, 'rows': svc.all_dealer_sd()}, 200

    @_admin
    def put(self, current_user):
        body = request.get_json(silent=True) or {}
        svc.set_dealer_sd(body.get('outlet_id'), body.get('product_code'), body.get('sd_pct'),
                          _who(current_user))
        return {'success': True, 'rows': svc.all_dealer_sd()}, 200


@rest_api.route(f'{BASE}/sd-rules')
class SdByDiscount(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'rows': svc.sd_rules()}, 200

    @_admin
    def post(self, current_user):
        body = request.get_json(silent=True) or {}
        n = svc.add_sd_rules(body.get('product_codes'), body.get('discount_pct'), body.get('sd_pct'),
                             _who(current_user))
        return {'success': True, 'saved': n, 'rows': svc.sd_rules()}, 200

    @_admin
    def put(self, current_user):
        body = request.get_json(silent=True) or {}
        svc.set_sd_rule(body.get('product_code'), body.get('discount_pct'), body.get('sd_pct'),
                        _who(current_user))
        return {'success': True, 'rows': svc.sd_rules()}, 200


@rest_api.route(f'{BASE}/product-discounts')
class ProductDiscounts(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'rows': svc.product_discounts()}, 200

    @_admin
    def post(self, current_user):
        body = request.get_json(silent=True) or {}
        n = svc.add_product_discounts(body.get('product_codes'), body.get('discount_pct'), _who(current_user))
        return {'success': True, 'saved': n, 'rows': svc.product_discounts()}, 200

    @_admin
    def put(self, current_user):
        body = request.get_json(silent=True) or {}
        svc.set_product_discount(body.get('product_code'), body.get('discount_pct'), _who(current_user))
        return {'success': True, 'rows': svc.product_discounts()}, 200


@rest_api.route(f'{BASE}/product-min-qty')
class ProductMinQty(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'rows': svc.product_min_qtys()}, 200

    @_admin
    def post(self, current_user):
        body = request.get_json(silent=True) or {}
        n = svc.add_product_min_qtys(body.get('product_codes'), body.get('min_qty'), _who(current_user))
        return {'success': True, 'saved': n, 'rows': svc.product_min_qtys()}, 200

    @_admin
    def put(self, current_user):
        body = request.get_json(silent=True) or {}
        svc.set_product_min_qty(body.get('product_code'), body.get('min_qty'), _who(current_user))
        return {'success': True, 'rows': svc.product_min_qtys()}, 200


@rest_api.route(f'{BASE}/products')
class DealerDiscountProducts(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'products': svc.search_products(
            request.args.get('search') or '',
            hide_discontinued=request.args.get('hide_discontinued') == '1')}, 200


@rest_api.route(f'{BASE}/scheme-groups')
class DealerDiscountSchemeGroups(Resource):
    @_admin
    def get(self, current_user):
        return {'success': True, 'groups': svc.scheme_groups()}, 200


@rest_api.route(f'{BASE}/scheme-groups/<string:scheme_no>/products')
class DealerDiscountSchemeGroupProducts(Resource):
    @_admin
    def get(self, current_user, scheme_no):
        return {'success': True, 'products': svc.scheme_group_products(scheme_no)}, 200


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

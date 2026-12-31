"""Admin: move an order to another status (Manage Orders, the Set status button).

POST /api/orders/<order_id>/set-status  {status: <slug or name>, reason: <text>}

The normal steps (picklist print, IRN upload, supply sheet) each move an order one way.
This is for putting an order right when one of those went wrong, and only these moves are
allowed (ALLOWED_MOVES):

  Picking -> Open        the picklist is voided, so Picklist Print can issue it again
  Picking -> Cancelled   as Admin -> Cancel Picklist: the picklist is voided, and the
                         IRN'd invoice is refused from then on (irn_close)
  Open    -> Cancelled   an uploaded order that is not wanted
  Dispatch Ready -> Cancelled
                         IRN'd but not to go out: it leaves the Supply Sheet (which lists
                         Dispatch Ready only), its stored invoice gets a cancellation date
                         (so the invoice counts skip it) and its final order is Cancelled

Each move writes a history row. Nothing is deleted, and no invoice or supply sheet is made.
"""

from datetime import datetime

from flask import request
from flask_restx import Resource

from api.extensions import rest_api
from api.core.auth import token_required, active_required
from api.permissions import resolve_company_scope, CompanyAccessDenied
from api.db_manager import mysql_manager
from api.core.logging import get_logger

logger = get_logger(__name__)

# Every status name, so a slug can be read; only ALLOWED_MOVES may be made.
STATUSES = ('Open', 'Picking', 'Packed', 'Invoiced', 'Dispatch Ready', 'Completed',
            'Partially Completed', 'Cancelled')
# {from status: the statuses an admin may move it to}. The frontend offers the same
# (SetStatusDialog.ALLOWED_MOVES).
ALLOWED_MOVES = {
    'Picking': ('Open', 'Cancelled'),
    'Open': ('Cancelled',),
    'Dispatch Ready': ('Cancelled',),
}
# A printed picklist is voided when the order goes to one of these.
VOID_PICKLIST_ON = ('Open', 'Cancelled')


def move_allowed(old, new):
    return new in ALLOWED_MOVES.get(old, ())


def to_status(value):
    """The status name for a slug ('dispatch-ready') or a name ('Dispatch Ready'), else None."""
    key = str(value or '').strip().lower().replace('-', ' ')
    return next((s for s in STATUSES if s.lower() == key), None)


def _order_id(raw):
    text = str(raw or '').strip().upper()
    if text.startswith('PO'):
        text = text[2:]
    return int(text) if text.isdigit() else None


@rest_api.route('/api/orders/<string:order_id>/set-status')
class OrderAdminSetStatus(Resource):

    @token_required
    @active_required
    def post(self, current_user, order_id):
        if getattr(current_user, 'role', None) != 'admin':
            return {'success': False, 'msg': "Only an admin can change an order's status here."}, 403
        pid = _order_id(order_id)
        if pid is None:
            return {'success': False, 'msg': 'Order not found.'}, 404
        payload = request.get_json(silent=True) or {}
        status = to_status(payload.get('status'))
        if not status:
            return {'success': False, 'msg': f"Unknown status. Use one of: {', '.join(STATUSES)}."}, 422
        reason = str(payload.get('reason') or '').strip()[:500]

        rows = mysql_manager.execute_query(
            """SELECT potential_order_id, original_order_id, company_id, status
                 FROM potential_order WHERE potential_order_id = %s""", (pid,)) or []
        if not rows:
            return {'success': False, 'msg': 'Order not found.'}, 404
        order = rows[0]
        try:
            company_ids = resolve_company_scope(current_user, None)
        except CompanyAccessDenied as e:
            return {'success': False, 'msg': str(e)}, 403
        if company_ids is not None and order['company_id'] not in set(company_ids):
            return {'success': False, 'msg': 'This order belongs to another company.'}, 403
        old = order['status']
        if old == status:
            return {'success': False, 'msg': f"Order {order['original_order_id']} is already {status}."}, 409
        if not move_allowed(old, status):
            can = ' or '.join(ALLOWED_MOVES.get(old, ()))
            return {'success': False,
                    'msg': (f"Order {order['original_order_id']} is {old}: it can only be moved to {can}."
                            if can else f"Order {order['original_order_id']} is {old}: its status cannot be "
                                        f"changed here.")}, 409

        from api.modules.fulfillment.order.models import OrderState
        st = OrderState.find_by_name(status)
        if not st:
            st = OrderState(state_name=status, description=f'{status} state - Order processing stage')
            st.save()

        now = datetime.utcnow()
        user_id = getattr(current_user, 'id', None)
        voided = 0
        with mysql_manager.get_cursor() as cur:
            # Guarded on the status it was read in, so two changes at once cannot both land.
            cur.execute("""UPDATE potential_order SET status = %s, updated_at = %s
                            WHERE potential_order_id = %s AND status = %s""", (status, now, pid, old))
            if cur.rowcount != 1:
                return {'success': False, 'msg': 'The order was changed by someone else just now. '
                                                 'Refresh and try again.'}, 409
            if status in VOID_PICKLIST_ON:
                cur.execute(
                    """UPDATE picklist_issue
                          SET status = 'cancelled', cancelled_by = %s, cancelled_at = %s, cancel_reason = %s
                        WHERE potential_order_id = %s AND status = 'issued'""",
                    (user_id, now, (f'Admin set the order to {status}' + (f': {reason}' if reason else ''))[:500],
                     pid))
                voided = cur.rowcount
            if old == 'Dispatch Ready' and status == 'Cancelled':
                cur.execute("""UPDATE invoice SET cancellation_date = %s, updated_at = %s
                                WHERE potential_order_id = %s AND cancellation_date IS NULL""", (now, now, pid))
                cur.execute("""UPDATE `order` SET status = 'Cancelled', updated_at = %s
                                WHERE potential_order_id = %s""", (now, pid))
            cur.execute("""INSERT INTO order_state_history (potential_order_id, state_id, changed_by, changed_at)
                           VALUES (%s, %s, %s, %s)""", (pid, st.state_id, user_id, now))

        logger.warning('admin set order status', extra={
            'user_id': user_id, 'potential_order_id': pid, 'order_number': order['original_order_id'],
            'from': old, 'to': status, 'reason': reason, 'picklists_voided': voided})
        msg = f"Order {order['original_order_id']} moved from {old} to {status}."
        if voided:
            msg += ' Its printed picklist was voided, so it can be printed again.'
        return {'success': True, 'msg': msg, 'from': old, 'status': status}, 200

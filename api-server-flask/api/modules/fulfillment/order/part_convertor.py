# -*- encoding: utf-8 -*-
"""
Applying a part-convertor sheet to a submitted (photo) order.

The web upload (Order Tracking -> Submitted Orders) and the WhatsApp bot
(api/modules/fulfillment/convertor_bot) both call apply_part_convertor(), so the two
paths cannot drift apart. See docs/WHATSAPP_PART_CONVERTOR_BOT.md, sections 4.3 / 5.1.

Stage rule (dms_status), checked under a row lock so a web upload and a WhatsApp file
arriving at the same moment cannot both apply:

    submitted / re_submitted  -> apply
    ready                     -> apply (replaces the lines). With
                                 only_converter_may_replace=True (the bot), only the
                                 user who converted it may replace.
    done                      -> refused: the DMS file has already been downloaded and
                                 its stock allocated; the fix is Reject on the web.
"""

from datetime import datetime

from api.shared.db_manager import mysql_manager

AWAITING_STAGES = ('submitted', 're_submitted')


class OrderNotFound(Exception):
    pass


class WrongStage(Exception):
    """The order cannot take a sheet right now. `reason` is one of
    'done' | 'converted_by_other' | 'changed_since'."""

    def __init__(self, msg, reason, converted_by_name=None, converted_at=None):
        super().__init__(msg)
        self.reason = reason
        self.converted_by_name = converted_by_name
        self.converted_at = converted_at


def last_conversion(cursor, order_id):
    """Who moved the order to `ready` most recently: {changed_by, name, changed_at} or None."""
    cursor.execute(
        """SELECT h.changed_by, h.changed_at, u.name
             FROM submitted_order_status_history h
             LEFT JOIN users u ON u.id = h.changed_by
            WHERE h.submitted_order_id = %s AND h.status = 'ready'
            ORDER BY h.id DESC LIMIT 1""",
        (order_id,),
    )
    return cursor.fetchone()


def last_change_at(cursor, order_id):
    """When the order last changed in a way that makes an earlier sheet stale: its
    latest rejection or its latest photo. Both are stored in UTC (reject history uses
    utcnow(); attachments use the DB default CURRENT_TIMESTAMP)."""
    # Two separate MAX()es compared in Python: GREATEST() over a COALESCE with a string
    # fallback hands back a string, not a datetime.
    cursor.execute(
        """SELECT (SELECT MAX(changed_at) FROM submitted_order_status_history
                    WHERE submitted_order_id = %s AND status = 're_submitted') AS rejected_at,
                  (SELECT MAX(uploaded_at) FROM submitted_order_attachments
                    WHERE submitted_order_id = %s) AS photo_at""",
        (order_id, order_id),
    )
    row = cursor.fetchone() or {}
    times = [t for t in (row.get('rejected_at'), row.get('photo_at')) if t is not None]
    return max(times) if times else None


def _fmt(dt):
    return dt.strftime('%d %b %H:%M') if hasattr(dt, 'strftime') else ''


def apply_part_convertor(order_id, items, changed_by, *,
                         only_converter_may_replace=False, is_same_converter=None,
                         file_sent_at_utc=None):
    """Replace an order's lines with `items` (from dms.parse_part_convertor) and move it
    to `ready`. Returns {'item_count', 'previous_stage'}.

    only_converter_may_replace: at `ready`, refuse unless the sender is whoever converted
        it (the bot's rule; the web keeps letting any operator replace). "Same converter"
        is decided by `is_same_converter(conv)` when given (the bot compares WhatsApp
        numbers, since its senders are not WMS users), else by `changed_by`.
    file_sent_at_utc: when the file was sent (bot only). Refused if the order was
        rejected or re-photographed after that moment: the file was made from stale data.
    """
    now = datetime.utcnow()
    with mysql_manager.get_cursor() as cursor:
        cursor.execute(
            "SELECT dms_status FROM submitted_orders WHERE submitted_order_id = %s FOR UPDATE",
            (order_id,),
        )
        head = cursor.fetchone()
        if not head:
            raise OrderNotFound(f"order {order_id} not found")
        stage = head['dms_status']

        if stage == 'done':
            conv = last_conversion(cursor, order_id)
            raise WrongStage(
                "the DMS file for this order has already been downloaded; "
                "reject it from the Download DMS tab to change its parts",
                'done',
                converted_by_name=(conv or {}).get('name'),
                converted_at=(conv or {}).get('changed_at'))

        if stage == 'ready' and only_converter_may_replace:
            conv = last_conversion(cursor, order_id)
            # No conversion on record means the lines didn't come from a part-convertor
            # sheet at all (an itemised order starts at 'ready'), so nobody may replace
            # them this way.
            same = (is_same_converter(conv) if is_same_converter is not None
                    else bool(conv) and conv.get('changed_by') == changed_by)
            if not same:
                conv = conv or {}
                if conv:
                    msg = (f"already converted by {conv.get('name') or 'someone else'} "
                           f"at {_fmt(conv.get('changed_at'))}")
                else:
                    msg = "already itemised in the app — it has no part-convertor step"
                raise WrongStage(msg, 'converted_by_other',
                                 converted_by_name=conv.get('name'),
                                 converted_at=conv.get('changed_at'))

        if file_sent_at_utc is not None:
            changed = last_change_at(cursor, order_id)
            if changed and changed > file_sent_at_utc:
                raise WrongStage(
                    "the order changed (rejected or new photo) after this file was sent",
                    'changed_since')

        # Replace the whole line set — the operator's sheet is the source of truth.
        cursor.execute(
            "DELETE FROM submitted_order_products WHERE submitted_order_id = %s", (order_id,)
        )
        for it in items:
            cursor.execute(
                """INSERT INTO submitted_order_products
                     (submitted_order_id, product_id, sku_code, product_name, uom,
                      quantity, mrp, created_at, updated_at)
                   VALUES (%s,
                           (SELECT product_id FROM product WHERE product_string = %s LIMIT 1),
                           %s, %s, NULL, %s, %s, %s, %s)""",
                (order_id, it['sku_code'], it['sku_code'], it['product_name'],
                 it['quantity'], it['mrp'], now, now),
            )
        # Converting advances the order to the download stage and clears any prior
        # rejection note.
        cursor.execute(
            """UPDATE submitted_orders
                 SET dms_status = 'ready', reject_note = NULL, updated_at = %s
               WHERE submitted_order_id = %s""",
            (now, order_id),
        )
        cursor.execute(
            """INSERT INTO submitted_order_status_history
                 (submitted_order_id, status, changed_by, changed_at)
               VALUES (%s, 'ready', %s, %s)""",
            (order_id, changed_by, now),
        )

    return {'item_count': len(items), 'previous_stage': stage}

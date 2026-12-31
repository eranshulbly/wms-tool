"""cancelled_report.apply: which invoices the Bizom Cancelled Invoices report cancels."""

from contextlib import contextmanager

from api.modules.logistics.supply_sheet import cancelled_report, irn_close


class _Cursor:
    def __init__(self):
        self.sql = []
        self.rowcount = 1

    def execute(self, sql, params=()):
        self.sql.append(' '.join(sql.split()))
        self.rowcount = 1


def _run(monkeypatch, statuses):
    cur = _Cursor()

    @contextmanager
    def get_cursor():
        yield cur

    monkeypatch.setattr(cancelled_report.mysql_manager, 'get_cursor', get_cursor)
    monkeypatch.setattr(cancelled_report, '_cancelled_state_id', lambda: 9)
    orders = {inv: {'potential_order_id': i, 'original_order_id': f'O{i}', 'status': st,
                    'dealer_name': 'D'} for i, (inv, st) in enumerate(statuses.items(), 1)}
    monkeypatch.setattr(irn_close, '_order_for_invoice', lambda inv, c: orders.get(inv))
    entries = [{'invoice_number': inv, 'deleted_by': 'x', 'deleted_at': '', 'reason': '',
                'comments': '', 'outlet': ''} for inv in list(statuses) + ['MISSING']]
    return {r['invoice_number']: r for r in cancelled_report.apply(entries, None, 1)}, cur.sql


def test_picking_and_dispatch_ready_are_cancelled(monkeypatch):
    res, sql = _run(monkeypatch, {'A': 'Picking', 'B': 'Dispatch Ready', 'C': 'Completed',
                                  'D': 'Open', 'E': 'Cancelled'})
    assert res['A']['outcome'] == 'cancelled' and res['A']['from_status'] == 'Picking'
    assert res['B']['outcome'] == 'cancelled' and res['B']['from_status'] == 'Dispatch Ready'
    assert res['C']['outcome'] == 'not_changed' and 'supply sheet' in res['C']['msg']
    assert res['D']['outcome'] == 'not_changed'
    assert res['E']['outcome'] == 'already'
    assert res['MISSING']['outcome'] == 'not_found'
    # Only the Dispatch Ready one marks its stored invoice and final order cancelled.
    assert sum('UPDATE invoice SET cancellation_date' in s for s in sql) == 1
    assert sum("UPDATE `order` SET status = 'Cancelled'" in s for s in sql) == 1
    assert sum(s.startswith('UPDATE potential_order') for s in sql) == 2

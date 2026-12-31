"""Admin set-status: which status a slug or name means (the endpoint is a thin DB write)."""

from api.modules.fulfillment.order.admin_status import STATUSES, to_status, _order_id, move_allowed


def test_slug_and_name_map_to_status():
    assert to_status('open') == 'Open'
    assert to_status('dispatch-ready') == 'Dispatch Ready'
    assert to_status('Partially Completed') == 'Partially Completed'
    assert to_status(' cancelled ') == 'Cancelled'


def test_unknown_status_refused():
    assert to_status('submitted') is None
    assert to_status('') is None
    assert to_status(None) is None


def test_every_status_round_trips():
    for s in STATUSES:
        assert to_status(s.lower().replace(' ', '-')) == s


def test_order_id_forms():
    assert _order_id('PO535') == 535
    assert _order_id('535') == 535
    assert _order_id('po12') == 12
    assert _order_id('x1') is None


def test_only_the_listed_moves_allowed():
    allowed = {(a, b) for a in STATUSES for b in STATUSES if move_allowed(a, b)}
    assert allowed == {('Picking', 'Open'), ('Picking', 'Cancelled'), ('Open', 'Cancelled'),
                       ('Dispatch Ready', 'Cancelled')}

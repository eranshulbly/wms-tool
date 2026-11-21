# -*- encoding: utf-8 -*-
"""Scheme Tracker rules (scheme.progress) on the Ebco Dealer Scheme: 1 Nov – 31 Jan,
slabs 5 / 7.5 / 10 / 25 lakh before GST, each month 30 / 30 / 40 % of the slab."""

from datetime import date

from api.modules.sales.dealer_sales import scheme as SC

S = SC.SCHEMES[0]
NOV_20 = date(2026, 11, 20)
DEC_10 = date(2026, 12, 10)


def _p(billed, today=NOV_20):
    return SC.progress(S, billed, today)


def test_october_billing_is_not_counted():
    p = _p({'2026-10': 900000, '2026-11': 165211})
    assert p['billed'] == [165211, 0, 0] and p['total'] == 165211


def test_on_track_when_every_month_so_far_reached_its_share():
    # Nov 30% of 5L = 1.5L met; 7.5L needs 2.25L in Nov
    p = _p({'2026-11': 165211})
    assert p['status'] == SC.ON_TRACK and p['slab']['amount'] == 500000
    assert p['next'] == {'amount': 750000, 'reward': S.slabs[1][1], 'share': 225000.0, 'need': 59789.0}


def test_this_month_short_is_almost_or_push():
    p = _p({'2026-11': 46460})
    assert p['slab'] is None and p['status'] == SC.PUSH
    assert p['next']['amount'] == 500000 and p['next']['need'] == 103540.0
    p = _p({'2026-11': 120000})   # 30k short of 1.5L: within 25%
    assert p['status'] == SC.ALMOST and p['next']['need'] == 30000.0


def test_a_missed_month_rules_out_the_slab_but_not_a_lower_one():
    # November 2L: fine for 5L (1.5L), short for 7.5L (2.25L) — 7.5L is out for good
    p = _p({'2026-11': 200000, '2026-12': 900000}, DEC_10)
    assert p['slab']['amount'] == 500000 and p['next'] is None
    # November nothing: every slab out
    p = _p({'2026-12': 1500000}, DEC_10)
    assert p['status'] == SC.OUT and p['slab'] is None and p['missed'] == '2026-11'


def test_before_the_scheme_starts():
    assert _p({}, date(2026, 10, 25))['next'] is None


def test_after_the_period_the_slab_is_final():
    p = _p({'2026-11': 300000, '2026-12': 300000, '2027-01': 410000}, date(2027, 2, 5))
    assert p['reached'] and p['slab']['amount'] == 1000000 and p['next'] is None


def test_export_has_a_row_per_dealer_with_its_status():
    import io
    from openpyxl import load_workbook
    from api.modules.sales.dealer_sales import exports, service as svc
    billed = [{'outlet_id': '1', 'month': '2026-11', 'amt': 165211}, {'outlet_id': '2', 'month': '2026-11', 'amt': 46460}]
    names = {'1': {'outlet_name': 'Taneja', 'district': 'X'}, '2': {'outlet_name': 'Hindustan', 'district': 'Y'}}
    rep = svc.build_scheme(S, billed, [], names, NOV_20, {})
    ws = load_workbook(io.BytesIO(exports.scheme_workbook(rep))).active
    rows = list(ws.iter_rows(min_row=5, values_only=True))
    assert [(r[0], r[-1]) for r in rows] == [('Taneja', 'On track'), ('Hindustan', 'Push')]
    assert rows[0][7] == 500000 and rows[0][11] == 59789

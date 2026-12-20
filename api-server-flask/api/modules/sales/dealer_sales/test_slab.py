# -*- encoding: utf-8 -*-
"""Dealer Slab Tracker rules (slab.build) and its Excel (exports.slab_workbook). With
SLAB_SAMPLE set to an Order vs Fulfilment export, the checks of the spec are run on it."""

import io
import os
from datetime import date

import pytest

from api.modules.sales.dealer_sales import slab as S

EB = [{'se_name': 'Arun Dixit', 'beat_name': 'Anmol_Agra'},
      {'se_name': 'Kamlesh Kumar', 'beat_name': 'Anmol_BAREILLY'},
      {'se_name': 'Kamlesh Kumar', 'beat_name': 'Anmol_Haldwani/Kicha'}]


def _l(oid, day, outlet, amount, state='accepted', beat='Anmol_Agra', sku='1', sku_name='Hinge',
       billed=0.0, ex=0.0, district='AGRA', employee='Arun Dixit'):
    return {'order_id': oid, 'order_date': day, 'order_state': state, 'outlet_name': outlet, 'beat': beat,
            'district': district, 'employee': employee, 'sku_id': sku, 'sku_name': sku_name,
            'order_amount': amount, 'fulfilled_amount': billed, 'fulfilled_ex_gst': ex}


def test_names_and_beats_are_cleaned():
    assert S.clean_name('  Ganpati   plywood ') == 'GANPATI PLYWOOD'
    assert S.clean_beat('Anmol_BAREILLY') == 'Bareilly'
    assert S.clean_beat('Anmol_UDHAM SINGH NAGAR') == 'Udham Singh Nagar'
    assert S.clean_beat('Anmol_Haldwani/Kicha') == 'Haldwani/Kicha'
    assert S.clean_beat('Anmol Meerut') == 'Meerut'
    assert S.clean_beat('') == ''


def test_gst_factor_is_the_skus_billed_median_else_dowel_5_else_18():
    lines = [_l('1', date(2026, 10, 1), 'A', 118, billed=118, ex=100),
             _l('2', date(2026, 10, 2), 'A', 118, billed=118, ex=100),
             _l('3', date(2026, 10, 3), 'A', 105, sku='2', billed=105, ex=100)]
    f = S.gst_factors(lines)
    assert round(f['1'], 4) == 1.18 and round(f['2'], 4) == 1.05
    assert S.gst_factor({'sku_id': '9', 'sku_name': 'Dowel 8mm'}, f) == (1.05, True)
    assert S.gst_factor({'sku_id': '9', 'sku_name': 'Hinge'}, f) == (1.18, True)


def test_slab_reached_is_the_highest_share_reached():
    assert S.slab_reached(149999, 0.30) is None
    assert S.slab_reached(150000, 0.30) == 500000
    assert S.slab_reached(300000, 0.30) == 1000000
    assert S.slab_reached(450000, 0.60) == 750000
    assert S.slab_reached(800000, 0.30) == 2500000


def _row(nov, dec, jan, latest):
    return S.dealer_row('X', {S.NOV: nov, S.DEC: dec, S.JAN: jan}, {}, latest)


def test_a_dealer_short_in_november_qualifies_in_december_or_january():
    r = _row(100000, 0, 0, date(2026, 12, 5))                  # Nov over, 20% of 5L: not yet
    assert (r['slab_label'], r['status']) == (S.NOT_QUALIFIED, '')
    r = _row(100000, 200000, 0, date(2026, 12, 20))            # 300,000 by Dec = 60% of 5L
    assert (r['slab_label'], r['qualified_in'], r['status']) == ('5L', 'Dec', S.ON_TRACK)
    r = _row(100000, 100000, 300000, date(2027, 2, 1))         # 500,000 by Jan = 100% of 5L
    assert (r['slab_label'], r['qualified_in'], r['status']) == ('5L', 'Jan', S.ACHIEVED)


def test_a_dealer_short_at_a_checkpoint_drops_to_the_slab_it_reached():
    r = _row(300000, 0, 0, date(2026, 12, 20))                 # Nov: 10L, December still running
    assert (r['slab_label'], r['qualified_in'], r['status']) == ('10L', 'Nov', S.ON_TRACK)
    r = _row(300000, 160000, 0, date(2027, 1, 5))              # 460,000 by Dec: 60% of 7.5L, not 10L
    assert (r['slab_label'], r['was_slab'], r['status']) == ('7.5L', '10L', 'On track (was 10L)')
    assert (r['dec_target'], r['dec_short'], r['jan_target']) == (450000.0, 0.0, 750000.0)
    r = _row(300000, 0, 0, date(2027, 2, 1))                   # reached nothing by Jan
    assert (r['slab_label'], r['status']) == (S.NOT_QUALIFIED, 'Missed (was 10L)')


def test_build_counts_orders_pre_gst_by_order_month_and_maps_by_latest_beat():
    lines = [
        # 177,000 incl. 18% -> 150,000 pre-GST in November: qualifies for 5L
        _l('10', date(2026, 11, 3), 'Ganpati  Plywood', 177000),
        # rejected: left out
        _l('11', date(2026, 11, 4), 'GANPATI PLYWOOD', 50000, state='rejected'),
        # December, a later order on another beat: the latest beat wins
        _l('12', date(2026, 12, 2), 'ganpati plywood', 59000, beat='Anmol_BAREILLY', district='BAREILLY'),
        # a beat nobody owns
        _l('13', date(2026, 11, 5), 'K R M', 11800, beat='Anmol_Unknown'),
        # excluded
        _l('14', date(2026, 11, 6), 'Talan Modulars', 1180000),
        # October: not a scheme month
        _l('15', date(2026, 10, 30), 'K R M', 99999),
    ]
    r = S.build(lines, EB)
    sheets = {s['name']: s for s in r['sheets']}
    assert list(sheets) == ['Arun Dixit', 'Kamlesh Kumar', S.UNMAPPED]
    g = sheets['Kamlesh Kumar']['dealers'][0]
    assert (g['dealer'], g['beat'], g['district']) == ('GANPATI PLYWOOD', 'Bareilly', 'BAREILLY')
    assert (g['nov'], g['dec'], g['slab_label']) == (150000.0, 50000.0, '5L')
    # cumulative: Nov + Dec 200,000 against 60% of 5L
    assert (g['to_dec'], g['dec_target'], g['dec_short'], g['jan_target']) == (200000.0, 300000.0, 100000.0, 500000.0)
    assert g['status'] == S.ON_TRACK                     # December still running on 2 Dec
    assert sheets['Arun Dixit']['count'] == 0
    assert [d['dealer'] for d in sheets[S.UNMAPPED]['dealers']] == ['K R M']
    assert sheets[S.UNMAPPED]['dealers'][0]['slab_label'] == S.NOT_QUALIFIED
    assert sheets[S.UNMAPPED]['dealers'][0]['dec_target'] is None
    rep = r['report']
    assert rep['excluded'] == [{'dealer': 'TALAN MODULARS', S.NOV: 1000000.0, S.DEC: 0.0, S.JAN: 0.0}]
    assert all(c['ok'] for c in rep['checks'])
    assert rep['totals_with_gst'][S.NOV] == 177000 + 11800          # counted lines, excluded left out
    assert rep['assumed_gst_lines'] == 4                            # nothing billed: every SKU assumed


def test_a_dealer_with_only_rejected_lines_is_reported():
    r = S.build([_l('1', date(2026, 11, 3), 'X', 11800, state='rejected')], EB)
    assert r['report']['all_rejected'] == [{'dealer': 'X', 'month': S.NOV, 'value': 10000.0}]
    assert all(s['count'] == 0 for s in r['sheets'])


def test_as_of_a_month_shows_where_dealers_stood_at_its_end():
    lines = [_l('10', date(2026, 11, 3), 'Ganpati Plywood', 118000),     # 100,000 pre-GST in Nov
             _l('11', date(2026, 12, 3), 'Ganpati Plywood', 236000),     # 200,000 in Dec
             _l('12', date(2026, 12, 20), 'K R M', 11800)]
    nov = S.build(lines, EB, as_of=S.NOV)
    (g,) = [d for s in nov['sheets'] for d in s['dealers'] if d['dealer'] == 'GANPATI PLYWOOD']
    assert (g['nov'], g['dec'], g['slab_label']) == (100000, 0, S.NOT_QUALIFIED)
    assert nov['latest_order_date'] == '2026-11-03' and nov['as_of'] == S.NOV
    assert [m['finished'] for m in nov['months']] == [True, False, False]
    assert not any(d['dealer'] == 'K R M' for s in nov['sheets'] for d in s['dealers'])
    now = S.build(lines, EB)
    (g,) = [d for s in now['sheets'] for d in s['dealers'] if d['dealer'] == 'GANPATI PLYWOOD']
    assert (g['slab_label'], g['qualified_in'], now['as_of']) == ('5L', 'Dec', None)


def test_net_ordered_and_placement_replace_order_value_and_beat_owner():
    lines = [_l('10', date(2026, 11, 3), 'Ganpati Plywood', 177000),       # 150,000 pre-GST ordered
             _l('11', date(2026, 11, 5), 'K R M', 11800, beat='')]
    r = S.build(lines, EB, net={'GANPATI PLYWOOD': {S.NOV: 140000}, 'K R M': {S.NOV: 10000}},
                placement={'GANPATI PLYWOOD': ('Shadab Alam', 'Agra'), 'K R M': (None, '')})
    assert [s['name'] for s in r['sheets']] == ['Arun Dixit', 'Kamlesh Kumar', 'Shadab Alam', 'Unmapped']
    (g,) = [s for s in r['sheets'] if s['name'] == 'Shadab Alam'][0]['dealers']
    assert (g['nov'], g['slab_label'], g['beat']) == (140000, S.NOT_QUALIFIED, 'Agra')
    assert r['report']['totals_with_gst'] is None and r['report']['net_ordered']
    assert all(c['ok'] for c in r['report']['checks'])


def test_shortfall_to_every_slab_at_each_checkpoint():
    r = _row(100000, 250000, 0, date(2026, 12, 20))
    assert r['short'][S.NOV] == {'5L': 50000, '7.5L': 125000, '10L': 200000, '25L': 650000}
    assert r['short'][S.DEC] == {'5L': 0, '7.5L': 100000, '10L': 250000, '25L': 1150000}    # 350,000 by Dec
    assert r['short'][S.JAN]['5L'] == 150000


def test_workbook_as_at_a_month_shows_that_checkpoint():
    from openpyxl import load_workbook
    from api.modules.sales.dealer_sales import exports as X
    lines = [_l('10', date(2026, 11, 3), 'Ganpati Plywood', 118000), _l('11', date(2026, 12, 3), 'Ganpati Plywood', 236000)]
    ws = load_workbook(io.BytesIO(X.slab_workbook(S.build(lines, EB, as_of=S.DEC))))['Arun Dixit']
    assert [c.value for c in ws[7]] == ['Dealer', 'Beat', 'Nov Net Ordered', 'Dec Net Ordered', 'Net Ordered up to Dec',
                                        'Shortfall to 5L (60%)', 'Shortfall to 7.5L (60%)', 'Shortfall to 10L (60%)',
                                        'Shortfall to 25L (60%)', 'Slab', 'Qualified In', 'Scheme Status']
    assert [c.value for c in ws[8]][2:7] == [100000, 200000, 300000, 0, 150000]       # 5L met


def test_workbook_layout():
    from openpyxl import load_workbook
    from api.modules.sales.dealer_sales import exports as X
    r = S.build([_l('10', date(2026, 11, 3), 'Ganpati Plywood', 177000),
                 _l('13', date(2026, 11, 5), 'K R M', 11800, beat='')], EB)
    wb = load_workbook(io.BytesIO(X.slab_workbook(r)))
    assert wb.sheetnames == ['Arun Dixit', 'Kamlesh Kumar', 'Unmapped']
    ws = wb['Arun Dixit']
    assert [ws.cell(row=i, column=1).value for i in range(1, 6)] == [
        'User', 'Nov Net Ordered (₹, pre-GST)', 'Dec Net Ordered (₹, pre-GST)', 'Jan Net Ordered (₹, pre-GST)', 'Dealers']
    assert [ws['B1'].value, ws['B2'].value, ws['B5'].value] == ['Arun Dixit', 150000, 1]
    assert [c.value for c in ws[7]][:10] == ['Dealer', 'Beat', 'Nov Net Ordered', 'Nov Shortfall to 5L',
                                           'Nov Shortfall to 7.5L', 'Nov Shortfall to 10L', 'Nov Shortfall to 25L',
                                           'Slab', 'Qualified In', 'Dec Net Ordered']
    assert [c.value for c in ws[8]][:3] == ['GANPATI PLYWOOD', 'Agra', 150000]
    un = wb['Unmapped']
    assert [c.value for c in un[7]][:5] == ['Dealer', 'Beat', 'District', 'Employee Name', 'Nov Net Ordered']
    assert un['J8'].value == 'Not qualified' and un['M8'].value == 10000 and un['N8'].value is None  # no December target


_SAMPLE = os.environ.get('SLAB_SAMPLE', '')


@pytest.mark.skipif(not _SAMPLE, reason='SLAB_SAMPLE not set')
def test_sample_report_passes_the_checks():
    from api.modules.sales.dealer_sales import parser as P
    with open(_SAMPLE, 'rb') as f:
        lines, _w, _span = P.parse(f.read(), _SAMPLE)
    r = S.build(lines, EB)
    assert all(c['ok'] for c in r['report']['checks'])
    names = [d['dealer'] for s in r['sheets'] for d in s['dealers']]
    assert len(names) == len(set(names))                           # no dealer on two sheets
    assert r['report']['billed_spot_check']['off_by_more_than_1'] == 0


def test_orders_over_a_months_share_count_towards_the_next():
    # November 200,000 (5L: 30% is 150,000), December 100,000: 300,000 = 60% by December
    row = _row(200000, 100000, 150000, date(2027, 1, 20))
    assert row['slab_label'] == '5L' and row['dec_short'] == 0.0
    assert (row['to_jan'], row['jan_short']) == (450000.0, 50000.0)

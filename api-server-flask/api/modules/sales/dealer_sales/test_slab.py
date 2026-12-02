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


def test_qualified_slab_is_the_highest_reached():
    assert S.qualified_slab(149999) is None
    assert S.qualified_slab(150000) == 500000
    assert S.qualified_slab(300000) == 1000000
    assert S.qualified_slab(800000) == 2500000


def test_status_by_months_finished():
    assert S.status(500000, 0, 0, date(2026, 12, 15)) == S.ON_TRACK
    assert S.status(500000, 10, 0, date(2027, 1, 5)) == S.MISSED          # December over, short
    assert S.status(500000, 0, 50, date(2027, 1, 20)) == S.ON_TRACK       # January still running
    assert S.status(500000, 0, 0, date(2027, 2, 1)) == S.ACHIEVED
    assert S.status(None, 0, 0, date(2027, 2, 1)) == ''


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
    assert (g['dec_target'], g['dec_short'], g['jan_target']) == (150000.0, 100000.0, 200000.0)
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


def test_workbook_layout():
    from openpyxl import load_workbook
    from api.modules.sales.dealer_sales import exports as X
    r = S.build([_l('10', date(2026, 11, 3), 'Ganpati Plywood', 177000),
                 _l('13', date(2026, 11, 5), 'K R M', 11800, beat='')], EB)
    wb = load_workbook(io.BytesIO(X.slab_workbook(r)))
    assert wb.sheetnames == ['Arun Dixit', 'Kamlesh Kumar', 'Unmapped']
    ws = wb['Arun Dixit']
    assert [ws.cell(row=i, column=1).value for i in range(1, 6)] == [
        'User', 'Nov order value (₹, pre-GST)', 'Dec order value (₹, pre-GST)', 'Jan order value (₹, pre-GST)', 'Dealers']
    assert [ws['B1'].value, ws['B2'].value, ws['B5'].value] == ['Arun Dixit', 150000, 1]
    assert [c.value for c in ws[7]][:9] == ['Dealer', 'Beat', 'Nov Order Value', 'Nov Shortfall to 5L',
                                           'Nov Shortfall to 7.5L', 'Nov Shortfall to 10L', 'Nov Shortfall to 25L',
                                           'Qualified Slab', 'Dec Order Value']
    assert [c.value for c in ws[8]][:3] == ['GANPATI PLYWOOD', 'Agra', 150000]
    un = wb['Unmapped']
    assert [c.value for c in un[7]][:5] == ['Dealer', 'Beat', 'District', 'Employee Name', 'Nov Order Value']
    assert un['J8'].value == 'Not qualified' and un['L8'].value is None   # no December target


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

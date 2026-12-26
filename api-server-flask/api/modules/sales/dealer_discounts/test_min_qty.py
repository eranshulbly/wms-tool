# -*- encoding: utf-8 -*-
"""Pack Size on Upload Orders (check._qty_issues): lines not billed in multiples
of their product's Pack Size, each with the quantity to bill."""
import pandas as pd

from api.modules.sales.dealer_discounts import check, service


def _inv(*lines):
    return pd.DataFrame([{'Source Doc': 'tax_invoice', 'Part #': c, 'Part Description': f'{c} name',
                          'Reserved Qty': q} for c, q in lines])


def _issues(monkeypatch, msq, *lines):
    monkeypatch.setattr(service, 'product_min_qty_map', lambda cid, codes: {k: v for k, v in msq.items() if k in codes})
    inv = _inv(*lines)
    return check._qty_issues(1, inv, sorted({c.upper() for c, _ in lines}))


def test_not_a_multiple_is_refused_with_the_next_multiple_up(monkeypatch):
    out = _issues(monkeypatch, {'SCR-1': 600.0}, ('SCR-1', 500), ('SCR-1', 1300))
    assert [(i['item_code'], i['applied'], i['allowed']) for i in out] == [
        ('SCR-1', '500', 'pack size 600: multiples of it only — bill 600'),
        ('SCR-1', '1,300', 'pack size 600: multiples of it only — bill 1,800')]
    assert all(i['check'] == 'Quantity' and i['unit'] == '' for i in out)


def test_multiples_pass_and_products_without_one_are_not_checked(monkeypatch):
    assert _issues(monkeypatch, {'SCR-1': 600.0}, ('SCR-1', 600), ('scr-1', 1800), ('OTHER', 7)) == []


def test_zero_is_refused(monkeypatch):
    out = _issues(monkeypatch, {'SCR-1': 600.0}, ('SCR-1', 0))
    assert out and out[0]['allowed'].endswith('bill 600')


def test_no_quantity_set_anywhere_checks_nothing(monkeypatch):
    assert _issues(monkeypatch, {}, ('SCR-1', 5)) == []


def test_refusal_message_names_what_is_wrong():
    q = [{'check': 'Quantity'}]
    d = [{'check': 'SD %'}]
    assert check._refusal_msg('INV-1', 'P', q).startswith('Wrong quantities on invoice INV-1 (P).')
    assert check._refusal_msg('INV-1', 'P', d).startswith('Wrong discounts applied on invoice INV-1 (P).')
    assert check._refusal_msg('INV-1', 'P', q + d).startswith('Wrong discounts and quantities on invoice INV-1')

# -*- encoding: utf-8 -*-
"""
Tests for the part-convertor apply (P1) and the WhatsApp bot backend (P2).

They boot the real app, which RUNS DDL against DB_NAME — so ONLY point them at a
throwaway database, never at a real one:

    DB_NAME=wms_bot_test  (see docs/WHATSAPP_PART_CONVERTOR_BOT.md, "Testing")

Every test creates its own rows; nothing depends on existing data.
"""

import base64
import io
import os
import tempfile
import time
from datetime import datetime, timedelta

assert os.environ.get('DB_NAME', '').endswith('_test'), \
    "refusing to run: DB_NAME must be a throwaway *_test database"

MEDIA_DIR = tempfile.mkdtemp(prefix='wa-media-')
os.environ['MEDIA_ROOT'] = MEDIA_DIR
os.environ['MEDIA_BACKEND'] = 'local'
os.environ['WA_BOT_ENABLED'] = '1'
os.environ['WA_BOT_SECRET'] = 'test-secret'
os.environ['WA_BOT_START_AT'] = '2000-01-01T00:00:00'

import openpyxl  # noqa: E402
import pytest  # noqa: E402

from api import app  # noqa: E402  (boots: runs DDL on the test DB)
from api.shared.db_manager import mysql_manager as db  # noqa: E402
from api.modules.fulfillment.order import part_convertor as pc  # noqa: E402
from api.modules.fulfillment.order import service_v1  # noqa: E402
from api.modules.fulfillment.convertor_bot import service as bot  # noqa: E402
from api.modules.fulfillment.convertor_bot import template  # noqa: E402

GROUP = '120363000000000001@g.us'
H = {'X-Bot-Secret': 'test-secret'}


# --------------------------------------------------------------------------- helpers

def q(sql, params=()):
    return db.execute_query(sql, params)


def x(sql, params=()):
    return db.execute_query(sql, params, fetch=False)


_seq = [int(time.time()) % 100000]


def uniq():
    _seq[0] += 1
    return _seq[0]


def make_user(status='active'):
    n = uniq()
    x("INSERT INTO users (name, email, status, role) VALUES (%s,%s,%s,'viewer')",
      (f"T{n}", f"t{n}@example.test", status))
    return q("SELECT id FROM users WHERE email = %s", (f"t{n}@example.test",))[0]['id']


def make_order(stage='submitted', photo=True, mime='image/jpeg', source='photo',
               submitted_at=None, uploaded_at=None):
    now = datetime.utcnow()
    with db.get_cursor() as c:
        c.execute(
            """INSERT INTO submitted_orders (dealer_id, status, source, dms_status, submitted_at,
                                             notes, created_at, updated_at)
               VALUES (1, 'submitted', %s, %s, %s, 'test order', %s, %s)""",
            (source, stage, submitted_at or now, now, now))
        oid = c.lastrowid
        c.execute("UPDATE submitted_orders SET order_number = %s WHERE submitted_order_id = %s",
                  (f"ORD-{oid:06d}", oid))
    if photo:
        add_photo(oid, mime=mime, uploaded_at=uploaded_at)
    return oid


def real_jpeg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (320, 200), (200, 180, 160)).save(buf, format='JPEG')
    return buf.getvalue()


def fill_template(xlsx_bytes, rows=(('P-1', 2), ('P-2', 5))):
    """What a group member does: open the bot's Excel, type the parts, save."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    for i, (p, n) in enumerate(rows, 2):
        ws.cell(row=i, column=1, value=p)
        ws.cell(row=i, column=2, value=n)
        ws.cell(row=i, column=3, value=f'desc {p}')
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def add_photo(oid, mime='image/jpeg', uploaded_at=None):
    ext = {'image/jpeg': '.jpg', 'image/heic': '.heic'}.get(mime, '.jpg')
    rel = f"orders/{oid}/{uniq()}{ext}"
    full = os.path.join(MEDIA_DIR, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'wb') as fh:
        fh.write(real_jpeg() if mime == 'image/jpeg' else b'not-decodable-photo')
    x("""INSERT INTO submitted_order_attachments (submitted_order_id, file_path, mime_type,
                                                  size_bytes, uploaded_at)
         VALUES (%s,%s,%s,10,%s)""",
      (oid, rel, mime, uploaded_at or datetime.utcnow() - timedelta(minutes=1)))


def stage_of(oid):
    return q("SELECT dms_status FROM submitted_orders WHERE submitted_order_id = %s", (oid,))[0]['dms_status']


def lines_of(oid):
    return q("SELECT sku_code, quantity FROM submitted_order_products WHERE submitted_order_id = %s "
             "ORDER BY submitted_order_product_id", (oid,))


def reject(oid, note='wrong part'):
    now = datetime.utcnow()
    x("DELETE FROM submitted_order_products WHERE submitted_order_id = %s", (oid,))
    x("UPDATE submitted_orders SET dms_status='re_submitted', reject_note=%s WHERE submitted_order_id=%s",
      (note, oid))
    x("INSERT INTO submitted_order_status_history (submitted_order_id, status, changed_at) "
      "VALUES (%s,'re_submitted',%s)", (oid, now))


def xlsx(rows=(('P-1', 2), ('P-2', 5))):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['S.NO.', 'PART#', 'QTY', 'DESC.', 'MRP'])
    for i, (p, n) in enumerate(rows, 1):
        ws.append([i, p, n, f'desc {p}', 10])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


ITEMS = [{'sku_code': 'P-1', 'quantity': 2, 'product_name': None, 'mrp': None}]


@pytest.fixture(scope='module')
def client():
    with app.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def configured_group():
    bot.set_state('bridge_groups', f'[{{"jid": "{GROUP}", "name": "Test group"}}]')
    bot.set_group(GROUP)
    yield


def drain(client):
    """Claim+ack everything due, so each test starts with an empty post queue."""
    for _ in range(500):
        r = client.post('/api/internal/wa/next', headers=H).get_json()
        if not r['post']:
            return
        client.post('/api/internal/wa/ack', headers=H,
                    json={'post_id': r['post']['post_id'], 'wa_message_id': f"old-{uniq()}"})


def next_post_for(client, oid):
    for _ in range(500):
        p = client.post('/api/internal/wa/next', headers=H).get_json()['post']
        if p is None:
            return None
        if p['order_id'] == oid:
            return p
        client.post('/api/internal/wa/ack', headers=H,
                    json={'post_id': p['post_id'], 'wa_message_id': f"other-{uniq()}"})
    return None


def inbound(client, msg_id, sender_pn, file_bytes=None, file_name='sheet.xlsx', **kw):
    data = {
        'wa_message_id': msg_id, 'group_jid': kw.pop('group_jid', GROUP),
        'sender_jid': kw.pop('sender_jid', sender_pn), 'sender_pn': sender_pn,
        'file_name': file_name, 'wa_sent_at': str(kw.pop('wa_sent_at', int(time.time()) + 5)),
    }
    data.update({k: str(v) for k, v in kw.items()})
    if file_bytes is not None:
        data['file'] = (io.BytesIO(file_bytes), file_name)
    r = client.post('/api/internal/wa/inbound', headers=H, data=data,
                    content_type='multipart/form-data')
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def member():
    """A random group member's phone JID. There is no allowlist: anyone may send."""
    return f"91{uniq() % 10**8 + 7 * 10**9}@s.whatsapp.net"


# --------------------------------------------------------------------------- P1: apply

def test_apply_submitted_to_ready_and_history():
    u = make_user()
    oid = make_order()
    r = pc.apply_part_convertor(oid, ITEMS, u)
    assert r == {'item_count': 1, 'previous_stage': 'submitted'}
    assert stage_of(oid) == 'ready'
    assert lines_of(oid) == [{'sku_code': 'P-1', 'quantity': 2}]
    assert q("SELECT changed_by FROM submitted_order_status_history WHERE submitted_order_id=%s "
             "AND status='ready'", (oid,))[0]['changed_by'] == u


def test_web_may_replace_at_ready_but_never_at_done():
    oid = make_order(stage='ready')
    pc.apply_part_convertor(oid, ITEMS, None)          # web path: any operator at ready
    x("UPDATE submitted_orders SET dms_status='done' WHERE submitted_order_id=%s", (oid,))
    with pytest.raises(pc.WrongStage) as e:
        pc.apply_part_convertor(oid, ITEMS, None)
    assert e.value.reason == 'done'


def test_bot_rule_only_same_converter_at_ready():
    a, b = make_user(), make_user()
    oid = make_order()
    pc.apply_part_convertor(oid, ITEMS, a, only_converter_may_replace=True)
    with pytest.raises(pc.WrongStage) as e:
        pc.apply_part_convertor(oid, ITEMS, b, only_converter_may_replace=True)
    assert e.value.reason == 'converted_by_other'
    pc.apply_part_convertor(oid, ITEMS + [{'sku_code': 'P-9', 'quantity': 1,
                                           'product_name': None, 'mrp': None}],
                            a, only_converter_may_replace=True)
    assert len(lines_of(oid)) == 2


def test_bot_cannot_touch_itemised_ready_order():
    oid = make_order(stage='ready', photo=False, source='itemised')
    with pytest.raises(pc.WrongStage):
        pc.apply_part_convertor(oid, ITEMS, make_user(), only_converter_may_replace=True)


def test_stale_file_refused_after_rejection():
    oid = make_order()
    sent = datetime.utcnow() - timedelta(minutes=5)
    reject(oid)
    with pytest.raises(pc.WrongStage) as e:
        pc.apply_part_convertor(oid, ITEMS, make_user(), file_sent_at_utc=sent)
    assert e.value.reason == 'changed_since'


def test_not_found():
    with pytest.raises(pc.OrderNotFound):
        pc.apply_part_convertor(987654321, ITEMS, None)


def test_app_patch_cannot_replace_lines_after_conversion():
    oid = make_order(stage='ready')
    with pytest.raises(service_v1.InvalidTransitionError):
        service_v1.update_order(oid, items=[{'sku_code': 'P-1', 'quantity_requested': 1}])
    # notes still editable
    service_v1.update_order(oid, notes='changed')


# --------------------------------------------------------------------------- P2: internal API auth

def test_internal_api_requires_secret(client):
    assert client.post('/api/internal/wa/tick', json={}).status_code == 403
    assert client.post('/api/internal/wa/next', headers={'X-Bot-Secret': 'nope'}).status_code == 403


def test_disabled_bot_answers_503_but_tick_works(client, monkeypatch):
    monkeypatch.setenv('WA_BOT_ENABLED', '0')
    assert client.post('/api/internal/wa/next', headers=H).status_code == 503
    r = client.post('/api/internal/wa/tick', headers=H,
                    json={'status': 'connected', 'groups': [{'jid': GROUP, 'name': 'Test group'}]})
    assert r.status_code == 200 and r.get_json() == {'group_jid': GROUP, 'enabled': False}


# --------------------------------------------------------------------------- P2: posting

def test_post_cycle_new_photo_update_and_reject(client):
    drain(client)
    oid = make_order()
    p = next_post_for(client, oid)
    assert p['kind'] == 'new' and p['send_as'] == 'document' and p['group_jid'] == GROUP
    assert p['file_name'].startswith(f"ORD-{oid:06d}") and p['file_name'].endswith('.xlsx')
    assert p['attachments'] == [] and 'Reply to this message' not in p['caption']
    assert f"ORD-{oid:06d}" in p['caption']
    sent = base64.b64decode(p['photo_b64'])
    ws = openpyxl.load_workbook(io.BytesIO(sent)).active
    assert [c.value for c in ws[1]][:4] == ['Part No', 'Quantity', 'Description / Part Name', 'MRP (₹)']
    assert f"ORD-{oid:06d}" in ws['F1'].value and len(ws._images) == 1
    assert template.order_number_in_file(sent) == oid
    # claimed -> not offered again before ack/expiry
    assert next_post_for(client, oid) is None
    client.post('/api/internal/wa/ack', headers=H, json={'post_id': p['post_id'], 'wa_message_id': 'M1'})
    assert next_post_for(client, oid) is None

    add_photo(oid)                                   # rep replaced the photo
    p2 = next_post_for(client, oid)
    assert p2['kind'] == 'photo_updated' and 'UPDATED' in p2['caption']
    client.post('/api/internal/wa/ack', headers=H, json={'post_id': p2['post_id'], 'wa_message_id': 'M2'})

    reject(oid, note='part 4 wrong')
    p3 = next_post_for(client, oid)
    assert p3['kind'] == 'resubmit' and 'REJECTED: part 4 wrong' in p3['caption']


def test_heic_goes_as_document(client):
    drain(client)
    oid = make_order(mime='image/heic')
    p = next_post_for(client, oid)
    # Pillow cannot decode it, so the Excel goes without the picture and the photo rides along.
    assert p['send_as'] == 'document' and p['file_name'].endswith('.xlsx')
    assert len(p['attachments']) == 1 and p['attachments'][0]['file_name'].endswith('.heic')
    assert p['attachments'][0]['send_as'] == 'document'


def test_orders_before_start_at_and_without_photo_are_not_posted(client, monkeypatch):
    drain(client)
    no_photo = make_order(photo=False)
    monkeypatch.setenv('WA_BOT_START_AT', (datetime.utcnow() + timedelta(days=1)).isoformat())
    old = make_order()
    assert next_post_for(client, old) is None
    monkeypatch.setenv('WA_BOT_START_AT', '2000-01-01T00:00:00')
    assert next_post_for(client, no_photo) is None


def test_failed_post_backoff_and_admin_retry(client):
    drain(client)
    oid = make_order()
    p = next_post_for(client, oid)
    client.post('/api/internal/wa/ack', headers=H, json={'post_id': p['post_id'], 'error': 'boom'})
    assert next_post_for(client, oid) is None        # backing off
    x("UPDATE wa_posts SET attempts = %s WHERE wa_post_id = %s", (bot.MAX_ATTEMPTS, p['post_id']))
    x("UPDATE wa_posts SET next_attempt_at = %s WHERE wa_post_id = %s",
      (datetime.utcnow() - timedelta(minutes=1), p['post_id']))
    assert next_post_for(client, oid) is None        # gave up
    assert any(f['wa_post_id'] == p['post_id'] for f in bot.admin_overview()['failed_posts'])
    bot.retry_post(p['post_id'])
    assert next_post_for(client, oid)['post_id'] == p['post_id']


def test_missing_photo_file_marks_failed(client):
    drain(client)
    oid = make_order()
    rel = q("SELECT file_path FROM submitted_order_attachments WHERE submitted_order_id=%s", (oid,))[0]['file_path']
    os.remove(os.path.join(MEDIA_DIR, rel))
    assert next_post_for(client, oid) is None
    row = q("SELECT status, error FROM wa_posts WHERE submitted_order_id=%s", (oid,))[0]
    assert row['status'] == 'failed' and 'missing' in row['error']


# --------------------------------------------------------------------------- P2: inbound

def _posted_order(client):
    drain(client)
    oid = make_order()
    p = next_post_for(client, oid)
    mid = f"POST-{uniq()}"
    client.post('/api/internal/wa/ack', headers=H, json={'post_id': p['post_id'], 'wa_message_id': mid})
    return oid, mid


def test_any_group_member_converts_and_retry_is_idempotent(client):
    phone = member()                              # never registered anywhere
    oid, post_mid = _posted_order(client)
    mid = f"IN-{uniq()}"
    r = inbound(client, mid, phone, xlsx(), quoted_message_id=post_mid, sender_name='Ravi')
    assert r == {'action': 'react', 'emoji': '✅'}
    assert stage_of(oid) == 'ready' and len(lines_of(oid)) == 2
    # history: converted by the bot (no WMS user)
    assert q("SELECT changed_by FROM submitted_order_status_history WHERE submitted_order_id=%s "
             "AND status='ready'", (oid,))[0]['changed_by'] is None
    # bridge retry of the same message: same answer, no second apply
    r2 = inbound(client, mid, phone, xlsx(rows=(('Z', 1),)), quoted_message_id=post_mid)
    assert r2 == r and len(lines_of(oid)) == 2
    st = bot.wa_status_for([oid])[oid]
    assert st['wa_post_status'] == 'sent'
    assert st['wa_converted_by'].startswith('Ravi (+91')
    recent = client.get('/api/orders/wa-conversions')
    assert recent.status_code in (400, 401, 403)            # needs a login
    recent = bot.conversion_log()
    assert any(f['order_number'] == f"ORD-{oid:06d}" and f['outcome'] == 'applied' for f in recent)


def test_same_sender_may_correct_until_downloaded(client):
    phone = member()
    oid, post_mid = _posted_order(client)
    assert inbound(client, f"I{uniq()}", phone, xlsx(), quoted_message_id=post_mid)['action'] == 'react'
    r = inbound(client, f"I{uniq()}", phone, xlsx(rows=(('P-7', 1),)), quoted_message_id=post_mid)
    assert r['action'] == 'react' and lines_of(oid) == [{'sku_code': 'P-7', 'quantity': 1}]


def test_web_converted_order_cannot_be_replaced_from_whatsapp(client):
    oid, post_mid = _posted_order(client)
    pc.apply_part_convertor(oid, ITEMS, make_user())        # web upload by a WMS user
    r = inbound(client, f"I{uniq()}", member(), xlsx(), quoted_message_id=post_mid)
    assert 'converted on the web' in r['text']


def test_inbound_refusals(client):
    phone, phone2 = member(), member()
    oid, post_mid = _posted_order(client)
    me = phone

    # not xlsx
    r = inbound(client, f"I{uniq()}", me, b'%PDF', file_name='x.pdf', quoted_message_id=post_mid)
    assert 'xlsx' in r['text']
    # no way to tell the order
    r = inbound(client, f"I{uniq()}", me, xlsx())
    assert 'Which order' in r['text']
    # two order numbers in the caption
    r = inbound(client, f"I{uniq()}", me, xlsx(), caption='ORD-000001 and ORD-000002')
    assert 'Which order' in r['text']
    # unreadable sheet
    r = inbound(client, f"I{uniq()}", me, b'not excel', quoted_message_id=post_mid)
    assert r['action'] == 'reply' and stage_of(oid) == 'submitted'
    # other group / own message: ignored
    assert inbound(client, f"I{uniq()}", me, xlsx(), quoted_message_id=post_mid,
                   group_jid='999@g.us') == {'action': 'none'}
    assert inbound(client, f"I{uniq()}", me, xlsx(), quoted_message_id=post_mid,
                   from_me='1') == {'action': 'none'}

    # converts; then someone else's file is refused
    assert inbound(client, f"I{uniq()}", me, xlsx(), quoted_message_id=post_mid,
                   sender_name='Ravi')['action'] == 'react'
    r = inbound(client, f"I{uniq()}", phone2, xlsx(), quoted_message_id=post_mid)
    assert 'already converted by Ravi' in r['text']
    # after download: refused for everyone
    x("UPDATE submitted_orders SET dms_status='done' WHERE submitted_order_id=%s", (oid,))
    r = inbound(client, f"I{uniq()}", me, xlsx(), quoted_message_id=post_mid)
    assert 'sent to DMS' in r['text']


def test_inbound_matching_fallbacks_and_lid_sender(client):
    lid = f"{uniq()}77777@lid"                   # WhatsApp hid this member's number
    oid1, _ = _posted_order(client)
    oid2, _ = _posted_order(client)
    oid3, _ = _posted_order(client)
    num1, num2, num3 = (f"ORD-{o:06d}" for o in (oid1, oid2, oid3))
    # caption, with sloppy formatting
    r = inbound(client, f"I{uniq()}", '', xlsx(), sender_jid=lid, caption=f"done {num1.lower().replace('-', ' ')}")
    assert r['action'] == 'react' and stage_of(oid1) == 'ready'
    # file name
    r = inbound(client, f"I{uniq()}", '', xlsx(), sender_jid=lid, file_name=f"{num2}.xlsx")
    assert r['action'] == 'react' and stage_of(oid2) == 'ready'
    # reply to a bot message we have no record of (lost ack): its caption carries the number
    r = inbound(client, f"I{uniq()}", '', xlsx(), sender_jid=lid, quoted_message_id='UNKNOWN',
                quoted_from_bot='1', quoted_caption=f"*{num3}*\nDealer: x")
    assert r['action'] == 'react' and stage_of(oid3) == 'ready'


def test_filled_template_is_matched_by_file_name_alone(client):
    drain(client)
    oid = make_order()
    p = next_post_for(client, oid)
    client.post('/api/internal/wa/ack', headers=H, json={'post_id': p['post_id'], 'wa_message_id': f"T{uniq()}"})
    other, other_post = _posted_order(client)
    filled = fill_template(base64.b64decode(p['photo_b64']), rows=(('20K710S', 2), ('20K211S', 1)))
    # Sent as a plain new message, even "replying" to another order's post: the file
    # name wins. A phone's " (1)" suffix does not matter.
    name = p['file_name'].replace('.xlsx', ' (1).xlsx')
    r = inbound(client, f"I{uniq()}", member(), filled, file_name=name, quoted_message_id=other_post)
    assert r == {'action': 'react', 'emoji': '✅'}
    assert stage_of(oid) == 'ready' and stage_of(other) == 'submitted'
    assert lines_of(oid) == [{'sku_code': '20K710S', 'quantity': 2}, {'sku_code': '20K211S', 'quantity': 1}]
    assert q("SELECT product_name FROM submitted_order_products WHERE submitted_order_id=%s "
             "ORDER BY submitted_order_product_id LIMIT 1", (oid,))[0]['product_name'] == 'desc 20K710S'


def test_renamed_template_is_matched_by_the_number_inside_it(client):
    drain(client)
    oid = make_order()
    p = next_post_for(client, oid)
    filled = fill_template(base64.b64decode(p['photo_b64']))
    r = inbound(client, f"I{uniq()}", member(), filled, file_name='Book1.xlsx')
    assert r['action'] == 'react' and stage_of(oid) == 'ready'
    # an unfilled template is refused with the parser's message, not applied
    oid2 = make_order()
    p2 = next_post_for(client, oid2)
    r = inbound(client, f"I{uniq()}", member(), base64.b64decode(p2['photo_b64']), file_name=p2['file_name'])
    assert r['action'] == 'reply' and stage_of(oid2) == 'submitted'


def test_template_file_name_is_safe():
    assert template.file_name_for('ORD-000050', 'Jai Hanuman Autoparts | AFM | Aonla') == \
        'ORD-000050 - Jai Hanuman Autoparts AFM Aonla.xlsx'
    assert template.file_name_for('ORD-000001', None) == 'ORD-000001.xlsx'
    assert template.file_name_for('ORD-000001', 'A/B:C*?"<>') == 'ORD-000001 - A B C.xlsx'


def test_reply_to_old_post_accepted_only_if_sent_after_change(client):
    oid, old_post = _posted_order(client)
    reject(oid)
    me = member()
    r = inbound(client, f"I{uniq()}", me, xlsx(), quoted_message_id=old_post,
                wa_sent_at=int(time.time()) - 600)
    assert 'changed' in r['text'] and stage_of(oid) == 're_submitted'
    r = inbound(client, f"I{uniq()}", me, xlsx(), quoted_message_id=old_post)
    assert r['action'] == 'react' and stage_of(oid) == 'ready'


# --------------------------------------------------------------------------- health / admin / helpers

def test_health_offline_when_heartbeat_stale(client):
    client.post('/api/internal/wa/tick', headers=H, json={'status': 'connected', 'groups': []})
    assert bot.health()['offline'] is False
    bot.set_state('bridge_heartbeat_at', (datetime.utcnow() - timedelta(minutes=10)).isoformat())
    h = bot.health()
    assert h['stale'] and h['offline']


def test_set_group_must_be_one_the_bot_is_in():
    with pytest.raises(bot.AdminError):
        bot.set_group('nope@g.us')


def test_sender_normalisation():
    assert bot.normalise_phone('+91 98123-45678') == '919812345678'
    assert bot.normalise_phone('098123 45678') == '919812345678'
    assert bot.normalise_phone('9812345678') == '919812345678'
    assert bot.jid_to_wa_id('919812345678:7@s.whatsapp.net') == '919812345678'
    assert bot.jid_to_wa_id('123@lid') == 'lid:123'
    assert bot.jid_to_wa_id('1203@g.us') is None
    assert bot.sender_ids('919812345678@s.whatsapp.net', '55@lid', None) == {'919812345678', 'lid:55'}
    assert bot.display_sender('Ravi', '919812345678@s.whatsapp.net') == 'Ravi (+919812345678)'
    assert bot.display_sender('', None, '55@lid') == 'a group member'

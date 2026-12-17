import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import {
  toNumber, extractDocument, extractText, quotedText, sameUser, splitSender, DiskQueue, loadEnvFile,
} from '../lib.js';

test('toNumber handles Long-like, string, number, null', () => {
  assert.equal(toNumber({ toNumber: () => 42 }), 42);
  assert.equal(toNumber('1733560000'), 1733560000);
  assert.equal(toNumber(7), 7);
  assert.equal(toNumber(null), 0);
  assert.equal(toNumber('x'), 0);
});

test('extractDocument unwraps document-with-caption', () => {
  const doc = { fileName: 'a.xlsx' };
  assert.equal(extractDocument({ documentMessage: doc }), doc);
  assert.equal(extractDocument({ documentWithCaptionMessage: { message: { documentMessage: doc } } }), doc);
  assert.equal(extractDocument({ conversation: 'hi' }), null);
  assert.equal(extractDocument(null), null);
});

test('quotedText reads image caption, doc caption, text', () => {
  assert.equal(quotedText({ imageMessage: { caption: '*ORD-000123*' } }), '*ORD-000123*');
  assert.equal(quotedText({ documentMessage: { caption: 'ORD-9' } }), 'ORD-9');
  assert.equal(quotedText({ extendedTextMessage: { text: 't' } }), 't');
  assert.equal(quotedText({ conversation: 'c' }), 'c');
  assert.equal(quotedText(undefined), '');
});

test('sameUser ignores device suffix but not server', () => {
  assert.ok(sameUser('919812345678:12@s.whatsapp.net', '919812345678@s.whatsapp.net'));
  assert.ok(!sameUser('919812345678@s.whatsapp.net', '919812345678@lid'));
  assert.ok(!sameUser(undefined, '1@lid'));
});

test('splitSender separates phone JID and LID in either order', () => {
  assert.deepEqual(splitSender('123@lid', '919812345678@s.whatsapp.net'),
    { pn: '919812345678@s.whatsapp.net', lid: '123@lid' });
  assert.deepEqual(splitSender('919812345678@s.whatsapp.net', '123@lid'),
    { pn: '919812345678@s.whatsapp.net', lid: '123@lid' });
  assert.deepEqual(splitSender('123@lid', undefined), { pn: null, lid: '123@lid' });
});

test('DiskQueue persists, orders by sent time, and removes', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'waq-'));
  const q = new DiskQueue(dir);
  q.put('B', { wa_message_id: 'B', wa_sent_at: 20 }, Buffer.from('xb'));
  q.put('A/../x', { wa_message_id: 'A/../x', wa_sent_at: 10 }, null);
  assert.ok(q.has('B'));
  const again = new DiskQueue(dir); // survives a "restart"
  assert.deepEqual(again.list().map((i) => i.wa_message_id), ['A/../x', 'B']);
  assert.equal(again.bytes('B').toString(), 'xb');
  assert.equal(again.list()[0].has_file, false);
  again.update('B', { attempts: 3 });
  assert.equal(again.list()[1].attempts, 3);
  again.remove('B');
  assert.ok(!again.has('B'));
  // ids cannot escape the queue directory
  assert.deepEqual(fs.readdirSync(dir).sort(), ['A____x.json']);
});

test('loadEnvFile does not override existing env', () => {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'env-')), '.env');
  fs.writeFileSync(f, '# c\nWA_T1=one\nWA_T2="two"\n');
  process.env.WA_T1 = 'preset';
  loadEnvFile(f);
  assert.equal(process.env.WA_T1, 'preset');
  assert.equal(process.env.WA_T2, 'two');
});

test('extractText reads plain and extended text, nothing else', () => {
  assert.equal(extractText({ conversation: 'HS-45-ZW' }), 'HS-45-ZW');
  assert.equal(extractText({ extendedTextMessage: { text: 'PLC-08-SC-AT' } }), 'PLC-08-SC-AT');
  assert.equal(extractText({ imageMessage: { caption: 'HS-45-ZW' } }), '');
  assert.equal(extractText(null), '');
});

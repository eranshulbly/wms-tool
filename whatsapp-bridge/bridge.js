// WMS WhatsApp bridge — a dumb transport between one WhatsApp group and the Flask
// backend. All decisions (what to post, which order a file belongs to, who may upload)
// are made by the backend's internal API (/api/internal/wa/*). This process holds no
// business state and never touches the database.
//
//   node bridge.js                 run
//   node bridge.js --pair 9198..   link this bridge to the bot's WhatsApp (pairing code)
//   node bridge.js --list-groups   print the groups the bot number is in, then exit
//
// Config: env vars or whatsapp-bridge/.env (see .env.example).
// Plan & edge cases: docs/WHATSAPP_PART_CONVERTOR_BOT.md

import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import pino from 'pino';
import makeWASocket, {
  DisconnectReason,
  useMultiFileAuthState,
  makeCacheableSignalKeyStore,
  fetchLatestWaWebVersion,
  downloadMediaMessage,
  normalizeMessageContent,
} from 'baileys';

import {
  loadEnvFile, toNumber, extractDocument, quotedText, sameUser, splitSender,
  sleep, jitter, DiskQueue,
} from './lib.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
loadEnvFile(path.join(HERE, '.env'));

const BACKEND_URL = (process.env.BACKEND_URL || 'http://127.0.0.1:3001').replace(/\/+$/, '');
const SECRET = process.env.WA_BOT_SECRET || '';
const AUTH_DIR = path.resolve(process.env.AUTH_DIR || path.join(HERE, '.wa-auth'));
const QUEUE_DIR = path.resolve(process.env.QUEUE_DIR || `${AUTH_DIR}-queue`);
const DRY_RUN = /^(1|true|yes|on)$/i.test(process.env.DRY_RUN || '');
const MAX_FILE_BYTES = 5 * 1024 * 1024; // the backend refuses anything bigger anyway
const MAX_MESSAGE_AGE_S = 48 * 3600;   // never act on old history
const MAX_FORWARD_ATTEMPTS = 10;       // then drop the message with an apology

const log = pino({ level: process.env.LOG_LEVEL || 'info' });
const waLog = pino({ level: 'warn' });

const args = process.argv.slice(2);
// The bot's own number: `--pair <number>`, or WA_BOT_PHONE from .env.
const PAIR_PHONE = args[0] === '--pair'
  ? (args[1] || process.env.WA_BOT_PHONE || '').replace(/\D/g, '').replace(/^(\d{10})$/, '91$1')
  : null;
const LIST_GROUPS = args[0] === '--list-groups';

if (!SECRET && !PAIR_PHONE && !LIST_GROUPS) {
  log.fatal('WA_BOT_SECRET is not set');
  process.exit(1);
}
if (args[0] === '--pair' && !PAIR_PHONE) {
  log.fatal('usage: node bridge.js --pair [bot phone number] (or set WA_BOT_PHONE in .env)');
  process.exit(1);
}

// ------------------------------------------------------------------------- state
let sock = null;
let status = 'connecting';           // connecting | connected | logged_out | not_paired
let groupJid = null;                 // from the backend (/tick)
let enabled = false;                 // backend WA_BOT_ENABLED
let groups = [];                     // [{jid, name}] the bot is a member of
let reconnectDelay = 2000;
let pairingRequested = false;

// Messages from before the bridge was first linked are history, not work. Recorded
// once, next to the auth state, so it survives restarts.
const SINCE_FILE = path.join(AUTH_DIR, 'bridge-since.txt');
function bridgeSince() {
  try {
    return Number(fs.readFileSync(SINCE_FILE, 'utf8')) || 0;
  } catch {
    return 0;
  }
}

const queue = new DiskQueue(QUEUE_DIR);

// ------------------------------------------------------------------------- backend
async function backend(pathname, { json, form, method = 'POST' } = {}) {
  const headers = { 'X-Bot-Secret': SECRET };
  let body;
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(json);
  } else if (form) {
    body = form;
  }
  const res = await fetch(`${BACKEND_URL}/api/internal/wa/${pathname}`, { method, headers, body });
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON error page */
  }
  return { status: res.status, data };
}

// ------------------------------------------------------------------------- groups
async function refreshGroups() {
  if (!sock || status !== 'connected') return;
  try {
    const all = await sock.groupFetchAllParticipating();
    groups = Object.values(all).map((g) => ({ jid: g.id, name: g.subject || '' }));
  } catch (e) {
    log.warn({ err: e.message }, 'could not fetch groups');
  }
}

// ------------------------------------------------------------------------- tick
async function tick() {
  try {
    const { status: code, data } = await backend('tick', {
      json: { status, bot_jid: sock?.user?.id || null, groups },
    });
    if (code === 200 && data) {
      if (data.group_jid !== groupJid) log.info({ group: data.group_jid }, 'configured group');
      groupJid = data.group_jid || null;
      enabled = !!data.enabled;
    } else {
      log.warn({ code, data }, 'tick rejected');
    }
  } catch (e) {
    log.warn({ err: e.message }, 'backend unreachable (tick)');
  }
}

// ------------------------------------------------------------------------- outbound
async function postLoop() {
  for (;;) {
    let wait = 10_000;
    try {
      if (!DRY_RUN && status === 'connected' && enabled && groupJid) {
        const { status: code, data } = await backend('next');
        if (code === 200 && data?.post) {
          await sendPost(data.post);
          wait = jitter(3_000, 10_000); // human pace, one at a time
        } else if (code !== 200) {
          wait = 30_000;
        }
      }
    } catch (e) {
      log.warn({ err: e.message }, 'post loop error');
      wait = 30_000;
    }
    await sleep(wait);
  }
}

async function sendPost(post) {
  const buf = Buffer.from(post.photo_b64, 'base64');
  const content =
    post.send_as === 'image'
      ? { image: buf, caption: post.caption, mimetype: post.mime_type }
      : { document: buf, mimetype: post.mime_type, fileName: post.file_name, caption: post.caption };
  try {
    // Extra files that go with the post (the order photo, when it could not be embedded
    // in the Excel). Sent first so the Excel, which people act on, is the latest message.
    for (const a of post.attachments || []) {
      const abuf = Buffer.from(a.b64, 'base64');
      await sock.sendMessage(
        post.group_jid,
        a.send_as === 'image'
          ? { image: abuf, caption: post.order_number, mimetype: a.mime_type }
          : { document: abuf, mimetype: a.mime_type, fileName: a.file_name, caption: post.order_number },
      );
    }
    const sent = await sock.sendMessage(post.group_jid, content);
    const id = sent?.key?.id;
    if (!id) throw new Error('WhatsApp returned no message id');
    await backend('ack', { json: { post_id: post.post_id, wa_message_id: id } });
    log.info({ order: post.order_number, kind: post.kind, id }, 'posted');
  } catch (e) {
    log.warn({ order: post.order_number, err: e.message }, 'post failed');
    await backend('ack', { json: { post_id: post.post_id, error: e.message } }).catch(() => {});
  }
}

// ------------------------------------------------------------------------- inbound
async function onMessages({ messages, type }) {
  if (type !== 'notify' && type !== 'append') return;
  for (const m of messages) {
    try {
      await captureMessage(m);
    } catch (e) {
      log.warn({ err: e.message, id: m?.key?.id }, 'could not capture message');
    }
  }
  drainQueue();
}

async function captureMessage(m) {
  const key = m.key || {};
  if (!groupJid || key.remoteJid !== groupJid || key.fromMe) return;
  const content = normalizeMessageContent(m.message);
  const doc = extractDocument(content);
  if (!doc) return; // text, photos, stickers… are not for the bot

  const sentAt = toNumber(m.messageTimestamp);
  const nowS = Math.floor(Date.now() / 1000);
  if (sentAt && (sentAt < bridgeSince() || nowS - sentAt > MAX_MESSAGE_AGE_S)) return;
  if (!key.id || queue.has(key.id)) return;

  let { pn, lid } = splitSender(key.participant, key.participantAlt);
  if (!pn && lid) {
    try {
      pn = (await sock.signalRepository?.lidMapping?.getPNForLID(lid)) || null;
    } catch {
      /* stays unresolved: the backend will list it as an unknown sender */
    }
  }

  const ctx = doc.contextInfo || {};
  const quotedContent = normalizeMessageContent(ctx.quotedMessage);
  const me = sock.user || {};
  const fileName = doc.fileName || '';
  const meta = {
    wa_message_id: key.id,
    group_jid: key.remoteJid,
    sender_jid: key.participant || '',
    sender_pn: pn || '',
    sender_lid: lid || '',
    sender_name: m.pushName || '',
    quoted_message_id: ctx.stanzaId || '',
    quoted_from_bot: !!ctx.participant && (sameUser(ctx.participant, me.id) || sameUser(ctx.participant, me.lid)),
    quoted_caption: quotedText(quotedContent),
    caption: doc.caption || '',
    file_name: fileName,
    mime_type: doc.mimetype || '',
    wa_sent_at: sentAt,
    // Enough of the original to quote it / react to it later, even after a restart.
    key: { remoteJid: key.remoteJid, id: key.id, participant: key.participant, fromMe: false },
    attempts: 0,
  };

  if (DRY_RUN) {
    log.info({ ...meta, key: undefined }, 'DRY_RUN: would forward this document');
    return;
  }

  // Only .xlsx under the size limit is worth downloading; anything else is forwarded
  // without bytes and the backend answers with the right message.
  const isXlsx = fileName.toLowerCase().endsWith('.xlsx') || /spreadsheetml\.sheet/.test(meta.mime_type);
  let bytes = null;
  if (isXlsx && toNumber(doc.fileLength) <= MAX_FILE_BYTES) {
    try {
      bytes = await downloadMediaMessage(m, 'buffer', {}, { logger: waLog, reuploadRequest: sock.updateMediaMessage });
    } catch (e) {
      log.warn({ err: e.message, id: key.id }, 'download failed');
      await sock.sendMessage(groupJid, { text: "Couldn't download that file — please send it again." }, { quoted: m });
      return;
    }
  }
  queue.put(key.id, meta, bytes);
}

let draining = false;
async function drainQueue() {
  if (draining || DRY_RUN) return;
  draining = true;
  try {
    for (const item of queue.list()) {
      if (status !== 'connected') break;
      if (item.retry_at && item.retry_at > Date.now()) continue;
      const ok = await forward(item);
      if (!ok) {
        const attempts = (item.attempts || 0) + 1;
        if (attempts >= MAX_FORWARD_ATTEMPTS) {
          // A message the backend keeps refusing must not block every file behind it.
          log.error({ id: item.wa_message_id, file: item.file_name }, 'giving up on inbound message');
          await act(item, { action: 'reply', text: "Sorry, I couldn't process this file. Please use the web upload." });
          queue.remove(item.wa_message_id);
          continue;
        }
        const delay = Math.min(60_000 * 2 ** Math.min(attempts, 5), 30 * 60_000);
        queue.update(item.wa_message_id, { attempts, retry_at: Date.now() + delay });
        break; // keep order: don't jump past a message the backend hasn't taken yet
      }
      queue.remove(item.wa_message_id);
    }
  } finally {
    draining = false;
  }
}

async function forward(item) {
  const form = new FormData();
  // sender_jid = participant as WhatsApp sent it; sender_pn / sender_lid = the phone and
  // anonymous-id forms when known. The backend matches its allowlist against all three.
  for (const k of ['wa_message_id', 'group_jid', 'sender_jid', 'sender_pn', 'sender_lid',
    'sender_name', 'quoted_message_id', 'quoted_caption', 'caption', 'file_name', 'mime_type']) {
    form.append(k, item[k] || '');
  }
  form.append('quoted_from_bot', item.quoted_from_bot ? '1' : '0');
  form.append('wa_sent_at', String(item.wa_sent_at || ''));
  const bytes = item.has_file ? queue.bytes(item.wa_message_id) : null;
  if (bytes) {
    form.append('file', new Blob([bytes], { type: item.mime_type || 'application/octet-stream' }), item.file_name || 'file.xlsx');
  }

  let res;
  try {
    res = await backend('inbound', { form });
  } catch (e) {
    log.warn({ err: e.message }, 'backend unreachable (inbound)');
    return false;
  }
  if (res.status !== 200 || !res.data) {
    log.warn({ code: res.status, data: res.data, id: item.wa_message_id }, 'inbound not accepted yet');
    return false;
  }
  await act(item, res.data);
  return true;
}

async function act(item, action) {
  const quoted = { key: item.key, message: { documentMessage: { fileName: item.file_name, caption: item.caption } } };
  try {
    if (action.action === 'react') {
      await sock.sendMessage(item.group_jid, { react: { text: action.emoji || '✅', key: item.key } });
    } else if (action.action === 'reply' && action.text) {
      await sock.sendMessage(item.group_jid, { text: action.text }, { quoted });
    }
    log.info({ id: item.wa_message_id, file: item.file_name, action: action.action }, 'inbound handled');
  } catch (e) {
    // The backend has recorded the outcome; a lost reaction is cosmetic.
    log.warn({ err: e.message, id: item.wa_message_id }, 'could not send reaction/reply');
  }
}

// ------------------------------------------------------------------------- socket
async function connect() {
  fs.mkdirSync(AUTH_DIR, { recursive: true });
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const { version } = await fetchLatestWaWebVersion().catch(() => ({ version: undefined }));

  if (!state.creds.registered && !PAIR_PHONE) {
    status = 'not_paired';
    log.error(`not linked to WhatsApp yet — run: node bridge.js --pair <bot phone number>`);
    return; // keep ticking so the admin screen shows "not paired"
  }

  // Everything older than the bridge's first start is history and is never acted on
  // (captureMessage checks this). Recorded BEFORE connecting, so the history WhatsApp
  // syncs right after linking is already "old". History sync itself must stay on:
  // Baileys needs it to learn phone<->LID mappings (disabling it destabilises sessions).
  if (!bridgeSince()) fs.writeFileSync(SINCE_FILE, String(Math.floor(Date.now() / 1000)));

  sock = makeWASocket({
    version,
    auth: { creds: state.creds, keys: makeCacheableSignalKeyStore(state.keys, waLog) },
    logger: waLog,
    markOnlineOnConnect: false,
    syncFullHistory: false,
  });

  sock.ev.on('creds.update', saveCreds);
  sock.ev.on('messages.upsert', onMessages);
  sock.ev.on('groups.upsert', () => refreshGroups());
  sock.ev.on('groups.update', () => refreshGroups());

  sock.ev.on('connection.update', async (u) => {
    const { connection, lastDisconnect, qr } = u;

    if (qr && PAIR_PHONE && !pairingRequested && !state.creds.registered) {
      pairingRequested = true;
      try {
        const code = await sock.requestPairingCode(PAIR_PHONE);
        // Single greppable line; a new one is printed each time the previous code expires.
        console.log(`PAIRING_CODE=${code} at ${new Date().toISOString()}`);
      } catch (e) {
        log.error({ err: e.message }, 'could not get a pairing code');
      }
    }

    if (connection === 'open') {
      status = 'connected';
      reconnectDelay = 2000;
      log.info({ me: sock.user?.id }, 'connected');
      await refreshGroups();
      if (PAIR_PHONE) {
        console.log('PAIRED_OK — stop this process and start the bridge normally (pm2).');
      }
      if (LIST_GROUPS) {
        for (const g of groups) console.log(`${g.jid}\t${g.name}`);
        process.exit(0);
      }
      await tick();
      drainQueue();
    }

    if (connection === 'close') {
      const code = lastDisconnect?.error?.output?.statusCode;
      if (PAIR_PHONE && !state.creds.registered) {
        // Pairing not completed: the code just shown is dead (timed out, or the attempt
        // was rejected). Clear the half-made session and print a fresh code.
        log.warn({ code }, 'pairing attempt ended without linking — issuing a new code');
        fs.rmSync(AUTH_DIR, { recursive: true, force: true });
        pairingRequested = false;
        setTimeout(() => connect().catch((e) => log.error({ err: e.message }, 're-pair failed')), 2000);
        return;
      }
      if (code === DisconnectReason.loggedOut) {
        status = 'logged_out';
        log.error('WhatsApp logged this bridge out — re-pair with --pair (see runbook)');
        await tick();
        return; // do not reconnect: it would just fail again
      }
      status = 'connecting';
      log.warn({ code, retryInMs: reconnectDelay }, 'connection closed, reconnecting');
      setTimeout(() => connect().catch((e) => log.error({ err: e.message }, 'reconnect failed')), reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 2, 5 * 60_000);
    }
  });
}

// ------------------------------------------------------------------------- main
async function main() {
  log.info({ backend: BACKEND_URL, auth: AUTH_DIR, queue: QUEUE_DIR, dryRun: DRY_RUN }, 'starting');
  await connect();
  if (PAIR_PHONE || LIST_GROUPS) return; // one-shot modes: no loops

  await tick();
  setInterval(tick, 30_000);
  setInterval(refreshGroups, 10 * 60_000);
  setInterval(() => drainQueue(), 30_000); // retries of anything the backend didn't take
  postLoop();
}

main().catch((e) => {
  log.fatal({ err: e.message }, 'bridge crashed');
  process.exit(1);
});

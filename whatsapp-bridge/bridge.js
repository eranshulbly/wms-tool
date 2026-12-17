// Ebco WhatsApp bridge — a dumb transport between one WhatsApp group and the Flask
// backend, for the TAT bot: someone sends a product code in the group, the backend works
// out the answer from TAT Check, and this process sends it back as a reply to that
// message. Whether a message is a code, and what to say, is decided by the backend
// (/api/internal/wa/*, api/modules/sales/tat_bot). This process holds no business state
// and never touches the database.
//
// Adapted from Hero's part-convertor bridge (same transport: Baileys, pairing, queue);
// this one reads text messages instead of files, and posts nothing of its own.
//
// Polls: when the backend offers close matches as a poll, this process sends it and keeps
// its options on disk (POLL_DIR). A tap on an option is forwarded to the backend as if the
// voter had typed that code, and the answer is sent as a reply to the poll.
//
//   node bridge.js                 run
//   node bridge.js --pair 9198..   link this bridge to the bot's WhatsApp (pairing code)
//   node bridge.js --list-groups   print the groups the bot number is in, then exit
//
// Config: env vars or whatsapp-bridge/.env (see .env.example).

import path from 'node:path';
import fs from 'node:fs';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import pino from 'pino';
import makeWASocket, {
  DisconnectReason,
  useMultiFileAuthState,
  makeCacheableSignalKeyStore,
  fetchLatestWaWebVersion,
  normalizeMessageContent,
} from 'baileys';

import {
  loadEnvFile, toNumber, extractText, splitSender, sleep, jitter, DiskQueue,
} from './lib.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
loadEnvFile(path.join(HERE, '.env'));

const BACKEND_URL = (process.env.BACKEND_URL || 'http://127.0.0.1:3001').replace(/\/+$/, '');
const SECRET = process.env.WA_BOT_SECRET || '';
const AUTH_DIR = path.resolve(process.env.AUTH_DIR || path.join(HERE, '.wa-auth'));
const QUEUE_DIR = path.resolve(process.env.QUEUE_DIR || `${AUTH_DIR}-queue`);
const POLL_DIR = path.resolve(process.env.POLL_DIR || `${AUTH_DIR}-polls`);
const POLL_KEEP_S = 3 * 24 * 3600;     // taps on a poll older than this get no answer
const DRY_RUN = /^(1|true|yes|on)$/i.test(process.env.DRY_RUN || '');
const MAX_TEXT = 500;                  // a code query is short; longer is chat
const MAX_MESSAGE_AGE_S = 2 * 3600;    // a stock question hours old is not worth answering
const MAX_FORWARD_ATTEMPTS = 8;        // then drop the message (logged)

const log = pino({ level: process.env.LOG_LEVEL || 'info' });
const waLog = pino({ level: process.env.WA_LOG_LEVEL || 'warn' }); // the WhatsApp library's own log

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

// Messages from before the bridge was first linked are history, not questions. Recorded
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

// ------------------------------------------------------------------------- polls
// One <poll message id>.json per poll sent: the group, its options and the poll message
// itself (to quote it in the answer). Old ones are pruned at start.
fs.mkdirSync(POLL_DIR, { recursive: true });
const pollFile = (id) => path.join(POLL_DIR, `${String(id).replace(/[^A-Za-z0-9_-]/g, '_')}.json`);

function savePoll(sent, groupJidOfPoll, options) {
  const content = sent?.message?.pollCreationMessageV3 || sent?.message?.pollCreationMessage;
  if (!sent?.key?.id || !content) return;
  fs.writeFileSync(pollFile(sent.key.id), JSON.stringify({
    id: sent.key.id,
    group_jid: groupJidOfPoll,
    options,
    sent_at: Math.floor(Date.now() / 1000),
    quote: {
      key: { remoteJid: groupJidOfPoll, id: sent.key.id, fromMe: true },
      message: { pollCreationMessageV3: { name: content.name, options: content.options, selectableOptionsCount: 1 } },
    },
  }));
}

function loadPoll(id) {
  try {
    return JSON.parse(fs.readFileSync(pollFile(id), 'utf8'));
  } catch {
    return null;
  }
}

function prunePolls() {
  const cutoff = Math.floor(Date.now() / 1000) - POLL_KEEP_S;
  for (const f of fs.readdirSync(POLL_DIR)) {
    const p = loadPoll(f.replace(/\.json$/, ''));
    if (!p || p.sent_at < cutoff) fs.rmSync(path.join(POLL_DIR, f), { force: true });
  }
}

const sha256hex = (s) => crypto.createHash('sha256').update(String(s)).digest('hex');

// A tap on a poll option: Baileys has already decrypted it (it keeps the secret of every
// poll it sends); the vote lists the SHA-256 of each chosen option's name.
function onMessageUpdates(updates) {
  for (const { key, update } of updates || []) {
    for (const pu of update?.pollUpdates || []) {
      try {
        capturePollVote(key, pu);
      } catch (e) {
        log.warn({ err: e.message, poll: key?.id }, 'could not capture poll vote');
      }
    }
  }
  drainQueue();
}

function capturePollVote(pollKey, pu) {
  const poll = loadPoll(pollKey?.id);
  const voteKey = pu.pollUpdateMessageKey || {};
  const chosen = (pu.vote?.selectedOptions || []).map((h) => Buffer.from(h).toString('hex'));
  log.debug({ poll: pollKey?.id, known: !!poll, vote: voteKey.id, chosen: chosen.length }, 'poll vote seen');
  if (!poll || !enabled || poll.group_jid !== groupJid || voteKey.fromMe) return;
  if (!chosen.length || !voteKey.id || queue.has(voteKey.id)) return; // a vote taken back
  const code = poll.options.find((o) => sha256hex(o) === chosen[0]);
  if (!code) return;
  const sentAt = Math.floor(toNumber(pu.senderTimestampMs) / 1000) || Math.floor(Date.now() / 1000);
  if (sentAt - poll.sent_at > POLL_KEEP_S) return;

  const { pn } = splitSender(voteKey.participant, voteKey.participantAlt);
  queue.put(voteKey.id, {
    wa_message_id: voteKey.id,
    group_jid: poll.group_jid,
    sender_jid: voteKey.participant || '',
    sender_pn: pn || '',
    sender_name: '',
    text: code,
    wa_sent_at: sentAt,
    quote: poll.quote, // answer as a reply to the poll
    attempts: 0,
  }, null);
}

// ------------------------------------------------------------------------- backend
async function backend(pathname, json) {
  const res = await fetch(`${BACKEND_URL}/api/internal/wa/${pathname}`, {
    method: 'POST',
    headers: { 'X-Bot-Secret': SECRET, 'Content-Type': 'application/json' },
    body: JSON.stringify(json),
  });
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
    const { status: code, data } = await backend('tick', { status, bot_jid: sock?.user?.id || null, groups });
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

// ------------------------------------------------------------------------- inbound
async function onMessages({ messages, type }) {
  // LOG_LEVEL=debug shows every message WhatsApp hands over, to trace one that got no answer.
  for (const m of messages) {
    log.debug({ type, jid: m?.key?.remoteJid, id: m?.key?.id, fromMe: !!m?.key?.fromMe,
      stub: m?.messageStubType || null, kinds: Object.keys(m?.message || {}) }, 'message seen');
  }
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
  if (!enabled || !groupJid || key.remoteJid !== groupJid || key.fromMe) return;
  const text = extractText(normalizeMessageContent(m.message)).trim();
  if (!text || text.length > MAX_TEXT) return; // photos, files, stickers, long chat: not for the bot

  const sentAt = toNumber(m.messageTimestamp);
  const nowS = Math.floor(Date.now() / 1000);
  if (sentAt && (sentAt < bridgeSince() || nowS - sentAt > MAX_MESSAGE_AGE_S)) return;
  if (!key.id || queue.has(key.id)) return;

  const { pn } = splitSender(key.participant, key.participantAlt);
  const meta = {
    wa_message_id: key.id,
    group_jid: key.remoteJid,
    sender_jid: key.participant || '',
    sender_pn: pn || '',
    sender_name: m.pushName || '',
    text,
    wa_sent_at: sentAt,
    // Enough of the original to quote it later, even after a restart.
    key: { remoteJid: key.remoteJid, id: key.id, participant: key.participant, fromMe: false },
    attempts: 0,
  };
  queue.put(key.id, meta, null);
}

let draining = false;
async function drainQueue() {
  if (draining) return;
  draining = true;
  try {
    for (const item of queue.list()) {
      if (status !== 'connected') break;
      if (item.retry_at && item.retry_at > Date.now()) continue;
      if (item.wa_sent_at && Math.floor(Date.now() / 1000) - item.wa_sent_at > MAX_MESSAGE_AGE_S) {
        queue.remove(item.wa_message_id); // too old to be worth answering now
        continue;
      }
      const ok = await forward(item);
      if (!ok) {
        const attempts = (item.attempts || 0) + 1;
        if (attempts >= MAX_FORWARD_ATTEMPTS) {
          log.error({ id: item.wa_message_id }, 'giving up on inbound message');
          queue.remove(item.wa_message_id);
          continue;
        }
        const delay = Math.min(30_000 * 2 ** Math.min(attempts, 5), 15 * 60_000);
        queue.update(item.wa_message_id, { attempts, retry_at: Date.now() + delay });
        break; // keep order: answer questions in the order they were asked
      }
      queue.remove(item.wa_message_id);
    }
  } finally {
    draining = false;
  }
}

async function forward(item) {
  let res;
  try {
    res = await backend('inbound', {
      wa_message_id: item.wa_message_id,
      group_jid: item.group_jid,
      sender_jid: item.sender_jid,
      sender_pn: item.sender_pn,
      sender_name: item.sender_name,
      text: item.text,
    });
  } catch (e) {
    log.warn({ err: e.message }, 'backend unreachable (inbound)');
    return false;
  }
  if (res.status !== 200 || !res.data) {
    log.warn({ code: res.status, data: res.data, id: item.wa_message_id }, 'inbound not accepted yet');
    return false;
  }
  const text = res.data.action === 'reply' ? res.data.text || '' : '';
  const polls = res.data.action === 'reply' && Array.isArray(res.data.polls) ? res.data.polls : [];
  if (!text && !polls.length) return true; // ordinary chat

  if (DRY_RUN) {
    log.info({ id: item.wa_message_id, asked: item.text, reply: text, polls }, 'DRY_RUN: would reply');
    return true;
  }
  const quoted = item.quote || { key: item.key, message: { conversation: item.text } };
  // What was already sent is recorded on the queue item, so a retry after a failure
  // sends only the rest, never the same message twice.
  let done = item.sent || 0; // parts sent: the text (if any) first, then each poll
  const parts = [...(text ? [{ text }] : []), ...polls.map((p) => ({ poll: p }))];
  for (let i = done; i < parts.length; i++) {
    await sleep(jitter(800, 2500)); // human pace
    try {
      if (parts[i].text) {
        await sock.sendMessage(item.group_jid, { text: parts[i].text }, { quoted });
      } else {
        const p = parts[i].poll;
        const sent = await sock.sendMessage(item.group_jid,
          { poll: { name: p.name, values: p.options, selectableCount: 1 } }, { quoted });
        savePoll(sent, item.group_jid, p.options);
      }
    } catch (e) {
      log.warn({ err: e.message, id: item.wa_message_id }, 'could not send reply');
      if (i > done) queue.update(item.wa_message_id, { sent: i });
      return false; // the backend stored the reply; a retry sends the rest
    }
  }
  log.info({ id: item.wa_message_id, asked: item.text, polls: polls.length }, 'answered');
  return true;
}

// ------------------------------------------------------------------------- socket
async function connect() {
  fs.mkdirSync(AUTH_DIR, { recursive: true });
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const { version } = await fetchLatestWaWebVersion().catch(() => ({ version: undefined }));

  if (!state.creds.registered && !PAIR_PHONE) {
    status = 'not_paired';
    log.error('not linked to WhatsApp yet — run: node bridge.js --pair <bot phone number>');
    return; // keep ticking so the backend knows it is not paired
  }

  // Everything older than the bridge's first start is history and is never answered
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
  sock.ev.on('messages.update', onMessageUpdates);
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
        log.error('WhatsApp logged this bridge out — re-pair with --pair');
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

  prunePolls();
  await tick();
  setInterval(tick, 30_000);
  setInterval(refreshGroups, 10 * 60_000);
  setInterval(() => drainQueue(), 15_000); // retries of anything the backend didn't take
}

main().catch((e) => {
  log.fatal({ err: e.message }, 'bridge crashed');
  process.exit(1);
});

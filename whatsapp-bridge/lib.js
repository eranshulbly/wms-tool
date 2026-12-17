// Pure helpers for bridge.js (adapted from Hero's part-convertor bridge) — no WhatsApp socket, no network — so they can be unit
// tested (test/lib.test.js) without a phone.

import fs from 'node:fs';
import path from 'node:path';

/** Minimal .env loader (KEY=VALUE lines, # comments). Existing env vars win. */
export function loadEnvFile(file) {
  if (!fs.existsSync(file)) return;
  for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
    if (!m || line.trim().startsWith('#')) continue;
    let v = m[2];
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) {
      v = v.slice(1, -1);
    }
    if (process.env[m[1]] === undefined) process.env[m[1]] = v;
  }
}

/** Long | number | string | null -> number (seconds). */
export function toNumber(v) {
  if (v === null || v === undefined) return 0;
  if (typeof v === 'number') return v;
  if (typeof v === 'object' && typeof v.toNumber === 'function') return v.toNumber();
  const n = Number(String(v));
  return Number.isFinite(n) ? n : 0;
}

/** The document inside a message, unwrapping 'document with caption'. */
export function extractDocument(content) {
  if (!content) return null;
  return (
    content.documentMessage ||
    content.documentWithCaptionMessage?.message?.documentMessage ||
    null
  );
}

/** The typed text of a message: plain, or with a link preview / reply ('extended'). */
export function extractText(content) {
  if (!content) return '';
  return content.conversation || content.extendedTextMessage?.text || '';
}

/** Caption/text of a quoted message, whatever its type. */
export function quotedText(content) {
  if (!content) return '';
  const doc = extractDocument(content);
  return (
    content.imageMessage?.caption ||
    doc?.caption ||
    content.extendedTextMessage?.text ||
    content.conversation ||
    ''
  );
}

/** Bare user part of a JID: '9198...:3@s.whatsapp.net' -> '9198...', with server. */
export function jidUser(jid) {
  if (!jid) return null;
  const [user, server] = String(jid).split('@');
  return { user: user.split(':')[0], server: server || '' };
}

export function sameUser(a, b) {
  const x = jidUser(a);
  const y = jidUser(b);
  return !!(x && y && x.user && x.user === y.user && x.server === y.server);
}

/** Split a sender into phone JID and LID, whichever WhatsApp gave us. */
export function splitSender(participant, participantAlt) {
  const isLid = (j) => !!j && String(j).endsWith('@lid');
  let pn = null;
  let lid = null;
  for (const j of [participant, participantAlt]) {
    if (!j) continue;
    if (isLid(j)) lid = lid || j;
    else pn = pn || j;
  }
  return { pn, lid };
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const jitter = (minMs, maxMs) => minMs + Math.floor(Math.random() * (maxMs - minMs));

/**
 * Tiny durable FIFO on disk: one <id>.json (+ optional <id>.bin) per inbound message,
 * so files received while the backend is down survive a bridge restart.
 */
export class DiskQueue {
  constructor(dir) {
    this.dir = dir;
    fs.mkdirSync(dir, { recursive: true });
  }

  _safe(id) {
    return String(id).replace(/[^A-Za-z0-9_-]/g, '_');
  }

  has(id) {
    return fs.existsSync(path.join(this.dir, `${this._safe(id)}.json`));
  }

  put(id, meta, bytes) {
    const base = path.join(this.dir, this._safe(id));
    if (bytes) fs.writeFileSync(`${base}.bin`, bytes);
    // meta last: an entry only "exists" once its bytes are fully on disk.
    fs.writeFileSync(`${base}.json.tmp`, JSON.stringify({ ...meta, has_file: !!bytes }));
    fs.renameSync(`${base}.json.tmp`, `${base}.json`);
  }

  list() {
    return fs
      .readdirSync(this.dir)
      .filter((f) => f.endsWith('.json'))
      .map((f) => {
        try {
          return JSON.parse(fs.readFileSync(path.join(this.dir, f), 'utf8'));
        } catch {
          return null;
        }
      })
      .filter(Boolean)
      .sort((a, b) => (a.wa_sent_at || 0) - (b.wa_sent_at || 0));
  }

  bytes(id) {
    const p = path.join(this.dir, `${this._safe(id)}.bin`);
    return fs.existsSync(p) ? fs.readFileSync(p) : null;
  }

  update(id, patch) {
    const p = path.join(this.dir, `${this._safe(id)}.json`);
    const cur = JSON.parse(fs.readFileSync(p, 'utf8'));
    fs.writeFileSync(`${p}.tmp`, JSON.stringify({ ...cur, ...patch }));
    fs.renameSync(`${p}.tmp`, p);
  }

  remove(id) {
    const base = path.join(this.dir, this._safe(id));
    for (const f of [`${base}.json`, `${base}.bin`]) {
      try {
        fs.unlinkSync(f);
      } catch {
        /* already gone */
      }
    }
  }
}

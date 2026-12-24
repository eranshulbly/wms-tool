// Every time of day the server stores is UTC (Python utcnow, MySQL in UTC), but most come
// back without a zone ('2026-12-24T10:04:20'), and the browser then reads them as local
// time, 5½ hours early. Each API response passes through here: a time with no zone is taken
// as UTC and rewritten in IST ('2026-12-24T15:34:20+05:30'), so new Date() and plain string
// slicing both give IST. Flask's own 'Thu, 24 Dec 2026 10:04:20 GMT' is rewritten the same
// way. A time of exactly 00:00:00 is a date with no time (uploaded reports' dates): left as is.

const NAIVE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(\.\d+)?$/;
const GMT = /^[A-Z][a-z]{2}, \d{2} [A-Z][a-z]{2} \d{4} (\d{2}):(\d{2}):(\d{2}) GMT$/;
const IST_MS = 330 * 60 * 1000;
const pad = (n) => String(n).padStart(2, '0');

const istString = (ms) => {
  const d = new Date(ms + IST_MS);
  return (
    `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}` +
    `T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}+05:30`
  );
};

export const toIst = (s) => {
  let m = NAIVE.exec(s);
  if (m) {
    if (m[4] === '00' && m[5] === '00' && m[6] === '00') return s;
    return istString(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]));
  }
  m = GMT.exec(s);
  if (m) {
    if (m[1] === '00' && m[2] === '00' && m[3] === '00') return s;
    const ms = Date.parse(s);
    return Number.isNaN(ms) ? s : istString(ms);
  }
  return s;
};

const isPlain = (v) => Object.prototype.toString.call(v) === '[object Object]';

const walk = (v, depth = 0) => {
  if (depth > 30) return v;
  if (typeof v === 'string') return v.length >= 19 && v.length <= 32 ? toIst(v) : v;
  if (Array.isArray(v)) {
    for (let i = 0; i < v.length; i += 1) v[i] = walk(v[i], depth + 1);
  } else if (isPlain(v)) {
    Object.keys(v).forEach((k) => {
      v[k] = walk(v[k], depth + 1);
    });
  }
  return v;
};

// axios response interceptor: JSON bodies only (downloads come as Blob / ArrayBuffer).
export const istResponse = (response) => {
  if (response && (Array.isArray(response.data) || isPlain(response.data))) walk(response.data);
  return response;
};

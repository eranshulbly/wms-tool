# WhatsApp Part-Convertor Bot — plan & handoff

> **Status (2026-12-16):** BUILT, tested, committed on `main`, and **LIVE on Hero**.
> Bot number **+91 92582 32936**; no sender allowlist (anyone in the group may send files).
> Bridge runs under pm2 as `wms-wa-bridge`. Deployment state and runbook: §13. Decisions: §12.
> In progress: the bot sends an **Excel template with the order photo** instead of a bare photo (§14).
> **Branch:** `main` (Hero deployment, `warehub.duckdns.org`). The same code ships to every deployment.
> **Last updated:** 2026-12-16
>
> Any AI/dev picking this up: read this whole file first. As you work, update the
> **Status** line, the **phase checklist (§10)** and the **decision log (§12)**.
> Don't assume answers to new questions: ask the user and log the answer in §12.

---

## 1. Goal

Add one step between **Order Tracking → Submitted Orders** and the
**part-convertor upload**:

1. A photo order lands in Submitted Orders.
2. The bot posts the order photo + details into **this deployment's** WhatsApp
   group (about 10 people).
3. A team member converts the photo into a part-convertor sheet (`.xlsx`) and
   **replies to the bot's message** with that file.
4. The bot applies the file exactly as the web upload does. The order moves to
   **Download DMS** (`dms_status='ready'`), and the bot reacts ✅.

Expected volume: up to about 100 orders/day. **The web upload stays as a fallback.**

**One deployment = one company = one WhatsApp group** (decided 2026-12-07). Each
deployment (Hero, Cadila, Castrol, …) runs its own backend, DB and bridge, and is
configured with exactly one group. There is no company → group mapping.

## 2. Chosen transport: unofficial WhatsApp Web bridge (Baileys)

Decided 2026-12-07 by the user, after comparing:

- **A. Meta Groups API.** Rejected: capped at about 8 members including the bot
  (the team is 10), needs an Official Business Account, and can't join an existing group.
- **C. Meta Cloud API one-to-one.** Rejected: there's no shared group view.
- **B. WhatsApp Web bridge.** Chosen.

**Accepted risk:** this breaks WhatsApp's terms, so the number can be banned without
warning. Mitigations:

- a **dedicated SIM and phone** (the user has one);
- internal groups only;
- human-paced sending;
- the web upload stays fully functional;
- bridge health is shown in the web UI.

**Why Baileys:** the boxes have **no Docker** and run under memory pressure. WAHA
and Evolution API are Docker-first, and whatsapp-web.js needs headless Chromium
(several hundred MB). Baileys is a plain Node library over a WebSocket, uses about
100 MB, and runs under pm2. Node 22 is already on the box via nvm.

## 3. Current flow on `main` (verified from code, 2026-12-07)

| Step | Code |
|---|---|
| App creates a photo order → `submitted_orders`, `source='photo'`, `dms_status='submitted'`, no lines. `submitted_at` uses **`now_local()` (IST)** | `POST /api/v1/orders/photo` → `service_v1.create_photo_order` |
| The photo can come in the same request **or later**, and can be **replaced** while app `status='submitted'` (`clear_attachments` + `add_attachment`, so a new `attachment_id`) | `POST /api/v1/orders/<id>/photo` (`V1OrderPhotoReplace`) |
| Photo types: JPEG, PNG, **HEIC**, WebP, at most 12 MB. Stored as-is under `MEDIA_ROOT` | `api/shared/media.py` |
| The app can PATCH lines / dealer / notes while app `status='submitted'`. **It never checks `dms_status`** | `PATCH /api/v1/orders/<id>` → `service_v1.update_order` |
| Itemised and manual-web orders start at `dms_status='ready'`, so they never reach Submitted Orders | `service_v1.create_order`, `SubmittedOrderManualCreate` |
| Submitted Orders tab = `dms_status IN ('submitted','re_submitted')` | `GET /api/orders/submitted` |
| Part-convertor upload: parse, replace the lines, `dms_status='ready'`, clear `reject_note`, write history. **No dms_status check**; its docstring says re-upload replaces lines on purpose. Uses `datetime.utcnow()` | `POST /api/orders/submitted/<id>/part-convertor`; parser is `dms.parse_part_convertor()` (`.xlsx` only, `wb.active` sheet, PART# + QTY required) |
| DMS download: allocates `temp_inventory`, stamps `dms_quantity`, `dms_status='done'` | `SubmittedOrderDmsFile` |
| Reject (from ready/done): clear the lines, `re_submitted` + `reject_note` | `SubmittedOrderReject` |
| `mysql_manager.get_cursor()` = one connection, one transaction, committed at the end, so `SELECT … FOR UPDATE` works inside it | `api/shared/db_manager.py` |

## 4. Architecture

```
 Android app ──► Flask (pm2, 127.0.0.1:<port>) ◄── HTTP on localhost + shared secret ──► whatsapp-bridge (Node + Baileys, pm2)
                  │ all logic + state                                                       │ dumb transport, no DB access
                  ▼                                                                         ▼
               MySQL (this deployment's DB)                                         this deployment's WhatsApp group
```

**Flask owns all logic and state, and the bridge is a dumb transport.** The bridge
never touches the DB (the RDS cap is 60 connections, shared). It does three things:

1. **Poll** `/next` for posts, send them, and `/ack` with the WhatsApp message ID.
2. **Forward** `.xlsx` documents from the configured group to `/inbound`, then carry
   out Flask's answer (react or reply).
3. **Tick**: heartbeat + connection state + the list of groups the bot is in (for
   the admin group picker). The response carries the configured group JID.

Flask never calls out to WhatsApp, so the single gunicorn process never waits on it.

### 4.1 Deciding what to post: derived from state, not events

An order is postable when all of these hold:

- `dms_status IN ('submitted','re_submitted')`
- it has ≥ 1 attachment
- a group is configured and the bot is enabled
- `submitted_at >= WA_BOT_START_AT` (only new orders, decided)
- no `wa_posts` row exists for its current `post_key`

`post_key = "<latest attachment_id>:<latest re_submitted history id or 0>"`.

| Trigger | Result | Caption prefix |
|---|---|---|
| New photo order | post once | (none) |
| Photo replaced in the app | re-post (decided) | `📸 UPDATED photo` |
| Rejected from Download DMS | re-post (decided) | `🔁 REJECTED: <reject_note>` |

### 4.2 Matching an inbound file to its order

1. The quoted message ID matches `wa_posts.wa_message_id` (any round of that order).
2. Otherwise, the **quoted message was sent by the bot** and its caption contains
   `ORD-\d+` (covers a post whose ack was lost, E7).
3. Otherwise, exactly one `ORD-\d+` appears in the file's caption, then in the file
   name. Normalise it: `ORD-123` and `ord 000123` both mean `ORD-000123`.
4. No match, or several different ORD numbers → reply "Which order is this? Reply
   to the order message, or put ORD-000123 in the caption."

### 4.3 Checks before applying (in order; each failure gets a short quoted reply)

1. **Duplicate** `wa_message_id`: return the **stored** outcome again (so the bridge
   re-sends the ✅/reply if it crashed before sending it), and don't re-apply.
2. Not from the configured group, or sent by the bot itself (`fromMe`) → ignore.
3. **No sender check** (decided 2026-12-07, replacing the allowlist): every member of
   the group may send. Group membership on WhatsApp is the access control. The
   sender is recorded by WhatsApp identity (phone and/or LID + display name) in
   `wa_inbound`, and shown as "Ravi (+91…)".
4. Not `.xlsx`, or larger than 5 MB → "Please send the part-convertor as .xlsx."
5. Order not matched → §4.2 step 4.
6. **Stage rule** (under `SELECT … FOR UPDATE`, decided Q1):
   - `submitted` / `re_submitted` → apply.
   - `ready` (converted, DMS file not downloaded) → apply **only if it was converted
     via WhatsApp (history `changed_by` NULL) by the same WhatsApp number/LID** (the
     latest `applied` row in `wa_inbound`). Otherwise reply "ORD-000123 was already
     converted by Ravi (+91…)", or "…converted on the web by <WMS user>" for a web
     conversion. Itemised orders are always refused.
   - `done` (DMS downloaded) → always refuse: "already sent to DMS, use Reject on the web."
7. **Stale round** (decided Q4): if the file's WhatsApp send time is **earlier**
   than the order's latest rejection or photo update, refuse: "ORD-000123 changed
   since this file was sent, reply to the latest post." Otherwise accept, even
   if it quoted an older post.
8. Parse error → the parser's message.
9. Apply → react ✅ on the file. History `changed_by` = **NULL** (the bot); who
   actually sent it is in `wa_inbound` and shown in the UI.

**No claiming** (decided): the first valid file wins.
**No ✅ on the group post when converted via the web** (decided Q2).
**No text follow-up binding** (decided Q6): after "which order?", the person
resends the file as a reply to the order post or with the ORD number in the caption.

**Same stage rule on the web upload:** it may replace at `submitted`,
`re_submitted` and `ready` (by any web user, as today). It's **refused at `done`**,
which is the bug fix; the operator uses Reject.

## 5. Backend changes (Flask)

### 5.1 Refactor (P1, ship first)

- New `apply_part_convertor(order_id, items, changed_by, source)` in the order
  module's service layer. It holds the body of `SubmittedOrderPartConvertor.post`,
  plus `SELECT … FOR UPDATE` on the order row and the stage guard. It raises typed
  errors (`OrderNotFound`, `WrongStage`).
- The web endpoint becomes a thin wrapper around it. The UI shows its new 409.
- **App PATCH guard (decided Q5):** `service_v1.update_order` refuses to replace
  `items` unless `dms_status IN ('submitted','re_submitted')`, with a clear error
  the app can show (409). Notes, dealer and delivery-date edits stay as they are.

### 5.2 New module `api/modules/fulfillment/convertor_bot/`

`schema.py`, `service.py`, `router_internal.py`, `router_admin.py`, registered in
`api/routes/__init__.py`. **No `%` anywhere in the DDL or its comments (it
crash-loops boot).**

| Table | Purpose |
|---|---|
| ~~`wa_senders`~~ | **Removed** (no allowlist). The first Hero deploy created it empty; it's unused and can be dropped |
| `wa_posts` | `submitted_order_id`, `post_key`, `kind` (`new`/`photo_updated`/`resubmit`), `status` (`claimed`/`sent`/`failed`), `attempts`, `wa_message_id`, `claimed_at`, `sent_at`, `error`. UNIQUE(`submitted_order_id`,`post_key`), INDEX(`wa_message_id`) |
| `wa_inbound` | `wa_message_id` UNIQUE, `sender_wa_id`, `submitted_order_id`, `outcome`, `reply_json` (stored answer, for replay), `detail`, `wa_sent_at`, `received_at` |
| `wa_bot_state` | key/value: `group_jid`, `group_name`, `bridge_status`, `bridge_heartbeat_at`, `bridge_groups` (JSON), `bot_wa_id` |

### 5.3 Internal API (bridge ↔ Flask), under `/api/internal/wa/`

All routes need the `X-Bot-Secret` header (`hmac.compare_digest` against
`WA_BOT_SECRET`). They return 503 when `WA_BOT_ENABLED` is off.

| Route | Purpose |
|---|---|
| `POST /next` | Claim up to N posts: `post_id`, caption, photo bytes (base64), mime type, and `send_as` (`image` for JPEG/PNG, `document` otherwise, E9). A claim older than 5 minutes with no ack can be claimed again |
| `POST /ack` | `{post_id, wa_message_id}` → `sent`; `{post_id, error}` → `failed`, retried with backoff, given up after N attempts (shown in the UI) |
| `POST /inbound` | multipart: `file`, `wa_message_id`, `group_jid`, `sender_wa_id`, `sender_pn` (if known), `quoted_message_id`, `quoted_from_bot`, `quoted_caption`, `caption`, `file_name`, `wa_sent_at` → `{action:'react'|'reply'|'none', …}` |
| `POST /tick` | `{status, bot_wa_id, groups:[{jid,name}]}` → returns `{group_jid}` |

**Security:** nginx proxies all of `/api/` publicly, and through nginx
`remote_addr` is 127.0.0.1 too, **so an IP check is worthless and the secret is
mandatory.** Also add `location /api/internal/ { return 404; }` to each vhost
(hand-maintained; keep certbot's blocks intact). The bridge calls gunicorn directly.

### 5.4 Admin API (WhatsApp Bot tab)

Uses the same admin guard as `/api/admin/users`:

- `GET /api/admin/wa-bot`: status, heartbeat, the groups the bot is in, the
  configured group, senders, unknown senders, failed posts.
- `PUT /api/admin/wa-bot/group` `{group_jid}`
- `POST` / `PATCH` / `DELETE /api/admin/wa-bot/senders[/<id>]`
- `POST /api/admin/wa-bot/posts/<id>/retry`

### 5.5 Submitted Orders API additions

- `GET /api/orders/submitted`: adds per-order `wa_posted_at`, `wa_kind`,
  `wa_post_failed`, `wa_converted_by`, `wa_converted_at`.
- `GET /api/orders/wa-bot-health` → `{enabled, status, heartbeat_at, stale}`. Stale
  means the heartbeat is more than 2 minutes old.

### 5.6 Configuration (each deployment's `.env`, never shipped)

`WA_BOT_ENABLED` (default off), `WA_BOT_SECRET`, `WA_BOT_START_AT` (**IST local
time**, because `submitted_at` is `now_local()`). The group is chosen in Admin.

## 6. Frontend changes (React)

1. **Admin Controls → "WhatsApp Bot" tab** (`react-ui/src/views/admin/tabs/WhatsAppBot.js`,
   registered in `AdminControls.js`):
   - status card;
   - group dropdown (the groups the bot is in);
   - **recent files** (last 25: sender, file, order, result). There's no senders
     table, since anyone in the group may send;
   - unknown senders with a "map to user" button;
   - failed posts with retry.
2. **Submitted Orders** (`views/warehouse/SubmittedOrders.js`):
   - offline / logged-out banner;
   - per-order badges: posted / re-posted / post failed / converted by X via WhatsApp;
   - shows the new 409.

## 7. Group behaviour

| Situation | Bot behaviour |
|---|---|
| New photo order | Photo + `ORD-000123 · <Dealer> · <Warehouse> · <notes, trimmed>` + "↩️ Reply with the part-convertor .xlsx" |
| Photo replaced / rejected | Re-post with `📸 UPDATED photo` / `🔁 REJECTED: <note>` |
| Valid file | ✅ reaction on the file |
| Failure in §4.3 | Short reply quoting the file |
| Digest | None (decided) |
| Pacing | One at a time, random 3–10 s gap |

## 8. Bridge (`whatsapp-bridge/` at repo root, Node + Baileys)

- Env: `BACKEND_URL`, `WA_BOT_SECRET`, `AUTH_DIR` (outside the repo, never
  committed, **one per deployment**), `DRY_RUN`. pm2 app per deployment (for
  example `wms-wa-bridge`, `cadila-wa-bridge`) with an explicit `interpreter: node`.
- Pairing via pairing code (`node bridge.js --pair <phone>`); no QR needed.
- Handles both live (`notify`) and catch-up (`append`) message upserts, so files
  sent while the bridge was offline are still processed (E20). Idempotency lives in Flask.
- Downloads the media before calling `/inbound`. If the download fails, it replies
  "Couldn't download the file, please resend" (E19).
- Reconnects with backoff. On logout it stops retrying and ticks `logged_out`.
- If Flask is down, inbound is kept in an on-disk retry queue in `AUTH_DIR`'s
  sibling directory, and posting pauses (E21).
- `.gitignore`: `whatsapp-bridge/node_modules`, any auth directory.

## 9. Edge-case catalogue

Status: **H** = handled by the design above, **Q** = needs your decision (§11),
**K** = known limitation, documented.

### Posting

| # | Case | Handling | |
|---|---|---|---|
| E1 | Order created, photo arrives minutes later (or never) | Not postable until an attachment exists. Never posted if there's no photo (web-only) | H |
| E2 | Photo replaced after posting | New post_key → `📸 UPDATED` re-post. Replies to the old post: see Q4 | H/Q |
| E3 | Order converted on the web before the bot posts it | No longer postable; nothing is posted | H |
| E4 | Order converted on the web **after** it was posted | The group doesn't know, so someone may duplicate the work. A late file gets "already converted". Optional ✅ on the post: Q2 | Q |
| E5 | Rejected → re-posted. Rejected again later | Each rejection = a new history row = a new post_key = a new re-post | H |
| E6 | Itemised order rejected → `re_submitted` with no photo | No attachment, so not posted; web-only | H |
| E7 | Bridge sends, then crashes before the ack → a duplicate post after the claim expires | Rare. Both messages carry the ORD number in their captions; a reply to the un-acked one still matches through §4.2 step 2 | H |
| E8 | Photo file missing from disk | The post fails with an error and shows as "post failed" in the UI with retry. The web still works | H |
| E9 | HEIC / WebP photo | Sent as a **document** (WhatsApp only shows JPEG/PNG inline, and Pillow can't decode HEIC) | H |
| E10 | Bot removed from the group, group deleted, or members-only-admins setting | Send fails → "post failed" + the admin status shows "bot not in configured group" | H |
| E11 | Long notes / odd characters in the caption | Trim the caption to about 900 characters; plain text only | H |
| E12 | A large burst (bridge back after hours down, or 30 orders in 10 minutes) | Paced queue; about 100 posts take roughly 10 minutes. Order: oldest first | H |
| E13 | The app PATCHes the dealer or notes after posting | Caption goes stale; not re-posted (the web shows the truth). Lines: see Q5 | K/Q |

### Inbound files

| # | Case | Handling | |
|---|---|---|---|
| E14 | **WhatsApp hides phone numbers in groups** (sender appears as a LID, an anonymous `…@lid` ID, not a phone) | The bridge sends the phone when Baileys can resolve it, plus the LID. The allowlist accepts either. Unresolved senders appear under *unknown senders* in Admin with one-click "map to user" | H |
| E15 | Phone formats (+91, 0-prefix, spaces) | Normalised to digits with the country code; default country 91 | H |
| E16 | Reply quotes a non-bot message (another person's photo or chat) | Falls through to the caption / file-name ORD lookup | H |
| E17 | Several files in one go (album) for one order | Each is a separate message. First valid one applies; the rest get "already converted" (or replace, per Q1) | H/Q |
| E18 | `.xls` / `.csv` / photo of the sheet / Google Sheets link | Reply "send .xlsx". Text messages are ignored entirely | H |
| E19 | Media download fails (old message, expired media key) | Reply "couldn't download, please resend" | H |
| E20 | Files sent while the bridge was offline | Processed on reconnect (catch-up upserts), in order | H |
| E21 | Flask restarting (deploy) during an inbound | The bridge retries from its on-disk queue; Flask is idempotent on the message ID | H |
| E22 | Bridge crashes after Flask applied, before ✅ | On retry Flask returns the stored outcome, so ✅ is sent then. No double apply | H |
| E23 | Web upload and WhatsApp file for the same order at the same moment | `SELECT … FOR UPDATE`; the second waits, then sees the new stage → refused | H |
| E24 | Two different people send files for the same order | First wins; the second gets "already converted by X" | H |
| E25 | Sender realises the sheet was wrong and sends a fix (order now `ready`, not yet downloaded) | Depends on the stage rule | **Q1** |
| E26 | File replying to a post from **before** a rejection or photo update | Could be a corrected sheet or a stale one | **Q4** |
| E27 | Message deleted for everyone / caption edited after the bot applied it | Ignored; no undo. Undo = Reject on the web | K |
| E28 | Bot asks "which order?", and the person replies with text `ORD-000123` | Bind the earlier file, or require a resend? | **Q6** |
| E29 | Sheet has unknown part numbers | Accepted (product_id NULL), same as the web | H |
| E30 | Sheet has several tabs | Only the active sheet is read, same as the web | K |
| E31 | Someone types on the bot phone itself | Treated as the bot (`fromMe`) → ignored. Rule: nobody uses the bot phone for chat | K |
| E32 | ~~Mapped WMS user lacks the part-convertor role~~ | Moot: no allowlist, anyone in the group may send | — |

### Operations

| # | Case | Handling | |
|---|---|---|---|
| E33 | Number banned / logged out | Banner on Submitted Orders + admin status; the web continues. Re-pair a new SIM, add it to the group, re-select the group in Admin | H |
| E34 | Bot phone offline for about 14 days → linked session expires | Same as E33. Runbook: open WhatsApp on the bot phone weekly | K |
| E35 | `WA_BOT_ENABLED` off while the bridge runs | Internal API returns 503 → the bridge idles and the banner hides | H |
| E36 | Timezone mix (`now_local` IST vs `utcnow`) | `WA_BOT_START_AT` compared in IST; the bot's own timestamps use `now_local()` | H |
| E37 | Several deployments on one box (Hero + Cadila; EBCO + Castrol) | One pm2 bridge per deployment, each with its own `AUTH_DIR`, secret and backend port. Number per deployment: **Q3** | Q |
| E38 | Box memory | About 100 MB per bridge. Note this in the deploy runbook; deploy outside frontend builds | K |
| E39 | Group changed in Admin while posts are in flight | Posts are claimed with the group at claim time; old-group replies still map by message ID | H |
| E40 | Media/photo privacy: dealer names and order photos go to WhatsApp | Accepted (internal group) | K |
| E41 | First pairing syncs **old** group history, so the bot would answer every old .xlsx in the group | Bridge turns history sync off (`shouldSyncHistoryMessage: () => false`), ignores messages from before its first connection (`bridge-since.txt` in `AUTH_DIR`), and ignores anything older than 48h | H |
| E42 | One inbound message the backend keeps rejecting (for example a 500) blocks the bridge's queue | After 10 forward attempts the bridge drops it and replies "please use the web upload" | H |
| E43 | A converter-match check on an itemised order (no "ready" history row) | Refused: "already itemised in the app" (a bug the tests caught: it used to crash) | H |

## 10. Phases / checklist

- [x] **P0** Main decisions (§12)
- [x] **P0b** Edge-case decisions Q1–Q7 (§12)
- [x] **P1** `order/part_convertor.py` `apply_part_convertor` (row lock + stage rule + bot rules); web route is a thin wrapper (409 on `done`); `service_v1.update_order` refuses item edits outside Submitted Orders (also under a row lock); the UI refreshes on 409
- [x] **P2** `convertor_bot/` (`schema.py`, `service.py`, `router_internal.py`, `router_admin.py`); `media.read_bytes()`; `whatsapp` field on `GET /api/orders/submitted`
- [x] **P3** `whatsapp-bridge/` (`bridge.js`, `lib.js`, tests, `.env.example`, `ecosystem.config.cjs`). Baileys **7.1.1** API checked against its type definitions. **Not yet run against real WhatsApp**
- [x] **P4** Admin Controls → **WhatsApp Bot** tab (`views/admin/tabs/WhatsAppBot.js`); Submitted Orders banner + WhatsApp column
- [~] **P5** Hero: code deployed (bot off), env written, nginx `/api/internal/` → 404, bridge deps installed. **Remaining: §13 go-live runbook**
- [~] **P6** This doc + `AI_CONTEXT.md` updated. `docs/DATABASE_SCHEMA.md` / `deployment.md` not yet
- [ ] Commit the work on `main` (nothing committed yet). Note: the working tree also carries the **`fc_entity_stock.company_id` fresh-DB DDL fix** (cherry-picked from castrolMain `068ddd4`, staged), needed to boot a fresh test DB; it's a no-op on existing DBs

### Testing

**Testing rule:** never upload test data to production. The backend tests boot the real
app, **which runs DDL**, so they refuse to run unless `DB_NAME` ends in `_test`.

```bash
# throwaway DB on the local dev MySQL container (wms_mysql)
docker exec wms_mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -e "DROP DATABASE IF EXISTS wms_bot_test; CREATE DATABASE wms_bot_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci; GRANT ALL ON wms_bot_test.* TO \"wms_user\"@\"%\";"'
# run (from api-server-flask/, Git Bash); DB_PASS / SECRET_KEY taken from the wms_backend container env
docker run --rm --network wms-tool_db_network -v "$(pwd -W):/app" -w /app \
  -e DB_HOST=mysql_db -e DB_NAME=wms_bot_test -e DB_USERNAME=wms_user -e DB_PASS=... -e SECRET_KEY=... \
  wms-tool-backend:latest sh -c "pip install -q pytest; python -m pytest tests_wa_bot -q"
# bridge helpers (no WhatsApp needed)
cd whatsapp-bridge && node --test test/lib.test.js
```

Result 2026-12-07: **22/22 backend, 7/7 bridge**. The first runs caught two real bugs
(a `GREATEST()` string/datetime comparison in the stale-file check, and a crash on
itemised orders), both fixed.

## 11. Open questions

None. Q1–Q7 were answered on 2026-12-07; see §12. In §9, every **Q** row is now
resolved as follows:

- **E4:** no ✅ on the post for web conversions.
- **E13 / E17 / E25:** see the stage rule in §4.3 check 6.
- **E26:** §4.3 check 7.
- **E28:** resend the file.
- **E32:** no role check.
- **E37:** one SIM per deployment.

Add new questions here, ask the user, and move the answers to §12.

## 12. Decision log

| Date | Decision |
|---|---|
| 2026-12-07 | Transport = option B (unofficial bridge); library = Baileys. §2 |
| 2026-12-07 | Flask owns logic and state, the bridge is a dumb transport; posting is derived from state. §4 |
| 2026-12-07 | The web upload stays as the fallback; the shared apply function gains a stage guard. §5.1 |
| 2026-12-07 | Dedicated SIM + phone for the bot |
| 2026-12-07 | ~~One group per company with mapping in Admin~~ → **superseded**: each company has its own deployment, and **each deployment has exactly one group**, chosen in Admin. No company mapping; the "wrong company group" check is removed |
| 2026-12-07 | Photo orders only |
| 2026-12-07 | Rejected orders and replaced photos are **re-posted** |
| 2026-12-07 | ~~Senders = allowlist mapped to WMS users~~ → **superseded the same day: no allowlist; every group member may send the converted file.** Converter recorded by WhatsApp identity; history `changed_by` NULL. Q1's "same converter" = same WhatsApp number/LID |
| 2026-12-08 | The "who sent what" list moved out of Admin into **Order Tracking → Converted Order Tracking** (`/warehouse/converted-orders`, `views/warehouse/ConvertedOrderTracking.js`, `GET /api/orders/wa-conversions`, any active user). The Admin tab keeps only status, group and failed posts |
| 2026-12-08 | **Bot is LIVE on Hero** (`WA_BOT_ENABLED=1`, `WA_BOT_START_AT=2026-12-08T00:00:00`, `DRY_RUN=0`), group "Test Order Herp". Test order **ORD-000422** (dealer 50, created by hand at the user's request) was posted and converted via WhatsApp; **it still needs deleting** |
| 2026-12-10 | **Hero bot number changed to +91 92582 32936** (re-paired from a local PC, session moved to the box). Old session kept at `/home/ubuntu/wa-bot-auth-hero.old-8310534639` (delete once the new number is settled). Configured group cleared; the user picks the new group in Admin |
| 2026-12-07 | ~~Hero bot number: +91 83105 34639~~ (replaced 2026-12-10) (dedicated SIM). Set as `WA_BOT_PHONE` in the box's `whatsapp-bridge/.env` |
| 2026-12-07 | Unmatched file → bot **asks** which order |
| 2026-12-07 | **No claiming**; first valid file wins |
| 2026-12-07 | **Only new orders** after go-live (`WA_BOT_START_AT`) |
| 2026-12-07 | Web UI: bot-offline banner + per-order WhatsApp status |
| 2026-12-07 | **No digest** |
| 2026-12-07 | Q1: at `ready`, only the **same converter** may replace via WhatsApp; `done` is always refused (web and bot); the web may still replace at `ready` |
| 2026-12-07 | Q2: **no** ✅ on the group post when converted via the web |
| 2026-12-07 | Q3: **one SIM per deployment**, including deployments sharing a box |
| 2026-12-07 | Q4: a reply to an older post is accepted **if sent after** the latest rejection/photo update, otherwise refused |
| 2026-12-07 | Q5: **block app PATCH of lines** once the order has left Submitted Orders |
| 2026-12-07 | Q6: no text follow-up binding; resend the file |
| 2026-12-07 | Q7: ~~any active WMS user may be mapped~~ (moot after the allowlist was dropped) |
| 2026-12-07 | Test approach: local boot check on a throwaway DB first, then Hero prod **with the bot off**; the user pairs and enables it. No test orders or uploads on prod |
| 2026-12-07 | Machine size: **no resize** (t4g.small has about 1 GB available; the bridge needs about 150 MB). Revisit if swap use grows. A resize stops Hero, Cadila and wareops together; check the IP is an Elastic IP first |

## 13. Hero deployment state & go-live runbook

**Deployed 2026-12-07** to `/home/ubuntu/wms-tool` (`ssh hero`, over SSM):

- Backup + rollback material: `~/deploy_backups/2026-12-07_wa_bot/`. `orig/` holds the
  8 overwritten files, `NEW_FILES` lists the 15 added ones, and there's also
  `orig_backend.env` and `nginx-wms-tool.orig`. **Rollback:** copy `orig/*` back,
  delete `NEW_FILES`, restore the `.env`, `pm2 restart wms-backend`, and swap
  `react-ui/build_old` back.
- `api-server-flask/.env`: `WA_BOT_ENABLED=0`, `WA_BOT_SECRET=<generated on the box>`;
  `WA_BOT_START_AT` is not set.
- `whatsapp-bridge/.env` (mode 600): same secret, `BACKEND_URL=http://127.0.0.1:3001`,
  `AUTH_DIR=/home/ubuntu/wa-bot-auth-hero`, `DRY_RUN=1`. `node_modules` installed
  (Node 22 via nvm). **Not in pm2 yet.**
- nginx `/etc/nginx/sites-available/wms-tool`: `location ^~ /api/internal/ { return 404; }`
  in the :443 block (verified 404 publicly; site + Cadila still 200).
- Frontend rebuilt and swapped (`build_old` kept; 63 old chunks copied forward).

**Pairing state (2026-12-08): DONE.** The Hero bridge is paired as +91 83105 34639, runs
under pm2 as `wms-wa-bridge` in `DRY_RUN=1`, and reports its groups. Go-live steps 1–3
below are complete except picking the group in Admin; steps 5–6 remain.

**Pairing must NOT be done from the server.** Three pairing-code attempts from the AWS box
failed on the phone with "Couldn't link device" (the phone's code reached Baileys, then
WhatsApp refused; it rejects code-linking from datacenter IPs). What worked:

1. On a PC on a normal internet connection: `cd whatsapp-bridge && npm install --omit=dev`,
   then `AUTH_DIR=<temp dir> WA_BOT_PHONE=91XXXXXXXXXX DRY_RUN=1 node bridge.js --pair`.
   Enter the printed `PAIRING_CODE=` on the phone. Success shows as code 515, a
   reconnect, then `PAIRED_OK`.
2. Stop that process (never run two copies of one session), tar the `AUTH_DIR`, copy it
   to the box as `/home/ubuntu/wa-bot-auth-<deployment>` (mode 700), delete the local copy.
3. `pm2 start ecosystem.config.cjs && pm2 save` on the box. The moved session connects
   fine from AWS.

The bridge uses `fetchLatestWaWebVersion()` (not `fetchLatestBaileysVersion()`), and
history sync is left on; old messages are ignored via `bridge-since.txt` instead.

**Go-live steps** (each one is safe to stop after):

1. On the bot phone: WhatsApp on the dedicated SIM **+91 83105 34639**. Add that number
   to the group.
2. Pair (on the box): `cd ~/wms-tool/whatsapp-bridge && . ~/.nvm/nvm.sh && node bridge.js --pair`
   (the number comes from `WA_BOT_PHONE` in `.env`). Enter the printed 8-character code on
   the bot phone (Linked devices → Link a device → Link with phone number instead).
   Ctrl+C once it says "Linked".
3. Start it in dry run: `pm2 start ecosystem.config.cjs && pm2 save`. The Admin → WhatsApp
   Bot tab should show **Connected** and list the groups. Pick the group there.
4. Optional check: watch `pm2 logs wms-wa-bridge` while someone sends an .xlsx in the
   group. `DRY_RUN` logs it (sender, quoted message) without acting on it.
5. Go live: in `api-server-flask/.env` set `WA_BOT_ENABLED=1` and
   `WA_BOT_START_AT=<now, IST, e.g. 2026-12-08T09:00:00>`, then `pm2 restart wms-backend`
   (poll the API until it answers). In `whatsapp-bridge/.env` set `DRY_RUN=0`, then
   `pm2 restart wms-wa-bridge`.
6. To switch it off at any time: `WA_BOT_ENABLED=0` + restart the backend. The web upload
   keeps working throughout.

## 14. Excel template posts (2026-12-16)

The bot no longer posts the bare photo with "reply to this message". It posts **one Excel
per order** (`convertor_bot/template.py`):

- **Left, columns A–D:** `Part No | Quantity | Description / Part Name | MRP (₹)`, the same
  headings the team's converted exports use, with 60 bordered rows. Part No is text-formatted.
- **Right:** order number and dealer in F1, an instruction in F2, the rejection note in F3
  when re-posted after a reject, and the order photo anchored at F5 (upright, at most 1600 px).
- **File name:** `ORD-000423 - <dealer name>.xlsx`. Order number first, because phones cut long
  names and append " (1)". Characters a file name cannot hold are stripped from the dealer name.
- The order number is also inside the file (F1 and the workbook properties).

**Matching a returned file** (`service.resolve_order`), in order:

1. ORD number in the **file name** (decides on its own, even if the message quotes another post).
2. Quoted bot post, then the quoted bot caption.
3. ORD number in the message caption.
4. The number inside the file (covers a renamed file such as `Book1.xlsx`).

Nobody has to reply to a specific message. An unfilled template is refused with the parser's
"no usable rows" message. `dms.parse_part_convertor` now also accepts the
`Description / Part Name` heading.

**Photo that cannot be embedded:** the photo and the Excel are never sent as two messages
(user decision, 2026-12-16). The order app always uploads JPEG (`order-frontend/lib/core/photo.dart`
re-encodes every photo; all 411 photos on Hero are JPEG), so this is not expected. If it ever
happens (for example a HEIC file, which Pillow cannot decode), nothing is posted: the post is
marked failed, it shows under failed posts in Admin, and the order stays in Submitted Orders
for the web upload.

Tests: `test_filled_template_is_matched_by_file_name_alone`,
`test_renamed_template_is_matched_by_the_number_inside_it`, `test_template_file_name_is_safe`.

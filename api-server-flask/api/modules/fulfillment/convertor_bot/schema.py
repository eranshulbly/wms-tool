# -*- encoding: utf-8 -*-
"""
convertor_bot — DDL. All timestamps in these tables are UTC (utcnow()).

NEVER put a percent sign anywhere in this DDL, comments included: the DDL runs through
the driver's parameter formatting and a stray percent sign crash-loops boot.
"""

from api.shared.schema_registry import register_table

# There is NO sender allowlist (decided 2026-12-07): any member of the configured group
# may send files. An earlier build created an empty `wa_senders` table on Hero; it is
# unused and can be dropped.

# One row per (order, post_key): a post of the order photo into the group.
# post_key = '<latest attachment_id>:<latest re_submitted history id or 0>', so a new
# photo or a rejection produces a new key and hence a re-post.
register_table("wa_posts", """
CREATE TABLE IF NOT EXISTS wa_posts (
    wa_post_id          INT AUTO_INCREMENT PRIMARY KEY,
    submitted_order_id  INT NOT NULL,
    post_key            VARCHAR(64) NOT NULL,
    kind                VARCHAR(20) NOT NULL,
    status              VARCHAR(20) NOT NULL,
    attempts            INT NOT NULL DEFAULT 0,
    group_jid           VARCHAR(128),
    wa_message_id       VARCHAR(128),
    error               TEXT,
    claimed_at          DATETIME,
    next_attempt_at     DATETIME,
    sent_at             DATETIME,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_wa_posts_order_key (submitted_order_id, post_key),
    INDEX idx_wa_posts_msg (wa_message_id),
    INDEX idx_wa_posts_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=95)

# Every inbound document the bot was asked about: audit trail, idempotency on
# wa_message_id, and the stored reply so a retried message gets the same answer.
register_table("wa_inbound", """
CREATE TABLE IF NOT EXISTS wa_inbound (
    wa_inbound_id       INT AUTO_INCREMENT PRIMARY KEY,
    wa_message_id       VARCHAR(128) NOT NULL,
    sender_jid          VARCHAR(128),
    sender_pn           VARCHAR(64),
    sender_name         VARCHAR(128),
    user_id             INT,
    submitted_order_id  INT,
    outcome             VARCHAR(32) NOT NULL,
    detail              TEXT,
    reply_json          TEXT,
    file_name           VARCHAR(255),
    wa_sent_at          DATETIME,
    received_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_wa_inbound_msg (wa_message_id),
    INDEX idx_wa_inbound_order (submitted_order_id),
    INDEX idx_wa_inbound_outcome (outcome)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=95)

# Small key/value store: configured group, bridge heartbeat/status, the bridge's group list.
register_table("wa_bot_state", """
CREATE TABLE IF NOT EXISTS wa_bot_state (
    state_key    VARCHAR(64) PRIMARY KEY,
    state_value  TEXT,
    updated_at   DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=95)

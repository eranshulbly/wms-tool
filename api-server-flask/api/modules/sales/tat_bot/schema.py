# -*- encoding: utf-8 -*-
"""tat_bot module — table DDL (registered with the schema registry).

  tat_bot_state  key/value: the bridge's last heartbeat, its WhatsApp status, the bot's
                 own id and the groups it is in (what /tick reports).
  tat_bot_query  one row per group message the bot answered: who asked, what, and the
                 reply sent. Messages it did not answer (ordinary chat) are not stored.
                 wa_message_id is unique, so a message the bridge forwards twice is
                 answered with the same reply rather than twice.
"""

from api.shared.schema_registry import register_table

register_table("tat_bot_state", """
CREATE TABLE IF NOT EXISTS tat_bot_state (
    k           VARCHAR(64)  NOT NULL,
    v           MEDIUMTEXT   NULL,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (k)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=118)

register_table("tat_bot_query", """
CREATE TABLE IF NOT EXISTS tat_bot_query (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    wa_message_id  VARCHAR(128) NOT NULL,
    group_jid      VARCHAR(128) NOT NULL DEFAULT '',
    sender_pn      VARCHAR(64)  NOT NULL DEFAULT '',
    sender_name    VARCHAR(128) NOT NULL DEFAULT '',
    text           VARCHAR(500) NOT NULL DEFAULT '',
    codes          VARCHAR(255) NOT NULL DEFAULT '',
    reply          TEXT         NULL,
    asked_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_tat_bot_query_msg (wa_message_id),
    KEY idx_tat_bot_query_at (asked_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=119)

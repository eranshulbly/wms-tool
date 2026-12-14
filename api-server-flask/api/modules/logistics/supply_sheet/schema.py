# -*- encoding: utf-8 -*-
"""
supply_sheet module — table DDL (registered with the schema registry).

  supply_sheet_counter  per-warehouse running number for generated supply sheets

Mirrors migration_supply_sheet.sql. That file also does an unguarded
`ALTER TABLE dealer ADD COLUMN town` which fails on second run, so it cannot simply be
re-applied; the dealer column is handled idempotently by _migrate_dealer_columns() in
shared/db_manager.py instead.
"""

from api.shared.schema_registry import register_table

register_table("supply_sheet_counter", """
CREATE TABLE IF NOT EXISTS supply_sheet_counter (
    counter_id   INT NOT NULL AUTO_INCREMENT,
    warehouse_id INT NOT NULL,
    counter      INT NOT NULL DEFAULT 0,
    PRIMARY KEY (counter_id),
    UNIQUE KEY uq_warehouse (warehouse_id),
    CONSTRAINT fk_ssc_warehouse FOREIGN KEY (warehouse_id)
        REFERENCES warehouse (warehouse_id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=75)


# One supply sheet per IRN'd invoice: made when the invoice's IRN'd copy is uploaded, which
# closes its picking (irn_close.py). The sheet itself is drawn from this row and the order
# each time it is downloaded; the row fixes its number, its date and what the IRN was.
register_table("supply_sheet_issue", """
CREATE TABLE IF NOT EXISTS supply_sheet_issue (
    supply_sheet_id    INT NOT NULL AUTO_INCREMENT,
    sheet_number       VARCHAR(20)  NOT NULL,
    potential_order_id INT          NOT NULL,
    invoice_number     VARCHAR(255) NOT NULL,
    original_order_id  VARCHAR(255) NULL,
    company_id         INT          NULL,
    warehouse_id       INT          NULL,
    invoice_value      DECIMAL(14,2) NULL,
    invoice_date       DATE         NULL,
    irn                VARCHAR(80)  NULL,
    ack_number         VARCHAR(40)  NULL,
    ack_date           DATE         NULL,
    cases              INT          NULL,
    created_by         INT          NULL,
    created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (supply_sheet_id),
    INDEX idx_ssi_invoice (invoice_number),
    INDEX idx_ssi_order   (potential_order_id),
    INDEX idx_ssi_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=76)

# -*- encoding: utf-8 -*-
"""Tables owned by sales.dealer_sales (Analytics → Dealer Monthly Sales, Ebco).

  ds_order_line   the DMS Order vs Fulfilment report, one row per order line. Uploads
                  are incremental: each order in a file replaces that order's lines (its
                  latest state); every other order is kept.
  ds_upload_log   one row per upload, for "last updated"

Created by ensure_tables() on first use, so no change to the boot-time table list is
needed; registered too, for when it is added there."""

from api.shared.schema_registry import register_table

ORDER_LINE_DDL = """
CREATE TABLE IF NOT EXISTS ds_order_line (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id        INT NOT NULL,
    upload_id         BIGINT UNSIGNED NOT NULL,
    order_id          VARCHAR(32)  NOT NULL,
    sku_id            VARCHAR(32)  NOT NULL DEFAULT '',
    order_date        DATE NOT NULL,
    order_state       VARCHAR(32)  NOT NULL DEFAULT '',
    outlet_id         VARCHAR(32)  NOT NULL DEFAULT '',
    outlet_name       VARCHAR(255) NOT NULL DEFAULT '',
    district          VARCHAR(128) NOT NULL DEFAULT '',
    beat              VARCHAR(255) NOT NULL DEFAULT '',
    employee          VARCHAR(255) NOT NULL DEFAULT '',
    sku_code          VARCHAR(64)  NOT NULL DEFAULT '',
    category          VARCHAR(128) NOT NULL DEFAULT '',
    sku_name          VARCHAR(255) NOT NULL DEFAULT '',
    order_qty         DECIMAL(14,2) NOT NULL DEFAULT 0,
    fulfilled_qty     DECIMAL(14,2) NOT NULL DEFAULT 0,
    order_amount      DECIMAL(14,2) NOT NULL DEFAULT 0,
    fulfilled_amount  DECIMAL(14,2) NOT NULL DEFAULT 0,
    fulfilled_ex_gst  DECIMAL(14,2) NOT NULL DEFAULT 0,
    gst_pct           DECIMAL(5,2)  NOT NULL DEFAULT 0,
    fulfilled_date    DATE NULL,
    bill_no           VARCHAR(64)  NOT NULL DEFAULT '',
    PRIMARY KEY (id),
    UNIQUE KEY uq_ds_order_line (company_id, order_id, sku_id),
    KEY idx_ds_order_line_date (company_id, order_date),
    KEY idx_ds_order_line_billed (company_id, fulfilled_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

UPLOAD_LOG_DDL = """
CREATE TABLE IF NOT EXISTS ds_upload_log (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id   INT NOT NULL,
    filename     VARCHAR(255) NOT NULL DEFAULT '',
    row_count    INT NOT NULL DEFAULT 0,
    date_from    DATE NULL,
    date_to      DATE NULL,
    uploaded_by  VARCHAR(100) NOT NULL DEFAULT '',
    uploaded_on  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_ds_upload_log (company_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

register_table("ds_order_line", ORDER_LINE_DDL, order=130)
register_table("ds_upload_log", UPLOAD_LOG_DDL, order=131)

_READY = False


def ensure_tables():
    """Create both tables if missing. Once per process; idempotent."""
    global _READY
    if _READY:
        return
    from api.shared.db_manager import mysql_manager
    for ddl in (ORDER_LINE_DDL, UPLOAD_LOG_DDL):
        mysql_manager.execute_query(ddl, fetch=False)
    # a table made before the billed columns were added gets them here
    has = mysql_manager.execute_query(
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'ds_order_line' AND COLUMN_NAME = 'fulfilled_date'""")
    if not has:
        mysql_manager.execute_query(
            "ALTER TABLE ds_order_line ADD COLUMN fulfilled_ex_gst DECIMAL(14,2) NOT NULL DEFAULT 0 "
            "AFTER fulfilled_amount, ADD COLUMN gst_pct DECIMAL(5,2) NOT NULL DEFAULT 0 AFTER fulfilled_ex_gst, "
            "ADD COLUMN fulfilled_date DATE NULL AFTER gst_pct, "
            "ADD KEY idx_ds_order_line_billed (company_id, fulfilled_date)", fetch=False)
    # ... and before the product columns were added
    has = mysql_manager.execute_query(
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'ds_order_line' AND COLUMN_NAME = 'sku_name'""")
    if not has:
        mysql_manager.execute_query(
            "ALTER TABLE ds_order_line ADD COLUMN sku_name VARCHAR(255) NOT NULL DEFAULT '' AFTER category, "
            "ADD COLUMN order_qty DECIMAL(14,2) NOT NULL DEFAULT 0 AFTER sku_name, "
            "ADD COLUMN fulfilled_qty DECIMAL(14,2) NOT NULL DEFAULT 0 AFTER order_qty", fetch=False)
    _READY = True

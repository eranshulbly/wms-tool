# -*- encoding: utf-8 -*-
"""Tables owned by sales.dealer_sales (Analytics → Dealer Monthly Sales, Ebco).

  ds_order_line   the DMS Order vs Fulfilment report, one row per order line. Uploads
                  are incremental: each order in a file replaces that order's lines (its
                  latest state); every other order is kept.
  ds_upload_log   one row per upload, for "last updated"
  ds_return_line  the DMS Secondary Sale Return report, one row per returned SKU line.
                  Incremental too: each return (Sale_Return_No) in a file replaces that
                  return's lines; every other return is kept.
  ds_return_upload_log  one row per returns upload
  ds_invoice      the DMS GST Secondary Sales Tax Report, one row per invoice (Bill_No),
                  Active or Cancelled. Incremental: each invoice in a file replaces that
                  invoice; every other is kept. Sales Executive Monthly's Fulfilled.
  ds_invoice_upload_log  one row per invoices upload
  ds_invoice_line the DMS GST Report: each invoice's products (bill, SKU, pieces, taxable
                  value) — what Margin costs. Incremental: each bill in a file replaces
                  that bill's lines; every other is kept.
  ds_invoice_line_upload_log  one row per GST Report upload; its date_from..date_to are the
                  days the report covers (on those days Margin costs bills from it only)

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

RETURN_LINE_DDL = """
CREATE TABLE IF NOT EXISTS ds_return_line (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id        INT NOT NULL,
    upload_id         BIGINT UNSIGNED NOT NULL,
    return_no         VARCHAR(32)  NOT NULL,
    line_id           VARCHAR(32)  NOT NULL,
    return_date       DATE NOT NULL,
    return_state      VARCHAR(32)  NOT NULL DEFAULT '',
    return_type       VARCHAR(64)  NOT NULL DEFAULT '',
    reason            VARCHAR(128) NOT NULL DEFAULT '',
    outlet_id         VARCHAR(32)  NOT NULL DEFAULT '',
    outlet_name       VARCHAR(255) NOT NULL DEFAULT '',
    outlet_city       VARCHAR(128) NOT NULL DEFAULT '',
    sku_id            VARCHAR(32)  NOT NULL DEFAULT '',
    sku_code          VARCHAR(64)  NOT NULL DEFAULT '',
    sku_name          VARCHAR(255) NOT NULL DEFAULT '',
    category          VARCHAR(128) NOT NULL DEFAULT '',
    return_qty        DECIMAL(14,2) NOT NULL DEFAULT 0,
    return_amount     DECIMAL(14,2) NOT NULL DEFAULT 0,
    taxable_value     DECIMAL(14,2) NOT NULL DEFAULT 0,
    tax_value         DECIMAL(14,2) NOT NULL DEFAULT 0,
    bill_no           VARCHAR(64)  NOT NULL DEFAULT '',
    sale_date         DATE NULL,
    credit_note_no    VARCHAR(64)  NOT NULL DEFAULT '',
    modified_on       DATETIME NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_ds_return_line (company_id, line_id),
    KEY idx_ds_return_no (company_id, return_no),
    KEY idx_ds_return_date (company_id, return_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

RETURN_UPLOAD_LOG_DDL = UPLOAD_LOG_DDL.replace('ds_upload_log', 'ds_return_upload_log')

INVOICE_DDL = """
CREATE TABLE IF NOT EXISTS ds_invoice (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id        INT NOT NULL,
    upload_id         BIGINT UNSIGNED NOT NULL,
    bill_no           VARCHAR(64)  NOT NULL,
    bill_date         DATE NOT NULL,
    outlet_id         VARCHAR(32)  NOT NULL DEFAULT '',
    outlet_name       VARCHAR(255) NOT NULL DEFAULT '',
    gstin             VARCHAR(32)  NOT NULL DEFAULT '',
    status            VARCHAR(32)  NOT NULL DEFAULT '',
    reason            VARCHAR(128) NOT NULL DEFAULT '',
    taxable_value     DECIMAL(14,2) NOT NULL DEFAULT 0,
    final_amount      DECIMAL(14,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    UNIQUE KEY uq_ds_invoice (company_id, bill_no),
    KEY idx_ds_invoice_date (company_id, bill_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

INVOICE_UPLOAD_LOG_DDL = UPLOAD_LOG_DDL.replace('ds_upload_log', 'ds_invoice_upload_log')

INVOICE_LINE_DDL = """
CREATE TABLE IF NOT EXISTS ds_invoice_line (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id        INT NOT NULL,
    upload_id         BIGINT UNSIGNED NOT NULL,
    bill_no           VARCHAR(64)  NOT NULL,
    bill_date         DATE NOT NULL,
    outlet_name       VARCHAR(255) NOT NULL DEFAULT '',
    gstin             VARCHAR(32)  NOT NULL DEFAULT '',
    sku_code          VARCHAR(64)  NOT NULL,
    sku_name          VARCHAR(255) NOT NULL DEFAULT '',
    qty               DECIMAL(14,2) NOT NULL DEFAULT 0,
    taxable_value     DECIMAL(14,2) NOT NULL DEFAULT 0,
    net_amount        DECIMAL(14,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    UNIQUE KEY uq_ds_invoice_line (company_id, bill_no, sku_code),
    KEY idx_ds_invoice_line_date (company_id, bill_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

INVOICE_LINE_UPLOAD_LOG_DDL = UPLOAD_LOG_DDL.replace('ds_upload_log', 'ds_invoice_line_upload_log')

register_table("ds_order_line", ORDER_LINE_DDL, order=130)
register_table("ds_upload_log", UPLOAD_LOG_DDL, order=131)
register_table("ds_return_line", RETURN_LINE_DDL, order=132)
register_table("ds_return_upload_log", RETURN_UPLOAD_LOG_DDL, order=133)
register_table("ds_invoice", INVOICE_DDL, order=134)
register_table("ds_invoice_upload_log", INVOICE_UPLOAD_LOG_DDL, order=135)
register_table("ds_invoice_line", INVOICE_LINE_DDL, order=136)
register_table("ds_invoice_line_upload_log", INVOICE_LINE_UPLOAD_LOG_DDL, order=137)

_READY = False


def ensure_tables():
    """Create the tables if missing. Once per process; idempotent."""
    global _READY
    if _READY:
        return
    from api.shared.db_manager import mysql_manager
    for ddl in (ORDER_LINE_DDL, UPLOAD_LOG_DDL, RETURN_LINE_DDL, RETURN_UPLOAD_LOG_DDL, INVOICE_DDL,
                INVOICE_UPLOAD_LOG_DDL, INVOICE_LINE_DDL, INVOICE_LINE_UPLOAD_LOG_DDL):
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

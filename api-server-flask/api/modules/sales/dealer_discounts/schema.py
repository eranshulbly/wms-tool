# -*- encoding: utf-8 -*-
"""dealer_discounts module — table DDL (registered with the schema registry).

  dealer_discount          per outlet: a Discount % set by hand (NULL: the outlet
                           category's) and its Cash Discount %. Keyed by the DMS Outlet Id
                           so it survives every Outlet Master upload (which replaces
                           bo_outlet).
  product_scheme_discount  per product code: the most Scheme Discount (SD %) allowed.
                           Each upload replaces all rows.
  scheme_discount_upload   who uploaded which scheme file when.
"""

from api.shared.schema_registry import register_table

register_table("dealer_discount", """
CREATE TABLE IF NOT EXISTS dealer_discount (
    id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id         INT          NOT NULL,
    outlet_id          VARCHAR(64)  NOT NULL,
    outlet_name        VARCHAR(255) NOT NULL DEFAULT '',
    discount_pct       DECIMAL(5,2) NULL,
    cash_discount_pct  DECIMAL(5,2) NULL,
    updated_by         VARCHAR(100) NOT NULL DEFAULT '',
    updated_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_dealer_discount (company_id, outlet_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=115)

register_table("scheme_discount_upload", """
CREATE TABLE IF NOT EXISTS scheme_discount_upload (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id   INT          NOT NULL,
    filename     VARCHAR(255) NOT NULL DEFAULT '',
    row_count    INT          NOT NULL DEFAULT 0,
    uploaded_by  VARCHAR(100) NOT NULL DEFAULT '',
    uploaded_on  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_sdu_company (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=116)

register_table("product_scheme_discount", """
CREATE TABLE IF NOT EXISTS product_scheme_discount (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id    INT          NOT NULL,
    upload_id     BIGINT UNSIGNED NOT NULL,
    product_code  VARCHAR(100) NOT NULL,
    description   VARCHAR(255) NOT NULL DEFAULT '',
    sd_pct        DECIMAL(5,2) NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    UNIQUE KEY uq_psd (company_id, product_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=117)

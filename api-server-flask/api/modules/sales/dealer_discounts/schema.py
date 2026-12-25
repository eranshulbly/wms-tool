# -*- encoding: utf-8 -*-
"""dealer_discounts module — table DDL (registered with the schema registry).

  dealer_discount          per outlet: a Discount % set by hand (NULL: the outlet
                           category's) and its Cash Discount %. Keyed by the DMS Outlet Id
                           so it survives every Outlet Master upload (which replaces
                           bo_outlet).
  product_scheme_discount  per product code: the Scheme Discount (SD %) to give.
                           Each upload replaces all rows.
  scheme_discount_upload   who uploaded which scheme file when.
  dealer_product_sd        per dealer and product: an SD % set by hand for that dealer,
                           used instead of the product's SD % (product_scheme_discount)
                           on that dealer's invoices. Keyed by Outlet Id, so it survives
                           Outlet Master and scheme file uploads.
  product_sd_by_discount   per product and dealer Discount %: the SD % for dealers on that
                           Discount % (e.g. 44% dealers 22%), used instead of the scheme
                           file's on their invoices. A dealer's own SD % comes first.
  product_discount         per product: a Discount % for every dealer on that product
                           (e.g. 50.2%), used instead of the dealer's own Discount % on
                           those invoice lines.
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

register_table("dealer_product_sd", """
CREATE TABLE IF NOT EXISTS dealer_product_sd (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id    INT          NOT NULL,
    outlet_id     VARCHAR(64)  NOT NULL,
    product_code  VARCHAR(100) NOT NULL,
    sd_pct        DECIMAL(5,2) NOT NULL,
    updated_by    VARCHAR(100) NOT NULL DEFAULT '',
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_dealer_product_sd (company_id, outlet_id, product_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=120)

register_table("product_sd_by_discount", """
CREATE TABLE IF NOT EXISTS product_sd_by_discount (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id    INT          NOT NULL,
    product_code  VARCHAR(100) NOT NULL,
    discount_pct  DECIMAL(5,2) NOT NULL,
    sd_pct        DECIMAL(5,2) NOT NULL,
    updated_by    VARCHAR(100) NOT NULL DEFAULT '',
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_product_sd_by_discount (company_id, product_code, discount_pct)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=121)

register_table("product_discount", """
CREATE TABLE IF NOT EXISTS product_discount (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id    INT          NOT NULL,
    product_code  VARCHAR(100) NOT NULL,
    discount_pct  DECIMAL(5,2) NOT NULL,
    updated_by    VARCHAR(100) NOT NULL DEFAULT '',
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_product_discount (company_id, product_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=122)

# Minimum Selling Qty: a product sold only in whole boxes (screws: 2 packets of 300 = 600
# a box) is billed in multiples of this quantity, in the invoice's own unit. Upload Orders
# refuses an invoice with a line that is not a multiple (check.py).
register_table("product_min_qty", """
CREATE TABLE IF NOT EXISTS product_min_qty (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    company_id    INT           NOT NULL,
    product_code  VARCHAR(100)  NOT NULL,
    min_qty       DECIMAL(12,3) NOT NULL,
    updated_by    VARCHAR(100)  NOT NULL DEFAULT '',
    updated_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_product_min_qty (company_id, product_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
""", order=123)

# -*- encoding: utf-8 -*-
"""
supply_sheet module — table DDL (registered with the schema registry).

  supply_sheet_counter  per-warehouse running number for generated supply sheets
  supply_sheet_issue    one row per invoice on a supply sheet (route_id/route_name: the
                        route the sheet was made for, added by db_manager)
  delivery_route, delivery_route_dealer, delivery_route_mapping, delivery_route_log
                        routes, their dealers, mapping uploads and the change log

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


# ── Delivery routes (Supply Sheet → Routes) ──────────────────────────────────
# A route is a named set of dealers that go out together; the supply sheet is made for one
# route. Each dealer is on at most one route (uq_drd_dealer), so no invoice can show under
# two routes. A route is never deleted, only made inactive: old sheets keep its name
# (supply_sheet_issue.route_name, copied when the sheet is made).
register_table("delivery_route", """
CREATE TABLE IF NOT EXISTS delivery_route (
    route_id    INT NOT NULL AUTO_INCREMENT,
    name        VARCHAR(100) NOT NULL,
    is_active   TINYINT(1)   NOT NULL DEFAULT 1,
    created_by  INT          NULL,
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (route_id),
    UNIQUE KEY uq_delivery_route_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=77)

register_table("delivery_route_dealer", """
CREATE TABLE IF NOT EXISTS delivery_route_dealer (
    id          INT NOT NULL AUTO_INCREMENT,
    route_id    INT NOT NULL,
    dealer_id   INT NOT NULL,
    added_by    INT          NULL,
    added_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_drd_dealer (dealer_id),
    KEY idx_drd_route (route_id),
    CONSTRAINT fk_drd_route FOREIGN KEY (route_id) REFERENCES delivery_route (route_id),
    CONSTRAINT fk_drd_dealer FOREIGN KEY (dealer_id) REFERENCES dealer (dealer_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=78)

# One row per mapping upload: each upload replaces the whole route-to-dealer mapping and
# is recorded here as the new mapping (who, when, what file, how much).
register_table("delivery_route_mapping", """
CREATE TABLE IF NOT EXISTS delivery_route_mapping (
    mapping_id       INT NOT NULL AUTO_INCREMENT,
    filename         VARCHAR(255) NOT NULL DEFAULT '',
    route_count      INT NOT NULL DEFAULT 0,
    dealer_count     INT NOT NULL DEFAULT 0,
    created_dealers  INT NOT NULL DEFAULT 0,
    uploaded_by      INT          NULL,
    uploaded_by_name VARCHAR(100) NOT NULL DEFAULT '',
    uploaded_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (mapping_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=79)

# Every change to routes and their dealers, by hand or by upload: who, what, when.
register_table("delivery_route_log", """
CREATE TABLE IF NOT EXISTS delivery_route_log (
    id          BIGINT NOT NULL AUTO_INCREMENT,
    action      VARCHAR(20)  NOT NULL,
    route_id    INT          NULL,
    route_name  VARCHAR(100) NOT NULL DEFAULT '',
    dealer_id   INT          NULL,
    dealer_name VARCHAR(255) NOT NULL DEFAULT '',
    detail      VARCHAR(500) NOT NULL DEFAULT '',
    mapping_id  INT          NULL,
    user_id     INT          NULL,
    user_name   VARCHAR(100) NOT NULL DEFAULT '',
    at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_drl_route (route_id),
    KEY idx_drl_at (at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=80)

# Supply Sheet → Return: an invoice on a supply sheet that was not delivered that day. Its
# order goes back to Dispatch Ready, so the invoice is listed again for a later sheet; the
# sheet it came back from is unchanged. One return per sheet row (uq_ssr_issue).
register_table("supply_sheet_return", """
CREATE TABLE IF NOT EXISTS supply_sheet_return (
    return_id          INT NOT NULL AUTO_INCREMENT,
    supply_sheet_id    INT          NOT NULL,
    sheet_number       VARCHAR(20)  NOT NULL,
    potential_order_id INT          NOT NULL,
    invoice_number     VARCHAR(255) NOT NULL,
    company_id         INT          NULL,
    warehouse_id       INT          NULL,
    cases              INT          NOT NULL,
    returned_by        INT          NULL,
    returned_by_name   VARCHAR(100) NOT NULL DEFAULT '',
    returned_at        DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (return_id),
    UNIQUE KEY uq_ssr_issue (supply_sheet_id),
    INDEX idx_ssr_order (potential_order_id),
    INDEX idx_ssr_at (returned_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=81)

# The route (transporter) of each city: every dealer in the city goes on it, unless the
# dealer is set on a route of its own (delivery_route_dealer, which wins). A dealer's city
# is its Outlet Master city, by GSTIN (routes.dealer_routes). `city` is kept upper case.
register_table("delivery_route_city", """
CREATE TABLE IF NOT EXISTS delivery_route_city (
    id          INT NOT NULL AUTO_INCREMENT,
    city        VARCHAR(100) NOT NULL,
    route_id    INT NOT NULL,
    added_by    INT          NULL,
    added_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_drc_city (city),
    KEY idx_drc_route (route_id),
    CONSTRAINT fk_drc_route FOREIGN KEY (route_id) REFERENCES delivery_route (route_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
""", order=82)

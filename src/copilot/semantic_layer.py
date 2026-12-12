"""Certified SQLite semantic layer views (vw_semantic_*) + strict SQL read-only validator."""

from __future__ import annotations

import csv
import random
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

CERTIFIED_VIEWS: frozenset[str] = frozenset(
    {
        "vw_semantic_sales_margin",
        "vw_semantic_regional_pnl",
        "vw_semantic_inventory_risk",
        "vw_semantic_supplier_otif",
    }
)

FORBIDDEN_SQL_KEYWORDS: frozenset[str] = frozenset(
    {
        "DROP",
        "DELETE",
        "UPDATE",
        "INSERT",
        "ALTER",
        "CREATE",
        "REPLACE",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "VACUUM",
        "TRUNCATE",
    }
)


class SQLGuardrailError(ValueError):
    """Raised when a SQL query violates read-only or semantic whitelist rules."""


def validate_readonly_semantic_sql(sql: str) -> str:
    """Validate that SQL is a single read-only SELECT/WITH querying only vw_semantic_* views."""
    cleaned = re.sub(r"--[^\n]*", "", sql)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL).strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()

    if not cleaned:
        raise SQLGuardrailError("Empty SQL query is not permitted.")
    if ";" in cleaned:
        raise SQLGuardrailError("Multi-statement SQL queries are blocked by guardrail.")

    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise SQLGuardrailError("Only read-only SELECT or WITH queries are allowed.")

    tokens = set(re.findall(r"\b[A-Z_]+\b", upper))
    blocked_found = tokens & FORBIDDEN_SQL_KEYWORDS
    if blocked_found:
        raise SQLGuardrailError(
            f"Forbidden SQL keyword(s) detected: {', '.join(sorted(blocked_found))}"
        )

    cte_names = {
        m.lower()
        for m in re.findall(r"\bWITH\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", cleaned, re.I)
    }
    cte_names.update(
        m.lower()
        for m in re.findall(r",\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", cleaned, re.I)
    )

    referenced = [
        tbl.lower()
        for tbl in re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_.]*)", cleaned, re.I)
    ]
    if not referenced:
        raise SQLGuardrailError("Query must reference at least one certified semantic view.")

    for tbl in referenced:
        if tbl in cte_names:
            continue
        if tbl not in CERTIFIED_VIEWS:
            raise SQLGuardrailError(
                f"Table '{tbl}' is not in the certified semantic whitelist: "
                f"{sorted(CERTIFIED_VIEWS)}"
            )

    return cleaned


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _fallback_tables(seed: int = 42) -> dict[str, list[dict[str, str]]]:
    rng = random.Random(seed)
    stores = [
        {"store_id": f"STR-{i:03d}", "region": ["Sudeste", "Sul", "Nordeste"][(i - 1) % 3]}
        for i in range(1, 10)
    ]
    stores.append({"store_id": "ECOM-01", "region": "Sudeste"})

    skus = [
        ("SKU-0001", "Eletrônicos", "A", 920.0, 540.0, 650.0),
        ("SKU-0002", "Casa & Cozinha", "A", 300.0, 155.0, 188.0),
        ("SKU-0003", "Moda & Acessórios", "B", 160.0, 74.0, 82.0),
        ("SKU-0004", "Alimentos & Bebidas", "C", 65.0, 42.0, 50.0),
    ]

    sales: list[dict[str, str]] = []
    start = date(2026, 5, 1)
    for d_off in range(180):
        cur_d = (start + timedelta(days=d_off)).isoformat()
        is_p2 = cur_d >= "2026-08-01"
        for i in range(3):
            st = rng.choice(stores)
            pid, cat, abc, price_p1, cost_p1, cost_p2 = rng.choice(skus)
            qty = rng.randint(1, 2)
            price = price_p1 * (1.02 if is_p2 else 1.0)
            cost = cost_p2 if is_p2 else cost_p1
            gross = round(qty * price, 2)
            rec = 0 if (d_off + i) % 14 == 0 else 1
            canc = gross if rec == 0 else 0.0
            disc = round(gross * 0.05, 2) if rec == 1 else 0.0
            tax = round((gross - disc) * 0.18, 2) if rec == 1 else 0.0
            net = round(gross - canc - disc - tax, 2)
            hist_c = round(qty * cost, 2) if rec == 1 else 0.0
            hist_m = round(net - hist_c, 2) if rec == 1 else 0.0
            naive_c = round(qty * cost_p2, 2) if rec == 1 else 0.0
            naive_m = round(net - naive_c, 2) if rec == 1 else 0.0
            sales.append(
                {
                    "order_date": cur_d,
                    "store_id": st["store_id"],
                    "channel": "ecommerce" if st["store_id"] == "ECOM-01" else "physical_store",
                    "is_financially_recognized": str(rec),
                    "product_id": pid,
                    "category": cat,
                    "abc_class": abc,
                    "quantity": str(qty),
                    "gross_captured_revenue_brl": str(gross),
                    "canceled_returned_gross_brl": str(canc),
                    "recognized_discount_brl": str(disc),
                    "tax_brl": str(tax),
                    "net_invoiced_revenue_brl": str(net),
                    "historical_cogs_brl": str(hist_c),
                    "historical_gross_margin_brl": str(hist_m),
                    "naive_scd1_margin_brl": str(naive_m),
                }
            )

    inventory = [
        {
            "snapshot_date": "2026-10-31",
            "store_id": f"STR-{i:03d}",
            "product_id": f"SKU-000{j}",
            "category": skus[j - 1][1],
            "abc_class": skus[j - 1][2],
            "system_stock_qty": "0" if (j == 1 and i <= 3) else "35",
            "days_of_supply": "0.0" if (j == 1 and i <= 3) else ("110.0" if j == 4 else "18.0"),
            "stockout_flag": "1" if (j == 1 and i <= 3) else "0",
            "overstock_flag": "1" if j == 4 else "0",
            "phantom_inventory_flag": "1" if (j == 3 and i <= 4) else "0",
            "stock_value_at_cost_brl": "0.0" if (j == 1 and i <= 3) else "1800.0",
            "estimated_7d_lost_revenue_brl": "19500.0" if (j == 1 and i <= 3) else "0.0",
        }
        for i in range(1, 7)
        for j in range(1, 5)
    ]

    sell_in = [
        {
            "supplier_id": sid,
            "supplier_name": sname,
            "category": cat,
            "received_amount_brl": str(rec_amt),
            "shortage_amount_brl": str(short_amt),
            "otif_flag": str(otif),
            "fill_rate_pct": str(fill),
            "delay_days": str(delay),
        }
        for sid, sname, cat, rec_amt, short_amt, otif, fill, delay in [
            ("SUP-002", "MegaVolt Importadora Ltda", "Eletrônicos", 45000.0, 9200.0, 0, 0.82, 4),
            ("SUP-002", "MegaVolt Importadora Ltda", "Eletrônicos", 48000.0, 0.0, 1, 1.0, 0),
            (
                "SUP-006", "Moda Urbana Distribuidora", "Moda & Acessórios",
                32000.0, 5100.0, 0, 0.85, 3,
            ),
            ("SUP-001", "TecnoBrasil Indústria S.A.", "Eletrônicos", 62000.0, 0.0, 1, 1.0, 0),
        ]
    ]

    return {
        "dim_store": stores,
        "fct_sales_omnicanal": sales,
        "fct_inventory_daily": inventory,
        "fct_sell_in_purchases": sell_in,
    }


def build_semantic_database(db_path: Path, gold_dir: Path | None = None) -> str:
    """Create SQLite semantic DB exposing only certified vw_semantic_* Gold views."""
    req = [
        "dim_store.csv",
        "fct_sales_omnicanal.csv",
        "fct_inventory_daily.csv",
        "fct_sell_in_purchases.csv",
    ]
    if gold_dir is not None and all((gold_dir / f).exists() for f in req):
        mode = "p0_1_gold_export"
        tables = {f.removesuffix(".csv"): _read_csv(gold_dir / f) for f in req}
    else:
        mode = "standalone_synthetic_fallback"
        tables = _fallback_tables()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE _src_dim_store (store_id TEXT, region TEXT);
            CREATE TABLE _src_sales (
                order_date TEXT,
                store_id TEXT,
                channel TEXT,
                is_financially_recognized INTEGER,
                product_id TEXT,
                category TEXT,
                abc_class TEXT,
                quantity INTEGER,
                gross_captured_revenue_brl REAL,
                canceled_returned_gross_brl REAL,
                recognized_discount_brl REAL,
                tax_brl REAL,
                net_invoiced_revenue_brl REAL,
                historical_cogs_brl REAL,
                historical_gross_margin_brl REAL,
                naive_scd1_margin_brl REAL
            );
            CREATE TABLE _src_inventory (
                snapshot_date TEXT,
                store_id TEXT,
                product_id TEXT,
                category TEXT,
                abc_class TEXT,
                system_stock_qty INTEGER,
                days_of_supply REAL,
                stockout_flag INTEGER,
                overstock_flag INTEGER,
                phantom_inventory_flag INTEGER,
                stock_value_at_cost_brl REAL,
                estimated_7d_lost_revenue_brl REAL
            );
            CREATE TABLE _src_sell_in (
                supplier_id TEXT,
                supplier_name TEXT,
                category TEXT,
                received_amount_brl REAL,
                shortage_amount_brl REAL,
                otif_flag INTEGER,
                fill_rate_pct REAL,
                delay_days REAL
            );
            """
        )

        conn.executemany(
            "INSERT INTO _src_dim_store VALUES (?, ?)",
            [(r["store_id"], r["region"]) for r in tables["dim_store"]],
        )
        conn.executemany(
            "INSERT INTO _src_sales VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    r["order_date"],
                    r["store_id"],
                    r["channel"],
                    int(r["is_financially_recognized"]),
                    r["product_id"],
                    r["category"],
                    r["abc_class"],
                    int(r["quantity"]),
                    float(r["gross_captured_revenue_brl"]),
                    float(r["canceled_returned_gross_brl"]),
                    float(r["recognized_discount_brl"]),
                    float(r["tax_brl"]),
                    float(r["net_invoiced_revenue_brl"]),
                    float(r["historical_cogs_brl"]),
                    float(r["historical_gross_margin_brl"]),
                    float(r["naive_scd1_margin_brl"]),
                )
                for r in tables["fct_sales_omnicanal"]
            ],
        )
        conn.executemany(
            "INSERT INTO _src_inventory VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    r["snapshot_date"],
                    r["store_id"],
                    r["product_id"],
                    r["category"],
                    r["abc_class"],
                    int(r["system_stock_qty"]),
                    float(r["days_of_supply"]),
                    int(r["stockout_flag"]),
                    int(r["overstock_flag"]),
                    int(r["phantom_inventory_flag"]),
                    float(r["stock_value_at_cost_brl"]),
                    float(r["estimated_7d_lost_revenue_brl"]),
                )
                for r in tables["fct_inventory_daily"]
            ],
        )
        conn.executemany(
            "INSERT INTO _src_sell_in VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    r["supplier_id"],
                    r["supplier_name"],
                    r["category"],
                    float(r["received_amount_brl"]),
                    float(r["shortage_amount_brl"]),
                    int(r["otif_flag"]),
                    float(r["fill_rate_pct"]),
                    float(r["delay_days"]),
                )
                for r in tables["fct_sell_in_purchases"]
            ],
        )

        conn.executescript(
            """
            CREATE VIEW vw_semantic_sales_margin AS
            SELECT
                s.order_date,
                substr(s.order_date, 1, 7) AS order_month,
                CASE
                    WHEN s.order_date <= '2026-07-31' THEN 'P1_May_Jul'
                    ELSE 'P2_Aug_Oct'
                END AS analysis_period,
                st.region,
                s.channel,
                s.product_id,
                s.category,
                s.abc_class,
                s.is_financially_recognized,
                s.quantity,
                s.net_invoiced_revenue_brl,
                s.historical_cogs_brl,
                s.historical_gross_margin_brl,
                s.naive_scd1_margin_brl
            FROM _src_sales AS s
            INNER JOIN _src_dim_store AS st
                ON s.store_id = st.store_id;

            CREATE VIEW vw_semantic_regional_pnl AS
            SELECT
                st.region,
                s.channel,
                ROUND(SUM(s.gross_captured_revenue_brl), 2) AS gross_captured_revenue_brl,
                ROUND(SUM(s.canceled_returned_gross_brl), 2) AS canceled_returned_gross_brl,
                ROUND(SUM(s.recognized_discount_brl), 2) AS recognized_discount_brl,
                ROUND(SUM(s.tax_brl), 2) AS tax_brl,
                ROUND(SUM(s.net_invoiced_revenue_brl), 2) AS net_invoiced_revenue_brl,
                ROUND(SUM(s.historical_gross_margin_brl), 2) AS historical_gross_margin_brl
            FROM _src_sales AS s
            INNER JOIN _src_dim_store AS st
                ON s.store_id = st.store_id
            GROUP BY st.region, s.channel;

            CREATE VIEW vw_semantic_inventory_risk AS
            SELECT
                inv.snapshot_date,
                inv.store_id,
                st.region,
                inv.product_id,
                inv.category,
                inv.abc_class,
                inv.system_stock_qty,
                inv.days_of_supply,
                inv.stockout_flag,
                inv.overstock_flag,
                inv.phantom_inventory_flag,
                inv.stock_value_at_cost_brl,
                inv.estimated_7d_lost_revenue_brl
            FROM _src_inventory AS inv
            INNER JOIN _src_dim_store AS st
                ON inv.store_id = st.store_id
            WHERE inv.snapshot_date = (SELECT MAX(snapshot_date) FROM _src_inventory);

            CREATE VIEW vw_semantic_supplier_otif AS
            SELECT
                supplier_id,
                supplier_name,
                category,
                COUNT(*) AS deliveries,
                ROUND(SUM(received_amount_brl), 2) AS received_amount_brl,
                ROUND(SUM(shortage_amount_brl), 2) AS shortage_amount_brl,
                ROUND(AVG(otif_flag) * 100.0, 2) AS otif_pct,
                ROUND(AVG(fill_rate_pct) * 100.0, 2) AS fill_rate_pct,
                ROUND(AVG(delay_days), 1) AS avg_delay_days
            FROM _src_sell_in
            GROUP BY supplier_id, supplier_name, category;
            """
        )
        conn.commit()
    return mode

"""Governed semantic tools (4 deterministic + 1 guarded read-only SQL tool)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.copilot.semantic_layer import validate_readonly_semantic_sql


@dataclass(frozen=True)
class ToolPayload:
    tool_name: str
    sql_queries: list[str]
    data: dict[str, Any]
    numeric_values: list[float]


def _collect_numbers(obj: Any) -> list[float]:
    nums: list[float] = []
    if isinstance(obj, bool):
        return nums
    if isinstance(obj, (int, float)):
        nums.append(float(obj))
    elif isinstance(obj, dict):
        for val in obj.values():
            nums.extend(_collect_numbers(val))
    elif isinstance(obj, list):
        for item in obj:
            nums.extend(_collect_numbers(item))
    return nums


def get_margin_bridge_pvm(db_path: Path) -> ToolPayload:
    """Compute additive Price-Volume-Mix bridge between P1 (May-Jul) and P2 (Aug-Oct)."""
    sql = """
    SELECT
        analysis_period,
        product_id,
        category,
        SUM(quantity) AS units,
        ROUND(SUM(net_invoiced_revenue_brl), 2) AS net_rev,
        ROUND(SUM(historical_cogs_brl), 2) AS cogs
    FROM vw_semantic_sales_margin
    WHERE is_financially_recognized = 1
    GROUP BY analysis_period, product_id, category
    ORDER BY category, product_id
    """.strip()

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(sql).fetchall()

    p1: dict[str, tuple[str, float, float, float]] = {}
    p2: dict[str, tuple[str, float, float, float]] = {}
    for period, pid, cat, units, rev, cogs in rows:
        target = p1 if period == "P1_May_Jul" else p2
        target[pid] = (str(cat), float(units), float(rev), float(cogs))

    all_skus = sorted(set(p1) | set(p2))
    q1_tot = sum(v[1] for v in p1.values()) or 1.0
    q2_tot = sum(v[1] for v in p2.values()) or 1.0

    cat_acc: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    for sku in all_skus:
        cat = (p1.get(sku) or p2[sku])[0]
        q1, r1, c1 = p1.get(sku, (cat, 0.0, 0.0, 0.0))[1:]
        q2, r2, c2 = p2.get(sku, (cat, 0.0, 0.0, 0.0))[1:]
        m1, m2 = r1 - c1, r2 - c2
        if q1 > 0 and q2 > 0:
            s1, s2 = q1 / q1_tot, q2 / q2_tot
            m1_u = m1 / q1
            vol = (q2_tot - q1_tot) * s1 * m1_u
            mix = q2_tot * (s2 - s1) * m1_u
            price = q2 * ((r2 / q2) - (r1 / q1))
            cost = -q2 * ((c2 / q2) - (c1 / q1))
        elif q1 == 0 and q2 > 0:
            vol, price, cost, mix = 0.0, 0.0, 0.0, m2
        else:
            vol = price = cost = 0.0
            mix = -m1

        acc = cat_acc[cat]
        acc[0] += m1
        acc[1] += m2
        acc[2] += vol
        acc[3] += price
        acc[4] += cost
        acc[5] += mix

    p1_m = round(sum(v[0] for v in cat_acc.values()), 2)
    p2_m = round(sum(v[1] for v in cat_acc.values()), 2)
    vol_t = round(sum(v[2] for v in cat_acc.values()), 2)
    price_t = round(sum(v[3] for v in cat_acc.values()), 2)
    cost_t = round(sum(v[4] for v in cat_acc.values()), 2)
    mix_t = round(sum(v[5] for v in cat_acc.values()), 2)
    delta_m = round(p2_m - p1_m, 2)

    cat_rows = [
        {
            "category": cat,
            "p1_margin_brl": round(vals[0], 2),
            "p2_margin_brl": round(vals[1], 2),
            "delta_margin_brl": round(vals[1] - vals[0], 2),
            "cost_effect_brl": round(vals[4], 2),
        }
        for cat, vals in sorted(cat_acc.items(), key=lambda kv: kv[1][1] - kv[1][0])
    ]

    data = {
        "p1_margin_brl": p1_m,
        "p2_margin_brl": p2_m,
        "delta_margin_brl": delta_m,
        "volume_effect_brl": vol_t,
        "price_effect_brl": price_t,
        "cost_effect_brl": cost_t,
        "mix_effect_brl": mix_t,
        "top_detractor_category": cat_rows[0]["category"] if cat_rows else "N/A",
        "by_category": cat_rows,
    }
    return ToolPayload(
        tool_name="get_margin_bridge_pvm",
        sql_queries=[sql],
        data=data,
        numeric_values=_collect_numbers(data),
    )


def get_top_margin_detractors(db_path: Path, limit: int = 5) -> ToolPayload:
    """Identify categories/regions with highest margin compression and SCD2 distortion avoided."""
    sql_cat = """
    SELECT
        category,
        ROUND(
            SUM(
                CASE WHEN analysis_period = 'P1_May_Jul' THEN historical_gross_margin_brl ELSE 0 END
            ),
            2
        ) AS p1_margin_brl,
        ROUND(
            SUM(
                CASE WHEN analysis_period = 'P2_Aug_Oct' THEN historical_gross_margin_brl ELSE 0 END
            ),
            2
        ) AS p2_margin_brl,
        ROUND(
            SUM(
                CASE WHEN analysis_period = 'P2_Aug_Oct' THEN historical_gross_margin_brl ELSE 0 END
            )
            - SUM(
                CASE WHEN analysis_period = 'P1_May_Jul' THEN historical_gross_margin_brl ELSE 0 END
            ),
            2
        ) AS delta_margin_brl
    FROM vw_semantic_sales_margin
    WHERE is_financially_recognized = 1
    GROUP BY category
    ORDER BY delta_margin_brl ASC
    LIMIT ?
    """.strip()

    sql_scd2 = """
    SELECT
        ROUND(SUM(historical_gross_margin_brl), 2) AS scd2_margin_brl,
        ROUND(SUM(naive_scd1_margin_brl), 2) AS scd1_margin_brl,
        ROUND(
            SUM(historical_gross_margin_brl - naive_scd1_margin_brl), 2
        ) AS distortion_avoided_brl
    FROM vw_semantic_sales_margin
    WHERE is_financially_recognized = 1
    """.strip()

    with sqlite3.connect(db_path) as conn:
        cat_rows = conn.execute(sql_cat, (limit,)).fetchall()
        scd_row = conn.execute(sql_scd2).fetchone()

    detractors = [
        {
            "category": str(r[0]),
            "p1_margin_brl": float(r[1]),
            "p2_margin_brl": float(r[2]),
            "delta_margin_brl": float(r[3]),
        }
        for r in cat_rows
    ]
    data = {
        "detractors": detractors,
        "scd2_margin_brl": float(scd_row[0] or 0.0),
        "scd1_margin_brl": float(scd_row[1] or 0.0),
        "scd2_distortion_avoided_brl": float(scd_row[2] or 0.0),
    }
    return ToolPayload(
        tool_name="get_top_margin_detractors",
        sql_queries=[sql_cat, sql_scd2],
        data=data,
        numeric_values=_collect_numbers(data),
    )


def get_stockout_and_phantom_impact(db_path: Path) -> ToolPayload:
    """Query latest inventory risk snapshot for Curve A stockouts, overstock & phantom stock."""
    sql_summary = """
    SELECT
        COUNT(
            DISTINCT CASE WHEN stockout_flag = 1 AND abc_class = 'A' THEN product_id END
        ) AS curve_a_stockout_skus,
        ROUND(SUM(estimated_7d_lost_revenue_brl), 2) AS lost_7d_revenue_brl,
        ROUND(
            SUM(CASE WHEN overstock_flag = 1 THEN stock_value_at_cost_brl ELSE 0 END), 2
        ) AS overstock_capital_brl,
        SUM(phantom_inventory_flag) AS phantom_events
    FROM vw_semantic_inventory_risk
    """.strip()

    sql_top = """
    SELECT
        product_id,
        category,
        COUNT(DISTINCT store_id) AS stores_affected,
        ROUND(SUM(estimated_7d_lost_revenue_brl), 2) AS lost_7d_revenue_brl
    FROM vw_semantic_inventory_risk
    WHERE stockout_flag = 1 AND abc_class = 'A'
    GROUP BY product_id, category
    ORDER BY lost_7d_revenue_brl DESC
    LIMIT 5
    """.strip()

    with sqlite3.connect(db_path) as conn:
        s_row = conn.execute(sql_summary).fetchone()
        top_rows = conn.execute(sql_top).fetchall()

    data = {
        "curve_a_stockout_skus": int(s_row[0] or 0),
        "lost_7d_revenue_brl": float(s_row[1] or 0.0),
        "overstock_capital_brl": float(s_row[2] or 0.0),
        "phantom_inventory_events": int(s_row[3] or 0),
        "top_stockout_skus": [
            {
                "product_id": str(r[0]),
                "category": str(r[1]),
                "stores_affected": int(r[2]),
                "lost_7d_revenue_brl": float(r[3]),
            }
            for r in top_rows
        ],
    }
    return ToolPayload(
        tool_name="get_stockout_and_phantom_impact",
        sql_queries=[sql_summary, sql_top],
        data=data,
        numeric_values=_collect_numbers(data),
    )


def get_supplier_otif_root_causes(db_path: Path) -> ToolPayload:
    """Query certified supplier OTIF view to rank bottlenecks, shortages & delays."""
    sql = """
    SELECT
        supplier_id,
        supplier_name,
        category,
        deliveries,
        received_amount_brl,
        shortage_amount_brl,
        otif_pct,
        fill_rate_pct,
        avg_delay_days
    FROM vw_semantic_supplier_otif
    ORDER BY otif_pct ASC, shortage_amount_brl DESC
    """.strip()

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(sql).fetchall()

    suppliers = [
        {
            "supplier_id": str(r[0]),
            "supplier_name": str(r[1]),
            "category": str(r[2]),
            "deliveries": int(r[3]),
            "received_amount_brl": float(r[4]),
            "shortage_amount_brl": float(r[5]),
            "otif_pct": float(r[6]),
            "fill_rate_pct": float(r[7]),
            "avg_delay_days": float(r[8]),
        }
        for r in rows
    ]
    total_shortage = round(sum(s["shortage_amount_brl"] for s in suppliers), 2)
    total_received = round(sum(s["received_amount_brl"] for s in suppliers), 2)
    avg_otif = round(sum(s["otif_pct"] for s in suppliers) / max(1, len(suppliers)), 2)
    critical = [s for s in suppliers if s["otif_pct"] < 70.0]

    data = {
        "total_received_brl": total_received,
        "total_shortage_brl": total_shortage,
        "avg_supplier_otif_pct": avg_otif,
        "critical_supplier_count": len(critical),
        "worst_suppliers": suppliers[:4],
    }
    return ToolPayload(
        tool_name="get_supplier_otif_root_causes",
        sql_queries=[sql],
        data=data,
        numeric_values=_collect_numbers(data),
    )


def run_readonly_semantic_sql(db_path: Path, sql: str) -> ToolPayload:
    """Execute a validated read-only SQL query strictly against vw_semantic_* views."""
    safe_sql = validate_readonly_semantic_sql(sql)
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(safe_sql)
        cols = [d[0] for d in cursor.description]
        rows = [dict(zip(cols, r, strict=True)) for r in cursor.fetchall()]

    data = {"row_count": len(rows), "rows": rows[:15]}
    return ToolPayload(
        tool_name="run_readonly_semantic_sql",
        sql_queries=[safe_sql],
        data=data,
        numeric_values=_collect_numbers(data),
    )

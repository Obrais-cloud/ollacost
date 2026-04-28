"""Cost calculation engine — reads ollameter data and computes savings."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .pricing import (
    CloudModel,
    calculate_cloud_cost,
    calculate_electricity_cost,
    find_cloud_equivalent,
)

OLLAMETER_DB = os.environ.get(
    "OLLAMETER_DB",
    str(Path.home() / ".ollameter" / "usage.db"),
)


@dataclass
class CostRow:
    model: str
    cloud_equivalent: str
    provider: str
    quality_ratio: float
    requests: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    total_duration_ms: int
    cloud_cost: float
    electricity_cost: float
    savings: float


@dataclass
class CostSummary:
    period_days: int
    total_requests: int
    total_tokens: int
    total_cloud_cost: float
    total_electricity_cost: float
    total_savings: float
    savings_per_day: float
    savings_per_month: float
    savings_per_year: float
    rows: list[CostRow]
    nodes: int
    models: int


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or OLLAMETER_DB
    if not Path(path).exists():
        raise FileNotFoundError(
            f"ollameter database not found at {path}\n"
            f"  Run 'ollameter serve' to start metering, or set OLLAMETER_DB."
        )
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def compute_savings(
    *,
    db_path: str | None = None,
    days: int = 30,
    watts: float = 200.0,
    cost_per_kwh: float = 0.12,
    model_filter: str | None = None,
    node_filter: str | None = None,
) -> CostSummary:
    """Compute cloud API savings from ollameter usage data."""
    conn = _connect(db_path)

    cutoff = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")

    where_clauses = ["ts >= ?"]
    params: list = [cutoff]

    if model_filter:
        where_clauses.append("model LIKE ?")
        params.append(f"%{model_filter}%")
    if node_filter:
        where_clauses.append("node = ?")
        params.append(node_filter)

    where = " AND ".join(where_clauses)

    query = f"""
        SELECT
            model,
            COUNT(*) as requests,
            SUM(prompt_tokens) as prompt_tok,
            SUM(completion_tokens) as completion_tok,
            SUM(total_tokens) as total_tok,
            SUM(duration_ms) as total_ms
        FROM usage
        WHERE {where}
        GROUP BY model
        ORDER BY SUM(total_tokens) DESC
    """

    cursor = conn.execute(query, params)
    raw_rows = cursor.fetchall()

    # Count unique nodes and models
    meta = conn.execute(
        f"SELECT COUNT(DISTINCT node) as nodes, COUNT(DISTINCT model) as models "
        f"FROM usage WHERE {where}",
        params,
    ).fetchone()

    rows: list[CostRow] = []
    total_cloud = 0.0
    total_elec = 0.0
    total_requests = 0
    total_tokens = 0

    for row in raw_rows:
        cloud_model, quality = find_cloud_equivalent(row["model"])
        cloud = calculate_cloud_cost(
            row["prompt_tok"] or 0,
            row["completion_tok"] or 0,
            cloud_model,
        )
        elec = calculate_electricity_cost(
            row["total_ms"] or 0,
            watts=watts,
            cost_per_kwh=cost_per_kwh,
        )
        savings = cloud - elec

        rows.append(CostRow(
            model=row["model"],
            cloud_equivalent=cloud_model.name,
            provider=cloud_model.provider,
            quality_ratio=quality,
            requests=row["requests"],
            prompt_tokens=row["prompt_tok"] or 0,
            completion_tokens=row["completion_tok"] or 0,
            total_tokens=row["total_tok"] or 0,
            total_duration_ms=row["total_ms"] or 0,
            cloud_cost=cloud,
            electricity_cost=elec,
            savings=savings,
        ))

        total_cloud += cloud
        total_elec += elec
        total_requests += row["requests"]
        total_tokens += (row["total_tok"] or 0)

    total_savings = total_cloud - total_elec
    per_day = total_savings / max(days, 1)

    conn.close()

    return CostSummary(
        period_days=days,
        total_requests=total_requests,
        total_tokens=total_tokens,
        total_cloud_cost=total_cloud,
        total_electricity_cost=total_elec,
        total_savings=total_savings,
        savings_per_day=per_day,
        savings_per_month=per_day * 30,
        savings_per_year=per_day * 365,
        rows=rows,
        nodes=meta["nodes"],
        models=meta["models"],
    )


def compute_timeline(
    *,
    db_path: str | None = None,
    days: int = 30,
    watts: float = 200.0,
    cost_per_kwh: float = 0.12,
) -> list[dict]:
    """Compute daily savings timeline."""
    conn = _connect(db_path)
    cutoff = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")

    query = """
        SELECT
            date(ts) as day,
            model,
            SUM(prompt_tokens) as prompt_tok,
            SUM(completion_tokens) as completion_tok,
            SUM(total_tokens) as total_tok,
            SUM(duration_ms) as total_ms,
            COUNT(*) as requests
        FROM usage
        WHERE ts >= ?
        GROUP BY date(ts), model
        ORDER BY date(ts)
    """

    cursor = conn.execute(query, [cutoff])
    raw = cursor.fetchall()
    conn.close()

    # Aggregate by day
    daily: dict[str, dict] = {}
    for row in raw:
        day = row["day"]
        if day not in daily:
            daily[day] = {"day": day, "cloud_cost": 0.0, "elec_cost": 0.0,
                          "savings": 0.0, "tokens": 0, "requests": 0}

        cloud_model, _ = find_cloud_equivalent(row["model"])
        cloud = calculate_cloud_cost(row["prompt_tok"] or 0, row["completion_tok"] or 0, cloud_model)
        elec = calculate_electricity_cost(row["total_ms"] or 0, watts=watts, cost_per_kwh=cost_per_kwh)

        daily[day]["cloud_cost"] += cloud
        daily[day]["elec_cost"] += elec
        daily[day]["savings"] += (cloud - elec)
        daily[day]["tokens"] += (row["total_tok"] or 0)
        daily[day]["requests"] += row["requests"]

    return list(daily.values())

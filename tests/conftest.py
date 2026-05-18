"""Shared fixtures: a fake chronicle SQLite DB and a pricing config.

We build the SQLite DB by hand using the exact schema ollachronicle writes,
so the tests run without depending on the ollachronicle package.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

import pytest

from ollacost.pricing import Pricing


CHRONICLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  duration_ms REAL,
  ttft_ms REAL,
  status INTEGER,
  stream INTEGER NOT NULL DEFAULT 0,

  task_hint TEXT,
  requested_model TEXT,
  system_text TEXT,
  user_text TEXT,
  messages_json TEXT NOT NULL,
  body_json TEXT NOT NULL,

  route_task TEXT,
  route_cell TEXT,
  route_attempts INTEGER,
  response_text TEXT,
  response_json TEXT,
  prompt_tokens INTEGER,
  completion_tokens INTEGER,
  error TEXT
);
"""


def _ts(day: int, hour: int = 12) -> float:
    """Deterministic timestamps anchored in 2026-05."""

    return dt.datetime(2026, 5, day, hour, 0, 0).timestamp()


@pytest.fixture
def chronicle_db(tmp_path: Path) -> Path:
    path = tmp_path / "chronicle.db"
    conn = sqlite3.connect(path)
    conn.executescript(CHRONICLE_SCHEMA)
    rows = [
        # (ts, duration_ms, status, task_hint, requested_model, route_task, route_cell, p_tok, c_tok, error)
        (_ts(10), 1200, 200, "rag",     "claude-sonnet-4-6", "rag",     "qwen3.5:27b@corsair",   1200, 350,  None),
        (_ts(10, 13), 800, 200, "fast", "claude-haiku-4-5",  "fast",    "qwen3:8b@macstudio",     400, 120,  None),
        (_ts(11), 2400, 200, "tools",   "claude-sonnet-4-6", "tools",   "qwen3-coder:30b@corsair", 800, 600,  None),
        (_ts(11, 15), 600, 200, "fast", "gpt-4o-mini",       "fast",    "qwen3:8b@macstudio",     200,  80,  None),
        (_ts(12), 4000, 200, "vision",  "gpt-4o",            "vision",  "qwen2.5-vl:7b@alienware", 350, 200, None),
        # error row — excluded by default
        (_ts(12, 14), 100, 500, "fast", "claude-sonnet-4-6", None,      None,                     50,    0,  "upstream timeout"),
    ]
    for row in rows:
        conn.execute(
            """
            INSERT INTO requests (
              ts, duration_ms, ttft_ms, status, stream,
              task_hint, requested_model, system_text, user_text,
              messages_json, body_json,
              route_task, route_cell, route_attempts,
              response_text, response_json,
              prompt_tokens, completion_tokens, error
            ) VALUES (?, ?, NULL, ?, 0, ?, ?, NULL, NULL, '[]', '{}', ?, ?, 1, NULL, NULL, ?, ?, ?)
            """,
            (row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9]),
        )
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def pricing() -> Pricing:
    return Pricing.from_dict({
        "cloud": {
            "default": "claude-sonnet-4-6",
            "models": {
                "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
                "claude-haiku-4-5":  {"input": 1.00, "output": 5.00},
                "gpt-4o":            {"input": 2.50, "output": 10.00},
                "gpt-4o-mini":       {"input": 0.15, "output": 0.60},
            },
        },
        "power": {
            "rate_usd_per_kwh": 0.24,
            "default": {"idle_w": 50, "active_w": 200},
            "nodes": {
                "corsair":   {"idle_w": 80, "active_w": 380},
                "macstudio": {"idle_w": 40, "active_w": 180},
                "alienware": {"idle_w": 65, "active_w": 520},
            },
        },
    })


@pytest.fixture
def pricing_yml(tmp_path: Path, pricing: Pricing) -> Path:
    import yaml
    path = tmp_path / "pricing.yml"
    path.write_text(yaml.safe_dump({
        "cloud": {
            "default": pricing.cloud_default,
            "models": {
                name: {"input": m.input, "output": m.output}
                for name, m in pricing.cloud_models.items()
            },
        },
        "power": {
            "rate_usd_per_kwh": pricing.power_rate_usd_per_kwh,
            "default": {"idle_w": pricing.power_default.idle_w, "active_w": pricing.power_default.active_w},
            "nodes": {
                name: {"idle_w": p.idle_w, "active_w": p.active_w}
                for name, p in pricing.node_power.items()
            },
        },
    }))
    return path

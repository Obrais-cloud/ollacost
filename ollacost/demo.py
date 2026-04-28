"""Generate realistic demo data for ollacost when no ollameter DB exists."""

from __future__ import annotations

import os
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DEMO_DB = str(Path.home() / ".ollacost" / "demo.db")

# Realistic fleet usage patterns
FLEET_MODELS = [
    # (model, node, avg_prompt_tok, avg_completion_tok, avg_duration_ms, daily_requests)
    ("llama3.2:3b",          "corsair",   800,   400,   1200,  45),
    ("llama3.1:8b",          "corsair",   1200,  600,   2500,  30),
    ("llama3.1:70b",         "corsair",   2000,  1000,  15000, 12),
    ("qwen2.5-coder:32b",   "corsair",   3000,  2000,  12000, 8),
    ("deepseek-r1:32b",     "studio",    2500,  3000,  18000, 6),
    ("llama3.1:8b",          "studio",    1000,  500,   2000,  25),
    ("gemma3:12b",           "studio",    800,   600,   3000,  15),
    ("nomic-embed-text",     "studio",    500,   0,     200,   50),
    ("llama3.1:8b",          "alien",     1200,  600,   1800,  20),
    ("mistral:7b",           "alien",     900,   500,   2200,  18),
    ("phi4:14b",             "alien",     1100,  700,   4000,  10),
]


def generate_demo_db(days: int = 30) -> str:
    """Generate a demo database with realistic usage data. Returns path."""
    Path(DEMO_DB).parent.mkdir(parents=True, exist_ok=True)

    if Path(DEMO_DB).exists():
        os.remove(DEMO_DB)

    conn = sqlite3.connect(DEMO_DB)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            node TEXT NOT NULL,
            model TEXT NOT NULL,
            user TEXT NOT NULL DEFAULT 'default',
            endpoint TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            status_code INTEGER NOT NULL DEFAULT 200
        )
    """)

    now = datetime.utcnow()
    rows = []

    for day_offset in range(days, 0, -1):
        day = now - timedelta(days=day_offset)
        # Usage varies by day — weekdays heavier
        weekday_factor = 1.2 if day.weekday() < 5 else 0.6

        for model, node, avg_p, avg_c, avg_dur, daily_n in FLEET_MODELS:
            n = max(1, int(daily_n * weekday_factor * random.uniform(0.5, 1.5)))

            for _ in range(n):
                pt = max(10, int(avg_p * random.uniform(0.3, 2.5)))
                ct = max(0, int(avg_c * random.uniform(0.2, 3.0)))
                dur = max(50, int(avg_dur * random.uniform(0.4, 2.0)))
                hour = random.randint(8, 23)
                minute = random.randint(0, 59)
                ts = day.replace(hour=hour, minute=minute, second=random.randint(0, 59))

                rows.append((
                    ts.strftime("%Y-%m-%dT%H:%M:%S"),
                    node, model, "brais",
                    random.choice(["/api/generate", "/api/chat", "/v1/chat/completions"]),
                    pt, ct, pt + ct, dur, 200,
                ))

    conn.executemany(
        "INSERT INTO usage (ts, node, model, user, endpoint, prompt_tokens, "
        "completion_tokens, total_tokens, duration_ms, status_code) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()

    return DEMO_DB

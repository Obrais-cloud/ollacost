"""Read-only access to an ollachronicle SQLite database.

We intentionally do not import ollachronicle — this tool is a downstream
consumer that should work against any DB matching the documented schema, and
having no runtime dep on the chronicle package keeps install light.

Schema we rely on (from ollachronicle/store.py):

    requests(id, ts, duration_ms, ttft_ms, status, stream,
             task_hint, requested_model, system_text, user_text,
             messages_json, body_json,
             route_task, route_cell, route_attempts,
             response_text, response_json,
             prompt_tokens, completion_tokens, error)
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


@dataclass
class Request:
    """One captured exchange. Only the fields ollacost reads."""

    id: int
    ts: float
    duration_ms: float | None
    status: int | None
    requested_model: str | None
    route_task: str | None
    route_cell: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    error: str | None

    @property
    def succeeded(self) -> bool:
        return self.error is None and (self.status is None or 200 <= self.status < 300)

    @property
    def duration_s(self) -> float:
        return (self.duration_ms or 0.0) / 1000.0


class ChronicleSource:
    """Read-only view of an ollachronicle SQLite database."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"chronicle DB not found: {self.path}")
        self.conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "ChronicleSource":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def iter_requests(
        self,
        *,
        since: float | None = None,
        until: float | None = None,
        cell: str | None = None,
        task: str | None = None,
        model: str | None = None,
        include_errors: bool = False,
    ) -> Iterator[Request]:
        sql = (
            "SELECT id, ts, duration_ms, status, requested_model, route_task, "
            "route_cell, prompt_tokens, completion_tokens, error "
            "FROM requests WHERE 1=1"
        )
        args: list = []
        if since is not None:
            sql += " AND ts >= ?"
            args.append(since)
        if until is not None:
            sql += " AND ts < ?"
            args.append(until)
        if cell:
            sql += " AND route_cell = ?"
            args.append(cell)
        if task:
            sql += " AND route_task = ?"
            args.append(task)
        if model:
            sql += " AND requested_model = ?"
            args.append(model)
        if not include_errors:
            sql += " AND error IS NULL"
        sql += " ORDER BY ts ASC"
        for row in self.conn.execute(sql, args):
            yield Request(
                id=row["id"],
                ts=row["ts"],
                duration_ms=row["duration_ms"],
                status=row["status"],
                requested_model=row["requested_model"],
                route_task=row["route_task"],
                route_cell=row["route_cell"],
                prompt_tokens=row["prompt_tokens"],
                completion_tokens=row["completion_tokens"],
                error=row["error"],
            )

    def window(self) -> tuple[float | None, float | None]:
        """Earliest and latest timestamp in the DB, or (None, None) if empty."""

        row = self.conn.execute(
            "SELECT MIN(ts) AS lo, MAX(ts) AS hi FROM requests"
        ).fetchone()
        return row["lo"], row["hi"]

"""ChronicleSource reads the chronicle SQLite schema correctly."""

from __future__ import annotations

import pytest

from ollacost.source import ChronicleSource


def test_iter_skips_errors_by_default(chronicle_db) -> None:
    with ChronicleSource(chronicle_db) as src:
        reqs = list(src.iter_requests())
    assert len(reqs) == 5
    assert all(r.error is None for r in reqs)


def test_iter_can_include_errors(chronicle_db) -> None:
    with ChronicleSource(chronicle_db) as src:
        reqs = list(src.iter_requests(include_errors=True))
    assert len(reqs) == 6
    assert any(r.error is not None for r in reqs)


def test_iter_filter_by_cell(chronicle_db) -> None:
    with ChronicleSource(chronicle_db) as src:
        reqs = list(src.iter_requests(cell="qwen3:8b@macstudio"))
    assert len(reqs) == 2
    assert all(r.route_cell == "qwen3:8b@macstudio" for r in reqs)


def test_iter_filter_by_task(chronicle_db) -> None:
    with ChronicleSource(chronicle_db) as src:
        reqs = list(src.iter_requests(task="rag"))
    assert len(reqs) == 1
    assert reqs[0].route_task == "rag"


def test_window_returns_min_max(chronicle_db) -> None:
    with ChronicleSource(chronicle_db) as src:
        lo, hi = src.window()
    assert lo is not None and hi is not None and hi > lo


def test_missing_db_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        ChronicleSource(tmp_path / "nope.db")

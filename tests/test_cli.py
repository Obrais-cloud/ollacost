"""CLI integration: run each command against the fixture DB."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from ollacost.cli import cli


def test_init_writes_pricing_yml(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "pricing.yml"
    result = runner.invoke(cli, ["init", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert out.exists()
    text = out.read_text()
    assert "claude-sonnet-4-6" in text
    assert "rate_usd_per_kwh" in text


def test_init_refuses_overwrite_without_force(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "pricing.yml"
    out.write_text("# pre-existing\n")
    result = runner.invoke(cli, ["init", "--out", str(out)])
    assert result.exit_code != 0
    assert "exists" in result.output
    assert out.read_text() == "# pre-existing\n"


def test_init_force_overwrites(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "pricing.yml"
    out.write_text("# stale\n")
    result = runner.invoke(cli, ["init", "--out", str(out), "--force"])
    assert result.exit_code == 0
    assert "claude-sonnet-4-6" in out.read_text()


def test_report_table_runs(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
    ])
    assert result.exit_code == 0, result.output
    assert "cloud equivalent" in result.output
    assert "savings" in result.output


def test_report_json(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml), "--json",
    ])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["totals"]["requests"] == 5
    assert data["totals"]["cloud_usd"] > 0
    assert "by_cell" in data and len(data["by_cell"]) > 0


def test_report_empty_window(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    # Window with zero matches: tomorrow
    result = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--since", "2099-01-01",
    ])
    assert result.exit_code == 0
    assert "No requests" in result.output


def test_breakdown_by_cell(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "breakdown", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--by", "cell", "--json",
    ])
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    cells = {r["key"] for r in rows}
    assert "qwen3:8b@macstudio" in cells
    assert "qwen3.5:27b@corsair" in cells


def test_breakdown_json_by_model(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "breakdown", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--by", "model", "--json",
    ])
    assert result.exit_code == 0
    data = json.loads(result.output)
    keys = {b["key"] for b in data}
    assert "claude-sonnet-4-6" in keys


def test_top_limits_rows(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "top", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "-n", "2", "--json",
    ])
    assert result.exit_code == 0
    rows = json.loads(result.output)
    assert len(rows) == 2
    # Sorted by cloud_usd descending
    assert rows[0]["cloud_usd"] >= rows[1]["cloud_usd"]


def test_compare_all_configured(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "compare", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
    ])
    assert result.exit_code == 0, result.output
    assert "claude-sonnet-4-6" in result.output
    assert "gpt-4o" in result.output


def test_compare_against_subset(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "compare", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--against", "claude-haiku-4-5",
        "--against", "gpt-4o-mini",
    ])
    assert result.exit_code == 0
    assert "haiku" in result.output
    assert "gpt-4o-mini" in result.output


def test_compare_warns_unknown(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "compare", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--against", "not-a-real-model",
        "--against", "claude-sonnet-4-6",
    ])
    assert result.exit_code == 0
    assert "skipping unknown" in result.output
    assert "claude-sonnet-4-6" in result.output


def test_filter_by_cell_through_cli(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--cell", "qwen3:8b@macstudio", "--json",
    ])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["totals"]["requests"] == 2


def test_since_iso_window(chronicle_db, pricing_yml) -> None:
    """ISO `--since` filters by timestamp. Fixture rows are dated 2026-05-10..12."""
    runner = CliRunner()
    inside = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--since", "2026-05-11", "--json",
    ])
    assert inside.exit_code == 0
    data = json.loads(inside.output)
    # 2026-05-11 onward keeps rows on the 11th and 12th — 3 of 5.
    assert data["totals"]["requests"] == 3


def test_since_relative_shorthand_parses(chronicle_db, pricing_yml) -> None:
    """`--since 1h` should parse and run; we just check it doesn't crash."""
    runner = CliRunner()
    result = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--since", "1h", "--json",
    ])
    assert result.exit_code == 0


def test_since_invalid_value(chronicle_db, pricing_yml) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [
        "report", "--db", str(chronicle_db), "--pricing", str(pricing_yml),
        "--since", "not-a-date",
    ])
    assert result.exit_code != 0

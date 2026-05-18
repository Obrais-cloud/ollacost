"""ollacost CLI.

Commands:
  init       — write a starter pricing.yml
  report     — total cloud-equivalent vs local-power cost across a window
  breakdown  — per-cell / per-task / per-model table
  top        — single-request hall of fame (most expensive cloud-equivalents)
  compare    — re-price the same window with a different cloud comparator
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Iterable

import click
from rich.console import Console
from rich.table import Table

from .cost import Attribution, Bucket, Report, aggregate, attribute_many
from .pricing import DEFAULT_PRICING_YAML, Pricing
from .source import ChronicleSource

console = Console()


def _parse_since(value: str | None) -> float | None:
    """Accept either an ISO date/datetime or a relative shorthand like '7d', '12h'."""

    if not value:
        return None
    value = value.strip()
    if value.endswith(("d", "h", "m")):
        try:
            n = float(value[:-1])
        except ValueError as e:
            raise click.BadParameter(f"invalid duration: {value}") from e
        unit = {"d": 86400, "h": 3600, "m": 60}[value[-1]]
        return dt.datetime.now().timestamp() - n * unit
    try:
        return dt.datetime.fromisoformat(value).timestamp()
    except ValueError as e:
        raise click.BadParameter(f"invalid date: {value}") from e


def _load(
    db: Path,
    pricing_path: Path,
    *,
    since: str | None = None,
    until: str | None = None,
    cell: str | None = None,
    task: str | None = None,
    model: str | None = None,
    include_errors: bool = False,
) -> tuple[list[Attribution], Pricing]:
    pricing = Pricing.load(pricing_path)
    since_ts = _parse_since(since)
    until_ts = _parse_since(until)
    with ChronicleSource(db) as src:
        attributions = attribute_many(
            src.iter_requests(
                since=since_ts,
                until=until_ts,
                cell=cell,
                task=task,
                model=model,
                include_errors=include_errors,
            ),
            pricing,
        )
    return attributions, pricing


def _fmt_usd(v: float) -> str:
    if v == 0:
        return "$0.00"
    if abs(v) < 0.01:
        return f"${v:.4f}"
    return f"${v:,.2f}"


def _fmt_ts(ts: float | None) -> str:
    if ts is None:
        return "—"
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _print_totals(report: Report, comparator_note: str = "") -> None:
    t = report.totals
    lo, hi = report.window
    table = Table(title=f"ollacost totals  ({_fmt_ts(lo)} → {_fmt_ts(hi)})", show_header=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("requests", f"{t.requests:,}")
    table.add_row("prompt tokens", f"{t.prompt_tokens:,}")
    table.add_row("completion tokens", f"{t.completion_tokens:,}")
    table.add_row("compute time", f"{t.duration_s:,.1f} s")
    table.add_row("[bold]cloud equivalent[/]", f"[bold]{_fmt_usd(t.cloud_usd)}[/]")
    table.add_row("local power cost", _fmt_usd(t.power_usd))
    table.add_row("[bold green]savings[/]", f"[bold green]{_fmt_usd(t.savings_usd)}[/]")
    if comparator_note:
        table.add_row("cloud comparator", comparator_note)
    console.print(table)


def _bucket_table(title: str, buckets: list[Bucket], key_label: str) -> Table:
    table = Table(title=title, show_lines=False)
    table.add_column(key_label)
    table.add_column("n", justify="right")
    table.add_column("tokens in", justify="right")
    table.add_column("tokens out", justify="right")
    table.add_column("cloud $", justify="right")
    table.add_column("power $", justify="right")
    table.add_column("savings $", justify="right", style="green")
    for b in buckets:
        table.add_row(
            b.key,
            f"{b.requests:,}",
            f"{b.prompt_tokens:,}",
            f"{b.completion_tokens:,}",
            _fmt_usd(b.cloud_usd),
            _fmt_usd(b.power_usd),
            _fmt_usd(b.savings_usd),
        )
    return table


@click.group()
@click.version_option()
def cli() -> None:
    """Cost attribution for an Ollama fleet, computed from an ollachronicle SQLite log."""


@cli.command()
@click.option("-o", "--out", type=click.Path(path_type=Path), default=Path("pricing.yml"),
              show_default=True, help="Where to write the starter pricing config.")
@click.option("--force", is_flag=True, help="Overwrite if the file already exists.")
def init(out: Path, force: bool) -> None:
    """Write a starter pricing.yml you can edit for your fleet + power rates."""

    if out.exists() and not force:
        raise click.ClickException(f"{out} exists. Pass --force to overwrite.")
    out.write_text(DEFAULT_PRICING_YAML)
    console.print(f"[green]wrote[/] {out}  ({len(DEFAULT_PRICING_YAML)} bytes)")
    console.print("Tune `cloud.default`, the model rates, your power rate, and node wattages.")


_common_filter_opts = [
    click.option("--db", type=click.Path(exists=True, dir_okay=False, path_type=Path),
                 default=Path.home() / ".local/share/ollachronicle/chronicle.db",
                 show_default=True, help="Chronicle SQLite database to read."),
    click.option("--pricing", "pricing_path", type=click.Path(exists=True, dir_okay=False, path_type=Path),
                 default=Path("pricing.yml"), show_default=True, help="Pricing config YAML."),
    click.option("--since", default=None,
                 help="Window start. ISO datetime or shorthand like '7d', '12h', '30m'."),
    click.option("--until", default=None, help="Window end (same syntax as --since)."),
    click.option("--cell", default=None, help="Filter to a single ollarouter cell, e.g. 'qwen3:8b@macstudio'."),
    click.option("--task", default=None, help="Filter to a single task hint."),
    click.option("--model", default=None, help="Filter to a single requested model."),
    click.option("--include-errors", is_flag=True, help="Include failed requests."),
]


def _apply_filter_opts(fn):
    for opt in reversed(_common_filter_opts):
        fn = opt(fn)
    return fn


@cli.command()
@_apply_filter_opts
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of a table.")
def report(db: Path, pricing_path: Path, since: str | None, until: str | None,
           cell: str | None, task: str | None, model: str | None,
           include_errors: bool, as_json: bool) -> None:
    """Headline totals: cloud equivalent, local power, savings."""

    attributions, pricing = _load(
        db, pricing_path,
        since=since, until=until, cell=cell, task=task, model=model,
        include_errors=include_errors,
    )
    rep = aggregate(attributions, pricing)
    if as_json:
        click.echo(json.dumps(_report_to_dict(rep), indent=2))
        return
    if rep.totals.requests == 0:
        console.print("[yellow]No requests in this window.[/]")
        return
    _print_totals(rep, comparator_note=f"default {pricing.cloud_default}")


@cli.command()
@_apply_filter_opts
@click.option("--by", type=click.Choice(["cell", "task", "model", "day"]),
              default="cell", show_default=True, help="Dimension to break down by.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of a table.")
def breakdown(db: Path, pricing_path: Path, since: str | None, until: str | None,
              cell: str | None, task: str | None, model: str | None,
              include_errors: bool, by: str, as_json: bool) -> None:
    """Per-cell / per-task / per-model / per-day breakdown."""

    attributions, pricing = _load(
        db, pricing_path,
        since=since, until=until, cell=cell, task=task, model=model,
        include_errors=include_errors,
    )
    rep = aggregate(attributions, pricing)
    buckets = {
        "cell": rep.by_cell,
        "task": rep.by_task,
        "model": rep.by_model,
        "day": rep.by_day,
    }[by]
    if as_json:
        click.echo(json.dumps([_bucket_to_dict(b) for b in buckets], indent=2))
        return
    if not buckets:
        console.print("[yellow]No requests in this window.[/]")
        return
    console.print(_bucket_table(f"by {by}", buckets, key_label=by))


@cli.command()
@_apply_filter_opts
@click.option("-n", "--limit", default=20, show_default=True, help="How many requests to show.")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of a table.")
def top(db: Path, pricing_path: Path, since: str | None, until: str | None,
        cell: str | None, task: str | None, model: str | None,
        include_errors: bool, limit: int, as_json: bool) -> None:
    """Most-expensive individual requests by cloud-equivalent dollars."""

    attributions, _ = _load(
        db, pricing_path,
        since=since, until=until, cell=cell, task=task, model=model,
        include_errors=include_errors,
    )
    attributions.sort(key=lambda a: a.cloud_usd, reverse=True)
    rows = attributions[:limit]
    if as_json:
        click.echo(json.dumps([_attr_to_dict(a) for a in rows], indent=2))
        return
    if not rows:
        console.print("[yellow]No requests in this window.[/]")
        return
    table = Table(title=f"top {len(rows)} requests by cloud-equivalent $")
    table.add_column("id", justify="right")
    table.add_column("ts")
    table.add_column("cell")
    table.add_column("task")
    table.add_column("in", justify="right")
    table.add_column("out", justify="right")
    table.add_column("dur", justify="right")
    table.add_column("cloud $", justify="right")
    table.add_column("savings $", justify="right", style="green")
    for a in rows:
        table.add_row(
            str(a.request_id),
            _fmt_ts(a.ts),
            a.cell or "—",
            a.task or "—",
            f"{a.prompt_tokens:,}",
            f"{a.completion_tokens:,}",
            f"{a.duration_s:.1f}s",
            _fmt_usd(a.cloud_usd),
            _fmt_usd(a.savings_usd),
        )
    console.print(table)


@cli.command()
@_apply_filter_opts
@click.option("--against", multiple=True,
              help="Cloud model name to compare against (repeatable). Defaults to all configured cloud models.")
def compare(db: Path, pricing_path: Path, since: str | None, until: str | None,
            cell: str | None, task: str | None, model: str | None,
            include_errors: bool, against: tuple[str, ...]) -> None:
    """Re-price the same window against several cloud comparators side-by-side."""

    pricing = Pricing.load(pricing_path)
    candidates = list(against) if against else list(pricing.cloud_models.keys())
    if not candidates:
        raise click.ClickException("No cloud models configured. Add some to pricing.yml or pass --against.")

    since_ts = _parse_since(since)
    until_ts = _parse_since(until)
    with ChronicleSource(db) as src:
        reqs = list(src.iter_requests(
            since=since_ts, until=until_ts, cell=cell, task=task, model=model,
            include_errors=include_errors,
        ))

    if not reqs:
        console.print("[yellow]No requests in this window.[/]")
        return

    # Power cost is comparator-independent, compute once.
    power_total = 0.0
    prompt_total = 0
    completion_total = 0
    for r in reqs:
        node_power = pricing.power_for(r.route_cell)
        power_total += node_power.energy_kwh(r.duration_s) * pricing.power_rate_usd_per_kwh
        prompt_total += int(r.prompt_tokens or 0)
        completion_total += int(r.completion_tokens or 0)

    table = Table(title=f"compare across {len(candidates)} cloud comparators  ({len(reqs):,} requests)")
    table.add_column("comparator")
    table.add_column("cloud $", justify="right")
    table.add_column("power $", justify="right")
    table.add_column("savings $", justify="right", style="green")
    for name in candidates:
        if name not in pricing.cloud_models:
            console.print(f"[yellow]skipping unknown comparator {name}[/]")
            continue
        m = pricing.cloud_models[name]
        cloud_usd = m.cost(prompt_total, completion_total)
        table.add_row(
            name,
            _fmt_usd(cloud_usd),
            _fmt_usd(power_total),
            _fmt_usd(cloud_usd - power_total),
        )
    console.print(table)


# --- JSON serialization helpers --------------------------------------------------


def _attr_to_dict(a: Attribution) -> dict:
    return {
        "request_id": a.request_id,
        "ts": a.ts,
        "cell": a.cell,
        "task": a.task,
        "requested_model": a.requested_model,
        "cloud_model": a.cloud_model,
        "prompt_tokens": a.prompt_tokens,
        "completion_tokens": a.completion_tokens,
        "duration_s": a.duration_s,
        "cloud_usd": round(a.cloud_usd, 6),
        "power_usd": round(a.power_usd, 6),
        "savings_usd": round(a.savings_usd, 6),
    }


def _bucket_to_dict(b: Bucket) -> dict:
    return {
        "key": b.key,
        "requests": b.requests,
        "prompt_tokens": b.prompt_tokens,
        "completion_tokens": b.completion_tokens,
        "duration_s": round(b.duration_s, 3),
        "cloud_usd": round(b.cloud_usd, 6),
        "power_usd": round(b.power_usd, 6),
        "savings_usd": round(b.savings_usd, 6),
    }


def _report_to_dict(r: Report) -> dict:
    return {
        "window": {"start": r.window[0], "end": r.window[1]},
        "cloud_comparator": r.cloud_comparator,
        "totals": _bucket_to_dict(r.totals),
        "by_cell": [_bucket_to_dict(b) for b in r.by_cell],
        "by_task": [_bucket_to_dict(b) for b in r.by_task],
        "by_model": [_bucket_to_dict(b) for b in r.by_model],
        "by_day": [_bucket_to_dict(b) for b in r.by_day],
    }


if __name__ == "__main__":  # pragma: no cover
    cli()

"""Cost attribution + aggregation."""

from __future__ import annotations

from ollacost.cost import aggregate, attribute, attribute_many
from ollacost.source import ChronicleSource, Request


def test_attribute_uses_requested_model_for_cloud(pricing) -> None:
    r = Request(
        id=1, ts=0.0, duration_ms=1000, status=200,
        requested_model="claude-sonnet-4-6", route_task="rag",
        route_cell="qwen3.5:27b@corsair",
        prompt_tokens=1000, completion_tokens=500, error=None,
    )
    a = attribute(r, pricing)
    # 1000 in @ 3.00/M + 500 out @ 15.00/M = 0.003 + 0.0075 = 0.0105
    assert a.cloud_usd == 0.0105
    assert a.cloud_model == "claude-sonnet-4-6"


def test_attribute_power_uses_node_from_cell(pricing) -> None:
    r = Request(
        id=1, ts=0.0, duration_ms=3_600_000, status=200,  # 1 hour
        requested_model=None, route_task=None,
        route_cell="qwen3:8b@macstudio",  # 180 W
        prompt_tokens=0, completion_tokens=0, error=None,
    )
    a = attribute(r, pricing)
    # 180W * 1h = 0.18 kWh * 0.24/kWh = 0.0432
    assert round(a.power_usd, 4) == 0.0432


def test_attribute_falls_back_for_unknown_model(pricing) -> None:
    r = Request(
        id=1, ts=0.0, duration_ms=0, status=200,
        requested_model="some-future-model", route_task=None, route_cell=None,
        prompt_tokens=100, completion_tokens=100, error=None,
    )
    a = attribute(r, pricing)
    assert a.cloud_model == "claude-sonnet-4-6"


def test_aggregate_totals_match_attributions(chronicle_db, pricing) -> None:
    with ChronicleSource(chronicle_db) as src:
        attrs = attribute_many(src.iter_requests(), pricing)
    rep = aggregate(attrs, pricing)
    assert rep.totals.requests == len(attrs)
    assert rep.totals.cloud_usd == sum(a.cloud_usd for a in attrs)
    assert rep.totals.power_usd == sum(a.power_usd for a in attrs)


def test_aggregate_breakdowns_partition_totals(chronicle_db, pricing) -> None:
    with ChronicleSource(chronicle_db) as src:
        attrs = attribute_many(src.iter_requests(), pricing)
    rep = aggregate(attrs, pricing)
    for dim in (rep.by_cell, rep.by_task, rep.by_model):
        assert round(sum(b.cloud_usd for b in dim), 8) == round(rep.totals.cloud_usd, 8)
        assert sum(b.requests for b in dim) == rep.totals.requests


def test_aggregate_by_day_is_chronological(chronicle_db, pricing) -> None:
    with ChronicleSource(chronicle_db) as src:
        attrs = attribute_many(src.iter_requests(), pricing)
    rep = aggregate(attrs, pricing)
    keys = [b.key for b in rep.by_day]
    assert keys == sorted(keys)


def test_aggregate_empty_input(pricing) -> None:
    rep = aggregate([], pricing)
    assert rep.totals.requests == 0
    assert rep.totals.cloud_usd == 0.0
    assert rep.by_cell == []
    assert rep.window == (None, None)


def test_savings_is_cloud_minus_power(pricing) -> None:
    r = Request(
        id=1, ts=0.0, duration_ms=1000, status=200,
        requested_model="claude-sonnet-4-6", route_task=None,
        route_cell="x@corsair",
        prompt_tokens=10_000, completion_tokens=10_000, error=None,
    )
    a = attribute(r, pricing)
    assert round(a.savings_usd, 8) == round(a.cloud_usd - a.power_usd, 8)
    assert a.savings_usd > 0  # 10k+10k tokens vs 1s of compute: cloud > power

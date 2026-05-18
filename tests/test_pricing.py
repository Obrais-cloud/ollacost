"""Pricing config loading + lookup."""

from __future__ import annotations

from ollacost.pricing import DEFAULT_PRICING_YAML, Pricing


def test_cloud_lookup_falls_back_to_default(pricing: Pricing) -> None:
    name, m = pricing.cloud_for("not-a-real-model")
    assert name == "claude-sonnet-4-6"
    assert m.input == 3.00


def test_cloud_lookup_hits_named_model(pricing: Pricing) -> None:
    name, m = pricing.cloud_for("gpt-4o-mini")
    assert name == "gpt-4o-mini"
    assert m.output == 0.60


def test_cloud_cost_formula(pricing: Pricing) -> None:
    m = pricing.cloud_models["claude-sonnet-4-6"]
    # 1M input + 500K output: 3.00 + 7.50 = 10.50
    assert m.cost(1_000_000, 500_000) == 10.5


def test_power_lookup_uses_node_from_cell(pricing: Pricing) -> None:
    p = pricing.power_for("qwen3:8b@macstudio")
    assert p.active_w == 180


def test_power_lookup_unknown_node_uses_default(pricing: Pricing) -> None:
    p = pricing.power_for("qwen3:8b@ghost-node")
    assert p.active_w == pricing.power_default.active_w


def test_power_lookup_no_cell_uses_default(pricing: Pricing) -> None:
    p = pricing.power_for(None)
    assert p.active_w == pricing.power_default.active_w


def test_default_yaml_parses() -> None:
    import yaml
    p = Pricing.from_dict(yaml.safe_load(DEFAULT_PRICING_YAML))
    assert p.cloud_default in p.cloud_models
    assert "corsair" in p.node_power


def test_empty_config_does_not_crash() -> None:
    p = Pricing.from_dict({})
    name, m = p.cloud_for(None)
    assert name == "(none)"
    assert m.input == 0.0

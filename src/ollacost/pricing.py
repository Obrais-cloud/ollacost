"""Pricing config: cloud comparators + local power model.

The pricing YAML has two top-level sections:

  cloud:                          # cloud comparators, dollar amounts per 1M tokens
    default: claude-sonnet-4-6
    models:
      claude-sonnet-4-6: { input: 3.00, output: 15.00 }
      gpt-4o:            { input: 5.00, output: 15.00 }

  power:                          # local electricity cost
    rate_usd_per_kwh: 0.24        # ConEd Brooklyn ballpark
    nodes:                        # per-node draw while a request is in flight, in watts
      corsair:   { idle_w: 80,  active_w: 380 }
      macstudio: { idle_w: 40,  active_w: 180 }
      alienware: { idle_w: 65,  active_w: 520 }
    default: { idle_w: 50, active_w: 200 }

Cells use the ollarouter format `model@node`; the node side is used to look up
the power profile. Cloud comparators are picked by ollachronicle's
`requested_model` if it appears in `cloud.models`, otherwise the cloud default
is used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class CloudModelPricing:
    """USD per 1M tokens (input / output)."""

    input: float
    output: float

    def cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (prompt_tokens * self.input + completion_tokens * self.output) / 1_000_000


@dataclass
class NodePower:
    """Wattage profile for one fleet node."""

    idle_w: float
    active_w: float

    def energy_kwh(self, active_seconds: float) -> float:
        return (self.active_w * active_seconds) / 3_600_000.0


@dataclass
class Pricing:
    cloud_models: dict[str, CloudModelPricing] = field(default_factory=dict)
    cloud_default: str = "claude-sonnet-4-6"
    power_rate_usd_per_kwh: float = 0.20
    node_power: dict[str, NodePower] = field(default_factory=dict)
    power_default: NodePower = field(default_factory=lambda: NodePower(idle_w=50, active_w=200))

    @classmethod
    def load(cls, path: Path | str) -> "Pricing":
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict) -> "Pricing":
        cloud = data.get("cloud") or {}
        power = data.get("power") or {}

        models: dict[str, CloudModelPricing] = {}
        for name, spec in (cloud.get("models") or {}).items():
            models[name] = CloudModelPricing(
                input=float(spec["input"]),
                output=float(spec["output"]),
            )

        nodes: dict[str, NodePower] = {}
        for name, spec in (power.get("nodes") or {}).items():
            nodes[name] = NodePower(
                idle_w=float(spec.get("idle_w", 50)),
                active_w=float(spec.get("active_w", 200)),
            )

        default_node_spec = power.get("default") or {}
        default_node = NodePower(
            idle_w=float(default_node_spec.get("idle_w", 50)),
            active_w=float(default_node_spec.get("active_w", 200)),
        )

        return cls(
            cloud_models=models,
            cloud_default=cloud.get("default") or "claude-sonnet-4-6",
            power_rate_usd_per_kwh=float(power.get("rate_usd_per_kwh", 0.20)),
            node_power=nodes,
            power_default=default_node,
        )

    def cloud_for(self, requested_model: str | None) -> tuple[str, CloudModelPricing]:
        """Pick the cloud comparator for a logged request.

        Tries the requested model, then the default, then a sentinel free model.
        """

        if requested_model and requested_model in self.cloud_models:
            return requested_model, self.cloud_models[requested_model]
        if self.cloud_default in self.cloud_models:
            return self.cloud_default, self.cloud_models[self.cloud_default]
        # No pricing configured at all — caller should treat as "no cloud data".
        return "(none)", CloudModelPricing(input=0.0, output=0.0)

    def power_for(self, cell: str | None) -> NodePower:
        """Pick the node power profile from a `model@node` cell string."""

        if not cell or "@" not in cell:
            return self.power_default
        node = cell.split("@", 1)[1].strip()
        return self.node_power.get(node, self.power_default)


DEFAULT_PRICING_YAML = """\
# ollacost pricing config — copy and tune for your fleet + local power rates.
#
# `cloud.models` and `cloud.default` define the cloud comparator used to
# answer "what would this have cost if I'd run it on a hosted API?". The
# requested model (whatever the client put in `model:` before ollarouter
# rewrote it) is matched first; if it doesn't appear here, `cloud.default`
# is used.
#
# `power` is the local electricity model. `rate_usd_per_kwh` is your
# marginal rate. `power.nodes` is per-node wattage while serving a request;
# the node name is the right-hand side of `model@node` (the ollarouter
# cell format). `power.default` is used for unknown nodes.

cloud:
  default: claude-sonnet-4-6
  # USD per 1 million tokens. Update when providers change rates.
  models:
    claude-sonnet-4-6:   { input: 3.00,  output: 15.00 }
    claude-opus-4-6:     { input: 15.00, output: 75.00 }
    claude-haiku-4-5:    { input: 1.00,  output: 5.00  }
    gpt-4o:              { input: 2.50,  output: 10.00 }
    gpt-4o-mini:         { input: 0.15,  output: 0.60  }
    gemini-2-5-pro:      { input: 1.25,  output: 10.00 }
    deepseek-chat:       { input: 0.27,  output: 1.10  }

power:
  rate_usd_per_kwh: 0.24
  default: { idle_w: 50, active_w: 200 }
  nodes:
    # Brais's fleet — tune to your hardware.
    corsair:   { idle_w: 80, active_w: 380 }
    macstudio: { idle_w: 40, active_w: 180 }
    alienware: { idle_w: 65, active_w: 520 }
"""

"""Cost attribution engine.

Given an iterable of `Request` rows and a `Pricing` config, compute:

- cloud-equivalent USD (what those tokens would have cost on a hosted API)
- local-power USD (electricity to serve those requests at active wattage)
- savings USD = cloud - power

Aggregations are produced as flat dataclass lists so the CLI layer can format
them without re-deriving anything.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .pricing import Pricing
from .source import Request


@dataclass
class Attribution:
    """Per-request cost decomposition."""

    request_id: int
    ts: float
    cell: str | None
    task: str | None
    requested_model: str | None
    cloud_model: str
    prompt_tokens: int
    completion_tokens: int
    duration_s: float
    cloud_usd: float
    power_usd: float

    @property
    def savings_usd(self) -> float:
        return self.cloud_usd - self.power_usd


@dataclass
class Bucket:
    """Aggregated cost for one slice (cell / task / model / day)."""

    key: str
    requests: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_s: float = 0.0
    cloud_usd: float = 0.0
    power_usd: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def savings_usd(self) -> float:
        return self.cloud_usd - self.power_usd

    @property
    def avg_duration_s(self) -> float:
        return self.duration_s / self.requests if self.requests else 0.0

    @property
    def cloud_per_request_usd(self) -> float:
        return self.cloud_usd / self.requests if self.requests else 0.0


@dataclass
class Report:
    """Top-level result of an analysis run."""

    totals: Bucket
    by_cell: list[Bucket] = field(default_factory=list)
    by_task: list[Bucket] = field(default_factory=list)
    by_model: list[Bucket] = field(default_factory=list)
    by_day: list[Bucket] = field(default_factory=list)
    cloud_comparator: str = ""
    window: tuple[float | None, float | None] = (None, None)


def attribute(request: Request, pricing: Pricing) -> Attribution:
    """Compute cloud + power cost for a single request."""

    prompt = int(request.prompt_tokens or 0)
    completion = int(request.completion_tokens or 0)
    cloud_name, cloud_pricing = pricing.cloud_for(request.requested_model)
    cloud_usd = cloud_pricing.cost(prompt, completion)
    node_power = pricing.power_for(request.route_cell)
    energy_kwh = node_power.energy_kwh(request.duration_s)
    power_usd = energy_kwh * pricing.power_rate_usd_per_kwh
    return Attribution(
        request_id=request.id,
        ts=request.ts,
        cell=request.route_cell,
        task=request.route_task,
        requested_model=request.requested_model,
        cloud_model=cloud_name,
        prompt_tokens=prompt,
        completion_tokens=completion,
        duration_s=request.duration_s,
        cloud_usd=cloud_usd,
        power_usd=power_usd,
    )


def attribute_many(requests: Iterable[Request], pricing: Pricing) -> list[Attribution]:
    return [attribute(r, pricing) for r in requests]


def _day_key(ts: float) -> str:
    import datetime as dt

    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def aggregate(attributions: list[Attribution], pricing: Pricing) -> Report:
    """Roll up per-request attributions into a Report."""

    totals = Bucket(key="total")
    by_cell: dict[str, Bucket] = defaultdict(lambda: Bucket(key=""))
    by_task: dict[str, Bucket] = defaultdict(lambda: Bucket(key=""))
    by_model: dict[str, Bucket] = defaultdict(lambda: Bucket(key=""))
    by_day: dict[str, Bucket] = defaultdict(lambda: Bucket(key=""))

    for a in attributions:
        for bucket in (
            totals,
            by_cell[a.cell or "(unrouted)"],
            by_task[a.task or "(none)"],
            by_model[a.requested_model or "(unset)"],
            by_day[_day_key(a.ts)],
        ):
            bucket.requests += 1
            bucket.prompt_tokens += a.prompt_tokens
            bucket.completion_tokens += a.completion_tokens
            bucket.duration_s += a.duration_s
            bucket.cloud_usd += a.cloud_usd
            bucket.power_usd += a.power_usd

    def finalize(d: dict[str, Bucket], sort: str = "cloud") -> list[Bucket]:
        for key, b in d.items():
            b.key = key
        out = list(d.values())
        if sort == "cloud":
            out.sort(key=lambda b: b.cloud_usd, reverse=True)
        elif sort == "day":
            out.sort(key=lambda b: b.key)
        return out

    window_ts = (
        min((a.ts for a in attributions), default=None),
        max((a.ts for a in attributions), default=None),
    )

    return Report(
        totals=totals,
        by_cell=finalize(by_cell),
        by_task=finalize(by_task),
        by_model=finalize(by_model),
        by_day=finalize(by_day, sort="day"),
        cloud_comparator=pricing.cloud_default,
        window=window_ts,
    )

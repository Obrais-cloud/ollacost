"""Cloud API pricing database and local-to-cloud model mapping.

Pricing as of April 2026. All costs in USD per 1M tokens.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path

CUSTOM_PRICING_PATH = Path.home() / ".ollacost" / "pricing.json"


@dataclass(frozen=True)
class CloudModel:
    provider: str
    name: str
    input_per_mtok: float   # USD per 1M input tokens
    output_per_mtok: float  # USD per 1M output tokens
    tier: str               # "frontier", "mid", "budget"


# Cloud API pricing — April 2026
CLOUD_MODELS: dict[str, CloudModel] = {
    # Anthropic
    "claude-opus-4.6":   CloudModel("Anthropic", "Claude Opus 4.6",   5.00, 25.00, "frontier"),
    "claude-sonnet-4.6": CloudModel("Anthropic", "Claude Sonnet 4.6", 3.00, 15.00, "mid"),
    "claude-haiku-4.5":  CloudModel("Anthropic", "Claude Haiku 4.5",  1.00,  5.00, "budget"),
    # OpenAI
    "gpt-5":             CloudModel("OpenAI", "GPT-5",               10.00, 30.00, "frontier"),
    "gpt-4.1":           CloudModel("OpenAI", "GPT-4.1",             2.00,  8.00,  "mid"),
    "gpt-4.1-mini":      CloudModel("OpenAI", "GPT-4.1 Mini",        0.40,  1.60,  "budget"),
    "gpt-4.1-nano":      CloudModel("OpenAI", "GPT-4.1 Nano",        0.10,  0.40,  "budget"),
    # Google
    "gemini-2.5-pro":    CloudModel("Google", "Gemini 2.5 Pro",       1.25, 10.00, "mid"),
    "gemini-2.5-flash":  CloudModel("Google", "Gemini 2.5 Flash",     0.15,  0.60, "budget"),
}


@dataclass(frozen=True)
class ModelMapping:
    """Maps a local Ollama model pattern to a cloud equivalent."""
    pattern: str          # regex pattern to match ollama model names
    cloud_key: str        # key into CLOUD_MODELS
    quality_ratio: float  # 0.0-1.0, estimated quality vs cloud equivalent
    notes: str = ""


# Maps local Ollama model families → cloud API equivalents
# quality_ratio: rough estimate of how the local model compares to the cloud one
# This determines which cloud model it "replaces" for cost calculation
MODEL_MAPPINGS: list[ModelMapping] = [
    # Frontier-class (70B+)
    ModelMapping(r"llama3\.1:405b",         "gpt-5",             0.85, "405B competitive with GPT-5 on many tasks"),
    ModelMapping(r"llama3\.\d+:70b",        "gpt-4.1",           0.80, "70B models ≈ GPT-4.1 tier"),
    ModelMapping(r"qwen2\.5:72b",           "gpt-4.1",           0.80),
    ModelMapping(r"qwen2\.5-coder:32b",     "gpt-4.1",           0.75, "Strong coding model"),
    ModelMapping(r"deepseek-v3",            "gpt-4.1",           0.85),
    ModelMapping(r"deepseek-r1:70b",        "gpt-5",             0.80, "Reasoning model"),
    ModelMapping(r"deepseek-r1:32b",        "claude-sonnet-4.6", 0.70),
    ModelMapping(r"command-r-plus",         "gpt-4.1",           0.75),
    ModelMapping(r"mixtral:8x22b",          "gpt-4.1",           0.75),
    ModelMapping(r"mixtral:8x7b",           "gpt-4.1-mini",      0.70),

    # Mid-tier (7B-34B)
    ModelMapping(r"llama3\.\d+:8b",         "gpt-4.1-mini",      0.65),
    ModelMapping(r"llama3\.\d+:3b",         "gpt-4.1-nano",      0.50),
    ModelMapping(r"llama3\.\d+:\d+b",       "gpt-4.1-mini",      0.65, "Default llama3 sizes"),
    ModelMapping(r"gemma2?:\d+b",           "gemini-2.5-flash",  0.60),
    ModelMapping(r"gemma3:\d+b",            "gemini-2.5-flash",  0.65),
    ModelMapping(r"phi3?:.*",               "gpt-4.1-mini",      0.60),
    ModelMapping(r"phi4:.*",                "gpt-4.1-mini",      0.65),
    ModelMapping(r"mistral:.*",             "gpt-4.1-mini",      0.65),
    ModelMapping(r"qwen2\.5:\d+b",          "gpt-4.1-mini",      0.65),
    ModelMapping(r"qwen2\.5-coder:\d+b",    "gpt-4.1-mini",      0.65),
    ModelMapping(r"codellama:.*",           "gpt-4.1-mini",      0.55),
    ModelMapping(r"starcoder2?:.*",         "gpt-4.1-mini",      0.55),
    ModelMapping(r"command-r(?!-plus).*",   "gpt-4.1-mini",      0.65),
    ModelMapping(r"yi:.*",                  "gpt-4.1-mini",      0.60),
    ModelMapping(r"solar:.*",               "gpt-4.1-mini",      0.55),
    ModelMapping(r"nous-hermes.*",          "gpt-4.1-mini",      0.60),
    ModelMapping(r"neural-chat.*",          "gpt-4.1-mini",      0.50),
    ModelMapping(r"dolphin.*",              "gpt-4.1-mini",      0.55),
    ModelMapping(r"wizard.*",              "gpt-4.1-mini",       0.55),
    ModelMapping(r"openchat.*",            "gpt-4.1-mini",       0.55),
    ModelMapping(r"zephyr.*",              "gpt-4.1-mini",       0.55),

    # Vision models
    ModelMapping(r"llava.*",               "gpt-4.1",            0.55, "Vision model"),
    ModelMapping(r"bakllava.*",            "gpt-4.1-mini",       0.45, "Vision model"),

    # Embedding models (compared to OpenAI embeddings)
    ModelMapping(r"nomic-embed.*",         "gpt-4.1-nano",       0.70, "Embedding model"),
    ModelMapping(r"mxbai-embed.*",         "gpt-4.1-nano",       0.70, "Embedding model"),
    ModelMapping(r"all-minilm.*",          "gpt-4.1-nano",       0.60, "Embedding model"),

    # DeepSeek general
    ModelMapping(r"deepseek-r1:\d+b",      "gpt-4.1-mini",      0.65),
    ModelMapping(r"deepseek-coder.*",      "gpt-4.1-mini",       0.65),
    ModelMapping(r"deepseek.*",            "gpt-4.1-mini",       0.60),

    # Catch-all: unknown models mapped to budget tier
    ModelMapping(r".*",                    "gpt-4.1-mini",       0.50, "Unknown model — mapped to budget tier"),
]


def find_cloud_equivalent(ollama_model: str) -> tuple[CloudModel, float]:
    """Find the cloud API equivalent for a local Ollama model.

    Returns (cloud_model, quality_ratio).
    """
    # Strip tag if present (e.g., "llama3.1:8b-instruct-q4_0" → "llama3.1:8b")
    # But keep the size parameter
    name = ollama_model.lower().strip()

    # Try custom pricing first
    custom = _load_custom_pricing()
    if name in custom:
        entry = custom[name]
        cloud = CloudModel(
            provider=entry.get("provider", "Custom"),
            name=entry.get("name", name),
            input_per_mtok=entry["input_per_mtok"],
            output_per_mtok=entry["output_per_mtok"],
            tier=entry.get("tier", "custom"),
        )
        return cloud, entry.get("quality_ratio", 0.70)

    for mapping in MODEL_MAPPINGS:
        if re.match(mapping.pattern, name):
            return CLOUD_MODELS[mapping.cloud_key], mapping.quality_ratio

    # Should never reach here due to catch-all, but just in case
    return CLOUD_MODELS["gpt-4.1-mini"], 0.50


def calculate_cloud_cost(
    prompt_tokens: int,
    completion_tokens: int,
    cloud_model: CloudModel,
) -> float:
    """Calculate what this usage would have cost on a cloud API. Returns USD."""
    input_cost = (prompt_tokens / 1_000_000) * cloud_model.input_per_mtok
    output_cost = (completion_tokens / 1_000_000) * cloud_model.output_per_mtok
    return input_cost + output_cost


def calculate_electricity_cost(
    duration_ms: int,
    watts: float = 200.0,
    cost_per_kwh: float = 0.12,
) -> float:
    """Estimate electricity cost for a given inference duration.

    Args:
        duration_ms: Inference duration in milliseconds.
        watts: Average system power draw during inference (default 200W).
        cost_per_kwh: Electricity cost per kWh (default US avg $0.12).

    Returns: Cost in USD.
    """
    hours = duration_ms / 3_600_000
    kwh = (watts / 1000) * hours
    return kwh * cost_per_kwh


def _load_custom_pricing() -> dict:
    """Load user-defined custom pricing overrides."""
    if CUSTOM_PRICING_PATH.exists():
        try:
            return json.loads(CUSTOM_PRICING_PATH.read_text())
        except (json.JSONDecodeError, KeyError):
            return {}
    return {}


def list_cloud_models() -> list[dict]:
    """List all cloud models with pricing."""
    return [
        {
            "key": key,
            "provider": m.provider,
            "name": m.name,
            "input_per_mtok": m.input_per_mtok,
            "output_per_mtok": m.output_per_mtok,
            "tier": m.tier,
        }
        for key, m in CLOUD_MODELS.items()
    ]


def list_mappings() -> list[dict]:
    """List all model mappings."""
    return [
        {
            "pattern": m.pattern,
            "cloud_equivalent": CLOUD_MODELS[m.cloud_key].name,
            "provider": CLOUD_MODELS[m.cloud_key].provider,
            "quality_ratio": m.quality_ratio,
            "notes": m.notes,
        }
        for m in MODEL_MAPPINGS
    ]

# ollacost

Cloud API cost savings calculator for your Ollama fleet. See exactly how much money you're saving by running inference locally instead of paying per-token cloud APIs.

Reads usage data from [ollameter](../ollameter) and maps every request to its cloud API equivalent (OpenAI, Anthropic, Google), factoring in electricity costs for a true net savings number.

## Why

You're running a fleet of Ollama nodes. You know it's cheaper than cloud APIs. But *how much* cheaper? ollacost answers that with real numbers from your actual usage.

## Install

```bash
pip install -e .
```

## Quick Start

```bash
# If you have ollameter running, just:
ollacost report

# Try it without ollameter — generates realistic demo data:
ollacost demo

# See what cloud models your local models map to:
ollacost models

# Simulate a specific workload:
ollacost simulate -m "llama3.1:70b" -p 50000 -c 10000
```

## Commands

### `ollacost report`

Main savings report — shows total cloud cost avoided, electricity cost, and net savings with per-model breakdown.

```bash
ollacost report                       # Last 30 days
ollacost report -d 7                  # Last 7 days
ollacost report -m llama3.1           # Filter by model
ollacost report -n corsair            # Filter by node
ollacost report -w 350 --kwh 0.15    # Custom power draw and electricity rate
ollacost report --json                # JSON output (pipe to jq, etc.)
```

### `ollacost savings`

Daily timeline showing savings accumulation over time with sparkline bars.

```bash
ollacost savings -d 14     # Last 2 weeks
ollacost savings --json    # JSON for dashboards
```

### `ollacost models`

Show the full pricing database and local-to-cloud model mappings.

```bash
ollacost models            # Table view
ollacost models --json     # JSON for scripting
```

### `ollacost simulate`

Estimate costs for a hypothetical workload without needing real data.

```bash
ollacost simulate -m "deepseek-r1:32b" -p 100000 -c 20000
ollacost simulate -m "llama3.1:70b" -p 50000 -c 10000 -w 350
```

### `ollacost demo`

Generate realistic demo data (3 nodes, 11 models, 30 days) and show the full report. Good for trying out the tool before connecting to ollameter.

## How It Works

1. Reads the ollameter SQLite database (`~/.ollameter/usage.db`)
2. For each model used, finds the closest cloud API equivalent
3. Calculates what that usage would have cost at current cloud pricing
4. Subtracts estimated electricity cost (based on inference duration, system wattage, $/kWh)
5. Shows the difference — your net savings

### Model Mapping

Local models are mapped to cloud equivalents by capability tier:

| Local Model | Cloud Equivalent | Quality Ratio |
|---|---|---|
| llama3.1:405b | GPT-5 | ~85% |
| llama3.1:70b, qwen2.5:72b | GPT-4.1 | ~80% |
| deepseek-r1:32b | Claude Sonnet 4.6 | ~70% |
| llama3.1:8b, mistral:7b | GPT-4.1 Mini | ~65% |
| llama3.2:3b | GPT-4.1 Nano | ~50% |
| nomic-embed-text | GPT-4.1 Nano | ~70% |

Quality ratio is a rough estimate — it means the local model delivers ~X% of the cloud model's capability. Savings are calculated at the full cloud price (you'd need the cloud model for equivalent output).

### Custom Pricing

Override or add model mappings by creating `~/.ollacost/pricing.json`:

```json
{
  "my-custom-model:latest": {
    "provider": "Custom",
    "name": "My Custom Mapping",
    "input_per_mtok": 5.00,
    "output_per_mtok": 15.00,
    "tier": "mid",
    "quality_ratio": 0.75
  }
}
```

## Configuration

| Flag | Default | Description |
|---|---|---|
| `--db` | `~/.ollameter/usage.db` | Path to ollameter database |
| `--days`, `-d` | `30` | Period in days |
| `--watts`, `-w` | `200` | System power draw during inference (watts) |
| `--kwh` | `0.12` | Electricity cost per kWh (USD) |
| `--json` | off | Output as JSON |

### Power Estimates

For accurate electricity costs, set `--watts` to match your hardware:

| Hardware | Typical Inference Draw |
|---|---|
| Mac Studio M2 Ultra | ~100W |
| Mac Mini M4 | ~30W |
| Corsair i300 (GPU inference) | ~300-350W |
| Alienware m18 + RTX 4090 | ~200-350W |

## Integration with ollameter

ollacost reads directly from the same SQLite database that ollameter writes to. No extra configuration needed — just run both tools:

```bash
# Terminal 1: start metering
ollameter serve -b http://corsair:11434 -p 11435 -n corsair

# Terminal 2: check savings anytime
ollacost report
```

Set `OLLAMETER_DB` environment variable if your database is in a non-default location.

## License

MIT

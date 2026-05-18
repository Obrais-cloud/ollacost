# ollacost

**Cost attribution for an Ollama fleet.** Reads an
[`ollachronicle`](../ollachronicle) SQLite log and a YAML pricing config
and tells you what your local inference would have cost on a hosted API
versus what it cost you in electricity — per cell, per task, per model,
per day.

It is the receipts layer of the stack:

```
agents → ollachronicle → ollarouter → ollapool → ollama nodes
              │
              └──► ollacost  (reads chronicle.db, applies pricing.yml)
```

## Why

`ollachronicle` already logs `prompt_tokens`, `completion_tokens`,
`route_cell`, `requested_model`, and `duration_ms` for every request.
Nothing was turning that into dollars. `ollacost` does:

- **`cloud_usd`** — what those tokens would have cost on Claude / GPT-4o /
  Gemini / DeepSeek, picked per-request from the originally-requested
  model and falling back to a configured default comparator.
- **`power_usd`** — `active_watts × duration ÷ 3.6M × $/kWh`, with a
  per-node wattage profile (Corsair vs Mac Studio vs Alienware draw very
  different amperage under load).
- **`savings_usd`** = `cloud_usd − power_usd`.

## Install

```bash
cd ollacost
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Quick start

```bash
# 1. Write a starter pricing config and tune it for your fleet.
ollacost init                              # writes ./pricing.yml
$EDITOR pricing.yml

# 2. Headline report against the default chronicle DB.
ollacost report

# 3. Per-cell breakdown for the last 7 days.
ollacost breakdown --by cell --since 7d

# 4. The 20 most-expensive individual requests this month.
ollacost top --since 2026-05-01 -n 20

# 5. Side-by-side comparison against several cloud APIs.
ollacost compare --since 30d
```

Default chronicle path is `~/.local/share/ollachronicle/chronicle.db`;
override with `--db`.

## Commands

| Command | Purpose |
|---|---|
| `init` | Write a starter `pricing.yml` you can edit. |
| `report` | Total cloud-equivalent vs local-power cost across a window. |
| `breakdown --by {cell,task,model,day}` | Sliced totals as a table or `--json`. |
| `top -n N` | The N most expensive individual requests (cloud-equivalent). |
| `compare --against MODEL` (repeatable) | Same window re-priced against several cloud comparators. |

All read commands accept the same filters:

- `--db PATH` — chronicle SQLite file
- `--pricing PATH` — pricing config (default `./pricing.yml`)
- `--since X --until X` — ISO datetime *or* shorthand: `7d`, `12h`, `30m`
- `--cell qwen3:8b@macstudio` — single cell
- `--task rag` — single task hint
- `--model claude-sonnet-4-6` — single requested model (pre-router)
- `--include-errors` — include failed requests (skipped by default)
- `--json` — emit structured JSON instead of a Rich table

## Pricing config

`pricing.yml` has two sections. Tune both.

```yaml
cloud:
  default: claude-sonnet-4-6
  # USD per 1 million tokens.
  models:
    claude-sonnet-4-6:   { input: 3.00,  output: 15.00 }
    claude-haiku-4-5:    { input: 1.00,  output: 5.00  }
    gpt-4o:              { input: 2.50,  output: 10.00 }
    gpt-4o-mini:         { input: 0.15,  output: 0.60  }
    gemini-2-5-pro:      { input: 1.25,  output: 10.00 }
    deepseek-chat:       { input: 0.27,  output: 1.10  }

power:
  rate_usd_per_kwh: 0.24          # your marginal electricity rate
  default: { idle_w: 50, active_w: 200 }
  nodes:                          # rhs of `model@node` in the route_cell
    corsair:   { idle_w: 80, active_w: 380 }
    macstudio: { idle_w: 40, active_w: 180 }
    alienware: { idle_w: 65, active_w: 520 }
```

Cloud comparator picking:
1. If a request's `requested_model` matches a key in `cloud.models`, use
   that — handy when you're running the same model locally that you'd
   otherwise call via API.
2. Otherwise, use `cloud.default`.
3. If neither is configured, `cloud_usd` is reported as `$0.00`.

Node power picking:
- `route_cell` is the ollarouter cell format `model@node`. The right-hand
  side is looked up in `power.nodes`. Unknown nodes use `power.default`.

## Output (table)

```
              ollacost totals  (2026-05-10 12:00 → 2026-05-12 12:00)
┏━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━┓
┃ metric                 ┃     value ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━┩
│ requests               │         5 │
│ prompt tokens          │     2,950 │
│ completion tokens      │     1,350 │
│ compute time           │     9.0 s │
│ cloud equivalent       │   $0.0290 │
│ local power cost       │   $0.0001 │
│ savings                │   $0.0289 │
│ cloud comparator       │ default claude-sonnet-4-6 │
└────────────────────────┴───────────┘
```

## Output (JSON)

Every command supports `--json` for piping into dashboards, dotfiles, or
Slackbots:

```bash
ollacost report --since 30d --json | jq '.totals.savings_usd'
ollacost breakdown --by day --since 30d --json > daily.json
```

## Examples

See `examples/pricing.yml` for a starter config and `examples/monthly-receipt.sh`
for a script that prints a markdown "receipt" you can paste into a
journal or post somewhere visible.

## Design notes

- **No runtime dep on ollachronicle.** ollacost talks to the SQLite file
  directly so this tool runs anywhere there's a chronicle DB.
- **Read-only.** Opens the DB with `mode=ro` URI flag — safe to run while
  the chronicle proxy is writing.
- **Idle wattage is not charged.** `power.idle_w` is in the config for
  completeness but the current model only attributes `active_w × duration`.
  Idle draw is a fixed overhead of having the node on; attributing it to
  individual requests is more arbitrary than useful. Future versions may
  add a per-node monthly "fleet overhead" line item.
- **No tokenizer.** ollacost uses the token counts ollachronicle already
  records (from `response_json.usage`). If those are missing, the row is
  attributed at zero tokens.
- **Errors excluded by default.** Failed upstreams ate compute (so they
  cost power) but produced no usable output. Pass `--include-errors` to
  count them anyway.

## Known limits

- No idle-power attribution (see above).
- Single SQLite file only — does not currently aggregate across multiple
  chronicle DBs. Workaround: `cat`-ing rows into a combined DB.
- Pricing snapshots are point-in-time. If a provider changed rates
  mid-window the report uses today's `pricing.yml` rates.
- Token counts assume the upstream's `usage` block was honest. Ollama
  reports usage in its OpenAI-compat responses; some custom backends may
  not.

## Stack

Python 3.10+, click, pyyaml, rich. 38 tests pass on a fixture chronicle
DB (no real chronicle install needed for CI). Same testing pattern as
ollagrade / ollacaps / ollarouter / ollapool / ollachronicle / ollatraj.

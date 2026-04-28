"""CLI for ollacost — see how much your Ollama fleet saves vs cloud APIs."""

import argparse
import json
import sys

from . import __version__


def _fmt_usd(amount: float) -> str:
    if abs(amount) >= 1000:
        return f"${amount:,.0f}"
    if abs(amount) >= 1:
        return f"${amount:.2f}"
    if abs(amount) >= 0.01:
        return f"${amount:.3f}"
    return f"${amount:.4f}"


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _bar(value: float, max_value: float, width: int = 20) -> str:
    if max_value <= 0:
        return ""
    fill = int((value / max_value) * width)
    return "█" * fill + "░" * (width - fill)


def cmd_report(args):
    """Show cost savings report."""
    from .engine import compute_savings

    try:
        s = compute_savings(
            db_path=args.db,
            days=args.days,
            watts=args.watts,
            cost_per_kwh=args.kwh,
            model_filter=args.model,
            node_filter=args.node,
        )
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        _print_json_report(s)
        return

    # Header
    print()
    print(f"  ╔══════════════════════════════════════════════════════════════╗")
    print(f"  ║  ollacost — Fleet Savings Report                           ║")
    print(f"  ╚══════════════════════════════════════════════════════════════╝")
    print()
    print(f"  Period:     Last {s.period_days} day{'s' if s.period_days != 1 else ''}  │  "
          f"Nodes: {s.nodes}  │  Models: {s.models}")
    print(f"  Requests:   {s.total_requests:,}  │  Tokens: {_fmt_tokens(s.total_tokens)}")
    print(f"  Power:      {args.watts}W @ {_fmt_usd(args.kwh)}/kWh")
    print()

    if s.total_requests == 0:
        print("  No usage data found. Run 'ollameter serve' to start tracking.")
        return

    # Summary box
    print(f"  ┌─────────────────────────────────────────┐")
    print(f"  │  Cloud API cost:    {_fmt_usd(s.total_cloud_cost):>18}   │")
    print(f"  │  Electricity cost:  {_fmt_usd(s.total_electricity_cost):>18}   │")
    print(f"  │  ─────────────────────────────────────── │")
    print(f"  │  NET SAVINGS:       {_fmt_usd(s.total_savings):>18}   │")
    print(f"  │                                         │")
    print(f"  │  Per day:    {_fmt_usd(s.savings_per_day):>10}               │")
    print(f"  │  Per month:  {_fmt_usd(s.savings_per_month):>10}               │")
    print(f"  │  Per year:   {_fmt_usd(s.savings_per_year):>10}               │")
    print(f"  └─────────────────────────────────────────┘")
    print()

    # Per-model breakdown
    if s.rows:
        max_cloud = max(r.cloud_cost for r in s.rows) if s.rows else 1

        header = (f"  {'MODEL':<28}  {'CLOUD EQUIV.':<22}  {'TOKENS':>8}  "
                  f"{'CLOUD $':>9}  {'ELEC $':>8}  {'SAVED':>9}  {'BAR':>20}")
        print(header)
        print("  " + "─" * (len(header) - 2))

        for r in s.rows:
            bar = _bar(r.cloud_cost, max_cloud, 16)
            model_name = r.model[:28] if len(r.model) <= 28 else r.model[:25] + "..."
            equiv = f"{r.cloud_equivalent}"[:22]
            print(
                f"  {model_name:<28}  {equiv:<22}  "
                f"{_fmt_tokens(r.total_tokens):>8}  "
                f"{_fmt_usd(r.cloud_cost):>9}  "
                f"{_fmt_usd(r.electricity_cost):>8}  "
                f"{_fmt_usd(r.savings):>9}  "
                f"{bar}"
            )

        print()


def cmd_savings(args):
    """Show savings timeline — daily breakdown."""
    from .engine import compute_timeline

    try:
        timeline = compute_timeline(
            db_path=args.db,
            days=args.days,
            watts=args.watts,
            cost_per_kwh=args.kwh,
        )
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(timeline, indent=2))
        return

    if not timeline:
        print("  No usage data found.")
        return

    print()
    print(f"  ═══ Daily Savings Timeline — last {args.days} days ═══")
    print()

    max_savings = max(d["savings"] for d in timeline) if timeline else 1
    cumulative = 0.0

    header = f"  {'DATE':<12}  {'REQUESTS':>8}  {'TOKENS':>8}  {'CLOUD $':>9}  {'ELEC $':>8}  {'SAVED':>9}  {'CUMUL.':>9}  {'':>20}"
    print(header)
    print("  " + "─" * (len(header) - 2))

    for day in timeline:
        cumulative += day["savings"]
        bar = _bar(day["savings"], max_savings, 16) if max_savings > 0 else ""
        print(
            f"  {day['day']:<12}  "
            f"{day['requests']:>8,}  "
            f"{_fmt_tokens(day['tokens']):>8}  "
            f"{_fmt_usd(day['cloud_cost']):>9}  "
            f"{_fmt_usd(day['elec_cost']):>8}  "
            f"{_fmt_usd(day['savings']):>9}  "
            f"{_fmt_usd(cumulative):>9}  "
            f"{bar}"
        )

    print()
    print(f"  Total saved: {_fmt_usd(cumulative)}")
    print()


def cmd_models(args):
    """Show model mappings and cloud pricing."""
    from .pricing import list_cloud_models, list_mappings

    if args.json:
        data = {
            "cloud_models": list_cloud_models(),
            "mappings": list_mappings(),
        }
        print(json.dumps(data, indent=2))
        return

    print()
    print("  ═══ Cloud API Pricing (per 1M tokens) ═══")
    print()
    print(f"  {'PROVIDER':<12}  {'MODEL':<24}  {'INPUT':>8}  {'OUTPUT':>8}  {'TIER':<10}")
    print("  " + "─" * 70)

    for m in list_cloud_models():
        print(
            f"  {m['provider']:<12}  {m['name']:<24}  "
            f"{_fmt_usd(m['input_per_mtok']):>8}  "
            f"{_fmt_usd(m['output_per_mtok']):>8}  "
            f"{m['tier']:<10}"
        )

    print()
    print("  ═══ Local → Cloud Mappings ═══")
    print()
    print(f"  {'LOCAL PATTERN':<30}  {'CLOUD EQUIVALENT':<24}  {'QUALITY':>7}  {'NOTES':<30}")
    print("  " + "─" * 95)

    for m in list_mappings():
        if m["notes"]:
            notes = m["notes"][:30]
        else:
            notes = ""
        print(
            f"  {m['pattern']:<30}  {m['cloud_equivalent']:<24}  "
            f"{m['quality_ratio']:>5.0%}  {notes:<30}"
        )
    print()


def cmd_simulate(args):
    """Simulate costs for a given token count."""
    from .pricing import find_cloud_equivalent, calculate_cloud_cost, calculate_electricity_cost

    model = args.model or "llama3.1:8b"
    prompt_tok = args.prompt_tokens
    completion_tok = args.completion_tokens

    cloud_model, quality = find_cloud_equivalent(model)
    cloud = calculate_cloud_cost(prompt_tok, completion_tok, cloud_model)

    # Estimate duration: rough ~30 tok/s for output
    est_duration_ms = int((completion_tok / 30) * 1000)
    elec = calculate_electricity_cost(est_duration_ms, watts=args.watts, cost_per_kwh=args.kwh)

    print()
    print(f"  ═══ Cost Simulation ═══")
    print()
    print(f"  Local model:       {model}")
    print(f"  Cloud equivalent:  {cloud_model.name} ({cloud_model.provider})")
    print(f"  Quality ratio:     {quality:.0%}")
    print()
    print(f"  Prompt tokens:     {prompt_tok:,}")
    print(f"  Completion tokens: {completion_tok:,}")
    print()
    print(f"  Cloud API cost:    {_fmt_usd(cloud)}")
    print(f"  Electricity cost:  {_fmt_usd(elec)}")
    print(f"  You save:          {_fmt_usd(cloud - elec)}")
    print()

    # Scale up
    print(f"  At this rate, 1,000 similar requests would save: {_fmt_usd((cloud - elec) * 1000)}")
    print()


def cmd_demo(args):
    """Generate demo data and show a report."""
    from .demo import generate_demo_db

    print("  Generating demo data (30 days, 3 nodes, 11 models)...")
    db_path = generate_demo_db(days=args.days)
    print(f"  Demo database: {db_path}")
    print()

    args.db = db_path
    args.model = None
    args.node = None
    cmd_report(args)

    print("  ─── Daily Timeline ───")
    cmd_savings(args)


def _print_json_report(s):
    from dataclasses import asdict
    data = {
        "period_days": s.period_days,
        "total_requests": s.total_requests,
        "total_tokens": s.total_tokens,
        "total_cloud_cost": round(s.total_cloud_cost, 4),
        "total_electricity_cost": round(s.total_electricity_cost, 4),
        "total_savings": round(s.total_savings, 4),
        "savings_per_day": round(s.savings_per_day, 4),
        "savings_per_month": round(s.savings_per_month, 4),
        "savings_per_year": round(s.savings_per_year, 4),
        "models": [
            {
                "model": r.model,
                "cloud_equivalent": r.cloud_equivalent,
                "provider": r.provider,
                "quality_ratio": r.quality_ratio,
                "requests": r.requests,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "total_tokens": r.total_tokens,
                "cloud_cost": round(r.cloud_cost, 4),
                "electricity_cost": round(r.electricity_cost, 4),
                "savings": round(r.savings, 4),
            }
            for r in s.rows
        ],
    }
    print(json.dumps(data, indent=2))


def main():
    parser = argparse.ArgumentParser(
        prog="ollacost",
        description="Cloud API cost savings calculator for your Ollama fleet",
    )
    parser.add_argument("-V", "--version", action="version", version=f"ollacost {__version__}")

    # Common args
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=None, help="Path to ollameter database (default: ~/.ollameter/usage.db)")
    common.add_argument("--days", "-d", type=int, default=30, help="Period in days (default: 30)")
    common.add_argument("--watts", "-w", type=float, default=200.0, help="System power draw during inference in watts (default: 200)")
    common.add_argument("--kwh", type=float, default=0.12, help="Electricity cost per kWh (default: 0.12)")
    common.add_argument("--json", action="store_true", help="Output as JSON")

    subs = parser.add_subparsers(dest="command")

    # report
    p_report = subs.add_parser("report", parents=[common], help="Show cost savings report")
    p_report.add_argument("--model", "-m", help="Filter by model name")
    p_report.add_argument("--node", "-n", help="Filter by node")
    p_report.set_defaults(func=cmd_report)

    # savings
    p_savings = subs.add_parser("savings", parents=[common], help="Show daily savings timeline")
    p_savings.set_defaults(func=cmd_savings)

    # models
    p_models = subs.add_parser("models", parents=[common], help="Show model mappings and cloud pricing")
    p_models.set_defaults(func=cmd_models)

    # simulate
    p_sim = subs.add_parser("simulate", parents=[common], help="Simulate costs for a given workload")
    p_sim.add_argument("--model", "-m", default="llama3.1:8b", help="Local model name")
    p_sim.add_argument("--prompt-tokens", "-p", type=int, default=1000, help="Number of prompt tokens")
    p_sim.add_argument("--completion-tokens", "-c", type=int, default=500, help="Number of completion tokens")
    p_sim.set_defaults(func=cmd_simulate)

    # demo
    p_demo = subs.add_parser("demo", parents=[common], help="Generate demo data and show report")
    p_demo.set_defaults(func=cmd_demo)

    args = parser.parse_args()

    if not args.command:
        # Default to report
        args.command = "report"
        args.db = None
        args.days = 30
        args.watts = 200.0
        args.kwh = 0.12
        args.json = False
        args.model = None
        args.node = None
        cmd_report(args)
        return

    args.func(args)

#!/usr/bin/env bash
# Print a markdown "receipt" for this calendar month and append it to a journal.
#
# Usage: monthly-receipt.sh [PRICING_YML] [JOURNAL_MD]
#
# Defaults:
#   PRICING_YML = ./pricing.yml
#   JOURNAL_MD  = $HOME/Desktop/CLAUDE/Notes/ollacost-receipts.md

set -euo pipefail

PRICING="${1:-./pricing.yml}"
JOURNAL="${2:-$HOME/Desktop/CLAUDE/Notes/ollacost-receipts.md}"

month_start=$(date +"%Y-%m-01")
today=$(date +"%Y-%m-%d")

data=$(ollacost report --pricing "$PRICING" --since "$month_start" --json)

requests=$(echo "$data" | jq '.totals.requests')
cloud=$(echo "$data"    | jq '.totals.cloud_usd')
power=$(echo "$data"    | jq '.totals.power_usd')
savings=$(echo "$data"  | jq '.totals.savings_usd')
in_tok=$(echo "$data"   | jq '.totals.prompt_tokens')
out_tok=$(echo "$data"  | jq '.totals.completion_tokens')

mkdir -p "$(dirname "$JOURNAL")"

{
  echo ""
  echo "## ${month_start} → ${today}"
  echo ""
  echo "- Requests: ${requests}"
  echo "- Tokens in/out: ${in_tok} / ${out_tok}"
  echo "- Cloud equivalent: \$${cloud}"
  echo "- Local power cost: \$${power}"
  echo "- **Net savings: \$${savings}**"
  echo ""
} >> "$JOURNAL"

echo "appended receipt to $JOURNAL"

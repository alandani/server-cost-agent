#!/usr/bin/env bash
# Registers (or re-registers) this project's two OpenClaw cron jobs under the
# dedicated "server-monitor-alert" agent:
#   vultr-check  — every 12h, alerts only on threshold breach
#   vultr-digest — daily 08:00 WIB, always sends
set -euo pipefail

AGENT_ID="server-monitor-alert"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

TARGET="$(openclaw directory self --channel whatsapp \
  | grep -Eo '\+[0-9]+' | head -n1)"

if [[ -z "$TARGET" ]]; then
  echo "Could not resolve your WhatsApp self-number via 'openclaw directory self --channel whatsapp'." >&2
  echo "Make sure the WhatsApp channel is linked, then re-run this script." >&2
  exit 1
fi

echo "Delivery target: $TARGET"
echo "Repo dir:         $REPO_DIR"

# Remove any existing jobs with the same names so this script is safe to re-run.
openclaw cron rm vultr-check  >/dev/null 2>&1 || true
openclaw cron rm vultr-digest >/dev/null 2>&1 || true

openclaw cron add \
  --name vultr-check \
  --agent "$AGENT_ID" \
  --cron "0 */12 * * *" \
  --command-cwd "$REPO_DIR" \
  --command "mkdir -p logs && source .venv/bin/activate && set -a && source config/.env && set +a && python scripts/vultr_poller.py check 2>>logs/poller.log" \
  --channel whatsapp --to "$TARGET" --announce \
  --timeout-seconds 120

openclaw cron add \
  --name vultr-digest \
  --agent "$AGENT_ID" \
  --cron "0 8 * * *" --tz Asia/Jakarta \
  --command-cwd "$REPO_DIR" \
  --command "mkdir -p logs && source .venv/bin/activate && set -a && source config/.env && set +a && python scripts/vultr_poller.py digest 2>>logs/poller.log" \
  --channel whatsapp --to "$TARGET" --announce \
  --timeout-seconds 120

echo
echo "Registered. Verify with: openclaw cron list"
echo "Test immediately with:   openclaw cron run vultr-check   (or vultr-digest)"

# Server Cost Alert Agent
**GDI Portfolio Project** — Autonomous Vultr cost monitor powered by OpenClaw + LM Studio (google/gemma-4-e4b, local)

---

## What it does
- Polls Vultr API every 12 hours for billing + instance status
- Sends raw data to google/gemma-4-e4b running locally in LM Studio
- LLM writes a natural-language WhatsApp alert in English
- Fires only when thresholds are breached (billing spike >20% or unhealthy instance)
- Sends a daily digest at 08:00 WIB if no alert has already gone out that day
- Capped at one WhatsApp message per day, no matter how many checks or breaches happen

---

## Stack
| Component | Tool |
|---|---|
| Agent runtime | OpenClaw (self-hosted), dedicated `server-monitor-alert` agent |
| Local LLM | LM Studio — google/gemma-4-e4b |
| Data source | Vultr REST API |
| Notification | OpenClaw built-in WhatsApp channel |
| Language | Python 3.11+ |
| Host | M4 Mac mini (24GB) |

---

## Setup

### 1. Install dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment
```bash
cp config/.env.example config/.env
# Edit config/.env with your keys
set -a && source config/.env && set +a
```
Do this (with `.venv` activated) in every new shell before running the poller — it reads `VULTR_API_KEY` etc. directly from the environment and will raise `KeyError` if they aren't set.

### 3. Start LM Studio
- Open LM Studio → Load `google/gemma-4-e4b` model
- Go to Local Server tab → Start server (default port 1234)
- Confirm: `curl http://localhost:1234/v1/models`

### 4. Test the poller manually
```bash
# Test threshold check (only alerts if conditions met)
python scripts/vultr_poller.py check

# Test daily digest (always sends)
python scripts/vultr_poller.py digest
```

### 5. Register with OpenClaw
This project's OpenClaw install schedules background jobs via `openclaw cron add` (Gateway cron) — there is no YAML/config file to drop into an `agents/` directory; the CLI is the source of truth.

**Your code stays where it is.** `--command-cwd` accepts any absolute path on disk, so this repo does not need to be moved, copied, or symlinked into `~/.openclaw/` at all.

This project runs under its own dedicated isolated agent, `server-monitor-alert`, rather than the default `main` agent — kept separate on purpose (own workspace/memory, no chat routing, cron-only). Create it once:

```bash
openclaw agents add server-monitor-alert \
  --workspace ~/.openclaw/agents/server-monitor-alert/workspace \
  --model lmstudio/google/gemma-4-e4b \
  --non-interactive
```

Then run the registration script — it resolves your WhatsApp self-number automatically and registers both cron jobs under that agent (safe to re-run; it replaces any existing `vultr-check`/`vultr-digest` jobs rather than duplicating them):

```bash
./scripts/register_cron.sh
```

Under the hood this runs two `openclaw cron add` calls: one for the threshold check (`--cron "0 */12 * * *"`) and one for the daily digest (`--cron "0 8 * * *" --tz Asia/Jakarta`), each tagged `--agent server-monitor-alert`, with `--command-cwd` pointed at this repo and `--channel whatsapp --announce` for delivery. Read [scripts/register_cron.sh](scripts/register_cron.sh) if you want to see or tweak the exact commands.

Two delivery details worth knowing:
- `--announce` sends the job's **entire captured output**, so the poller's log lines are redirected to `logs/poller.log` (via `2>>` in the cron command) and only the alert text on stdout reaches WhatsApp.
- When stdout is empty (no thresholds breached, or the daily send cap already hit), nothing is delivered at all — verified `deliveryStatus: not-delivered`.

Useful commands afterward:
```bash
openclaw cron list --agent server-monitor-alert   # see this project's registered jobs
openclaw cron run vultr-check    # trigger a job immediately, for testing
openclaw cron rm vultr-check     # remove a job
```

---

## Alert types

| Type | Trigger | Example message |
|---|---|---|
| Billing spike | MTD cost up >20% vs last check | ⚠️ Vultr cost up 34% this week — projected Rp 420k/month |
| Unhealthy instance | Any instance not in `active`/`running` | 🔴 Instance vps-prod status `stopped` — check now! |
| Daily digest | Every day 08:00 WIB (skipped if an alert already fired that day) | 📊 Vultr today: Rp 38k spent, 3 instances active |
| Agent error | Script crash | ❌ Server Cost Agent error: connection timeout |

Only one of the above is actually sent via WhatsApp per WIB calendar day — the first trigger to fire "wins" the day, tracked in `config/last_alert.json`.

---

## Portfolio talking points
- **Fully local AI** — no OpenAI API costs, no data leaves your machine
- **Real business value** — prevents surprise Vultr bills for GDI clients
- **Agentic scheduling** — autonomous heartbeat, not just a cron script
- **Local LLM alerting** — natural-language WhatsApp alerts written by a locally hosted model
- **Extensible** — swap Vultr for any cloud provider by changing the poller


## TODO
- Reminder hosting and domain expiration
- Generate email reminder sent to client
- Generate invoice automatically

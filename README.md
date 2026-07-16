# Server Cost Alert Agent
**GDI Portfolio Project** — Autonomous Vultr cost monitor powered by OpenClaw + LM Studio (Qwen2.5 14B local)

---

## What it does
- Polls Vultr API every 12 hours for billing + instance status
- Sends raw data to Qwen2.5 14B running locally in LM Studio
- LLM writes a natural-language WhatsApp alert in English
- Fires only when thresholds are breached (billing spike >20% or unhealthy instance)
- Sends a daily digest at 08:00 WIB if no alert has already gone out that day
- Capped at one WhatsApp message per day, no matter how many checks or breaches happen

---

## Stack
| Component | Tool |
|---|---|
| Agent runtime | OpenClaw (self-hosted) |
| Local LLM | LM Studio — Qwen2.5 14B |
| Data source | Vultr REST API |
| Notification | OpenClaw built-in WhatsApp channel |
| Language | Python 3.11+ |
| Host | M4 Mac mini (24GB) |

---

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment
```bash
cp config/.env.example config/.env
# Edit config/.env with your keys
export $(cat config/.env | xargs)
```

### 3. Start LM Studio
- Open LM Studio → Load `Qwen2.5 14B Instruct` model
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
```bash
# Copy agent config to your OpenClaw agents directory
cp openclaw/agent.yaml ~/.openclaw/agents/server-cost-alert.yaml

# Restart OpenClaw to pick up the new agent
openclaw restart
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

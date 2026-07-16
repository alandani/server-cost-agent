# Server Cost Alert Agent
**GDI Portfolio Project** — Autonomous Vultr cost monitor powered by OpenClaw + LM Studio (Qwen2.5 14B local)

---

## What it does
- Polls Vultr API every 30 minutes for billing + instance status
- Sends raw data to Qwen2.5 14B running locally in LM Studio
- LLM writes a natural-language WhatsApp alert in Bahasa Indonesia
- Fires only when thresholds are breached (billing spike >20% or unhealthy instance)
- Sends a daily digest at 08:00 WIB regardless

---

## Stack
| Component | Tool |
|---|---|
| Agent runtime | OpenClaw (self-hosted) |
| Local LLM | LM Studio — Qwen2.5 14B |
| Data source | Vultr REST API |
| Notification | Fonnte WhatsApp gateway |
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
| Billing spike | MTD cost up >20% vs last check | ⚠️ Biaya Vultr naik 34% minggu ini — proyeksi Rp 420rb/bulan |
| Unhealthy instance | Any instance not in `active`/`running` | 🔴 Instance vps-prod status `stopped` — segera cek! |
| Daily digest | Every day 08:00 WIB | 📊 Vultr hari ini: Rp 38rb dipakai, 3 instance aktif |
| Agent error | Script crash | ❌ Server Cost Agent error: connection timeout |

---

## Fonnte setup
1. Register at [fonnte.com](https://fonnte.com) — cheapest Indonesian WhatsApp gateway
2. Connect your WhatsApp number via QR scan
3. Copy your device token → set as `FONNTE_TOKEN`
4. Set `WHATSAPP_TARGET` to your number with country code (e.g. `628123456789`)

---

## Portfolio talking points
- **Fully local AI** — no OpenAI API costs, no data leaves your machine
- **Real business value** — prevents surprise Vultr bills for GDI clients
- **Agentic scheduling** — autonomous heartbeat, not just a cron script
- **Bahasa Indonesia output** — LLM localisation for Indonesian business context
- **Extensible** — swap Vultr for any cloud provider by changing the poller

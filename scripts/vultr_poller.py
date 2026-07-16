"""
vultr_poller.py
Polls Vultr API for billing + resource data, sends to LM Studio for analysis,
then fires a WhatsApp alert via Fonnte if thresholds are crossed.
"""

import os
import json
import requests
from datetime import datetime, timezone
import zoneinfo

# ── Config ────────────────────────────────────────────────────────────────────
VULTR_API_KEY      = os.environ["VULTR_API_KEY"]
FONNTE_TOKEN       = os.environ["FONNTE_TOKEN"]       # from fonnte.com
WHATSAPP_TARGET    = os.environ["WHATSAPP_TARGET"]    # e.g. "628123456789"
LM_STUDIO_URL      = os.getenv("LM_STUDIO_URL", "http://localhost:1234/v1")
LM_MODEL           = os.getenv("LM_MODEL", "google/gemma-4-e4b")
USD_TO_IDR         = float(os.getenv("USD_TO_IDR", "16200"))  # update daily or pull live
BILLING_SPIKE_PCT  = float(os.getenv("BILLING_SPIKE_PCT", "20"))  # % week-over-week
CPU_ALERT_PCT      = float(os.getenv("CPU_ALERT_PCT", "85"))
WIB                = zoneinfo.ZoneInfo("Asia/Jakarta")

VULTR_HEADERS = {
    "Authorization": f"Bearer {VULTR_API_KEY}",
    "Content-Type": "application/json",
}

# ── Vultr API helpers ─────────────────────────────────────────────────────────

def get_billing():
    """Returns current month billing summary from Vultr."""
    r = requests.get("https://api.vultr.com/v2/billing/history", headers=VULTR_HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json()
    # Sum charges for current month
    now = datetime.now(timezone.utc)
    total_usd = sum(
        float(item.get("amount", 0))
        for item in data.get("billing_history", [])
        if item.get("type") == "charge"
        and item.get("date", "")[:7] == now.strftime("%Y-%m")
    )
    return round(total_usd, 4)


def get_instances():
    """Returns list of instances with their current resource status."""
    r = requests.get("https://api.vultr.com/v2/instances", headers=VULTR_HEADERS, timeout=10)
    r.raise_for_status()
    instances = r.json().get("instances", [])
    return [
        {
            "id":     inst["id"],
            "label":  inst.get("label", inst["id"][:8]),
            "plan":   inst.get("plan", ""),
            "status": inst.get("status", "unknown"),
            "region": inst.get("region", ""),
            "ram_mb": inst.get("ram", 0),
            "vcpu":   inst.get("vcpu_count", 0),
            "disk_gb":inst.get("disk", 0),
        }
        for inst in instances
    ]


def load_previous_billing(path="config/last_billing.json"):
    """Load last known weekly billing snapshot for spike detection."""
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_billing_snapshot(data, path="config/last_billing.json"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# ── LM Studio analysis ────────────────────────────────────────────────────────

def ask_llm(prompt: str) -> str:
    """Send prompt to LM Studio local OpenAI-compatible endpoint."""
    payload = {
        "model": LM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 1500,
        "temperature": 0.3,
        "enable_thinking": False,
    }
    r = requests.post(f"{LM_STUDIO_URL}/chat/completions", json=payload, timeout=60)
    r.raise_for_status()
    msg = r.json()["choices"][0]["message"]
    return (msg.get("content") or msg.get("reasoning_content", "")).strip()


def build_analysis_prompt(billing_usd: float, instances: list, spike_pct: float | None) -> str:
    idr = round(billing_usd * USD_TO_IDR)
    instance_summary = "\n".join(
        f"  - {i['label']} ({i['plan']}, {i['region']}): status={i['status']}, {i['vcpu']} vCPU, {i['ram_mb']}MB RAM"
        for i in instances
    )
    spike_info = f"Cost increase this week: {spike_pct:.1f}% compared to last week." if spike_pct else "No significant cost increase."

    return f"""You are a server monitoring agent for GDI (Gradien Digital Indonesia).
Write a short WhatsApp message (max 5 lines) in English about the Vultr server status.
Use relevant emojis. Be concise.

DATA:
- Cost this month: ${billing_usd:.4f} USD ≈ IDR {idr:,}
- {spike_info}
- Number of instances: {len(instances)}
- Instance details:
{instance_summary}

Write only the WhatsApp message itself, no extra explanation."""


# ── Alert rules ───────────────────────────────────────────────────────────────

def check_billing_spike(current_usd: float, prev: dict) -> float | None:
    """Returns spike % if current week MTD is significantly higher than last week MTD."""
    prev_usd = prev.get("billing_usd", current_usd)
    if prev_usd == 0:
        return None
    pct = ((current_usd - prev_usd) / prev_usd) * 100
    return round(pct, 1) if pct >= BILLING_SPIKE_PCT else None


def has_unhealthy_instance(instances: list) -> bool:
    return any(i["status"] not in ("active", "running") for i in instances)


# ── WhatsApp sender ───────────────────────────────────────────────────────────

def send_whatsapp(message: str):
    """Send message via Fonnte WhatsApp gateway."""
    r = requests.post(
        "https://api.fonnte.com/send",
        headers={"Authorization": FONNTE_TOKEN},
        data={
            "target": WHATSAPP_TARGET,
            "message": message,
            "countryCode": "62",
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


# ── Main ──────────────────────────────────────────────────────────────────────

def run(mode: str = "check"):
    """
    mode='check'  → only alert if thresholds breached
    mode='digest' → always send daily summary
    """
    print(f"[{datetime.now(WIB).strftime('%Y-%m-%d %H:%M WIB')}] Running poller (mode={mode})")

    billing_usd = get_billing()
    instances   = get_instances()
    prev        = load_previous_billing()
    spike_pct   = check_billing_spike(billing_usd, prev)
    unhealthy   = has_unhealthy_instance(instances)

    should_alert = mode == "digest" or spike_pct is not None or unhealthy

    if should_alert:
        prompt  = build_analysis_prompt(billing_usd, instances, spike_pct)
        message = ask_llm(prompt)
        print(f"LLM message:\n{message}\n")
        result  = send_whatsapp(message)
        print(f"WhatsApp result: {result}")
    else:
        print("No thresholds breached. No alert sent.")

    # Save snapshot for next spike check
    save_billing_snapshot({
        "billing_usd": billing_usd,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    })


if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    run(mode)

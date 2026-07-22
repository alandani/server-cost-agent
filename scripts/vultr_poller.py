"""
vultr_poller.py
Polls Vultr API for billing + resource data, sends to LM Studio for analysis,
then fires a WhatsApp alert via OpenClaw's built-in WhatsApp channel if
thresholds are crossed.
"""

import os
import sys
import json
import requests
from datetime import datetime, timezone
import zoneinfo

# ── Config ────────────────────────────────────────────────────────────────────
VULTR_API_KEY      = os.environ["VULTR_API_KEY"]
LM_STUDIO_URL      = os.getenv("LM_STUDIO_URL", "http://localhost:1234/v1")
LM_MODEL           = os.getenv("LM_MODEL", "google/gemma-4-e4b")
USD_TO_IDR         = float(os.getenv("USD_TO_IDR", "18100"))  # fallback only; live rate is auto-fetched in get_usd_to_idr()
BILLING_SPIKE_PCT  = float(os.getenv("BILLING_SPIKE_PCT", "20"))  # % week-over-week
CPU_ALERT_PCT      = float(os.getenv("CPU_ALERT_PCT", "85"))
WIB                = zoneinfo.ZoneInfo("Asia/Jakarta")

VULTR_HEADERS = {
    "Authorization": f"Bearer {VULTR_API_KEY}",
    "Content-Type": "application/json",
}

# ── Vultr API helpers ─────────────────────────────────────────────────────────

def get_billing():
    """Returns current pending charges from Vultr account."""
    r = requests.get("https://api.vultr.com/v2/account", headers=VULTR_HEADERS, timeout=10)
    r.raise_for_status()
    return float(r.json()["account"]["pending_charges"])


def get_usd_to_idr() -> float:
    """Fetch live USD→IDR rate from Frankfurter (no API key needed)."""
    try:
        r = requests.get(
            "https://api.frankfurter.app/latest?from=USD&to=IDR",
            timeout=10
        )
        r.raise_for_status()
        return float(r.json()["rates"]["IDR"])
    except Exception as e:
        print(f"[WARN] Could not fetch live rate, using fallback: {e}", file=sys.stderr)
        return float(os.getenv("USD_TO_IDR", "18100"))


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


def load_last_alert_date(path="config/last_alert.json") -> str | None:
    """Returns the WIB calendar date (YYYY-MM-DD) an alert was last sent, if any."""
    try:
        with open(path) as f:
            return json.load(f).get("date")
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_last_alert_date(date_str: str, path="config/last_alert.json"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"date": date_str}, f, indent=2)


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


# ── Main ──────────────────────────────────────────────────────────────────────

def run(mode: str = "check"):
    """
    mode='check'  → only alert if thresholds breached
    mode='digest' → always send daily summary

    Regardless of mode, at most one WhatsApp message is actually sent per
    WIB calendar day — whichever task (check or digest) triggers first
    "wins" the day.
    """
    print(f"[{datetime.now(WIB).strftime('%Y-%m-%d %H:%M WIB')}] Running poller (mode={mode})", file=sys.stderr)

    global USD_TO_IDR
    USD_TO_IDR  = get_usd_to_idr()
    print(f"Live rate: 1 USD = IDR {USD_TO_IDR:,.0f}", file=sys.stderr)

    billing_usd = get_billing()
    instances   = get_instances()
    prev        = load_previous_billing()
    spike_pct   = check_billing_spike(billing_usd, prev)
    unhealthy   = has_unhealthy_instance(instances)

    should_alert  = mode == "digest" or spike_pct is not None or unhealthy
    today_wib     = datetime.now(WIB).strftime("%Y-%m-%d")
    already_today = load_last_alert_date() == today_wib

    if should_alert and already_today:
        print(f"Thresholds breached but a WhatsApp message was already sent today ({today_wib}). Skipping.", file=sys.stderr)
    elif should_alert:
        prompt  = build_analysis_prompt(billing_usd, instances, spike_pct)
        message = ask_llm(prompt)
        # This is the ONLY line that writes to stdout: OpenClaw's task
        # runner captures stdout and routes it through the agent's
        # configured WhatsApp channel, so nothing else may print here.
        print(message)
        save_last_alert_date(today_wib)
    else:
        print("No thresholds breached. No alert sent.", file=sys.stderr)

    # Save snapshot for next spike check
    save_billing_snapshot({
        "billing_usd": billing_usd,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    })


if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    run(mode)

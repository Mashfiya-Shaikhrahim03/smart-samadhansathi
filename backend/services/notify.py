"""Send complaint, cluster, SLA, escalation, and reminder alerts via Telegram (with optional Twilio backup)."""
import json

import requests
import streamlit as st

from backend.services.memory import hide_contact

SANDBOX_NUMBER = "whatsapp:+14155238886"
URGENT_LEVELS = ("HIGH", "CRITICAL")


def message_for(number: int, draft: dict) -> str:
    """Alert 1: one complaint. Redacts personal contact details; hides details for protected cases."""
    urgent = draft["urgency"] in URGENT_LEVELS
    protected = bool(draft.get("sensitive") or draft.get("identity_hiding"))
    lines = [
        (f"🚨 URGENT ({draft['urgency']}) complaint" if urgent else "New complaint") + f" - GRV-{number:06d}",
        f"Problem: {draft.get('category')}",
        f"Area: {draft.get('locality')}, {draft.get('district') or ''}",
        f"Priority: {draft.get('urgency')}",
        f"Department: {draft.get('department')}",
    ]
    if protected:
        lines.append("Protected case. Open the officer dashboard for details.")
    else:
        lines.append(f"Details: {hide_contact(draft.get('description'))}")
    return "\n".join(lines)


def cluster_message(incident: dict, problem: str, department: str) -> str:
    """Alert 2: many citizens, same problem. Names, contacts and complaint text are never included."""
    shown = incident["ids"][:10]
    more = len(incident["ids"]) - len(shown)
    ids = ", ".join(f"GRV-{n:06d}" for n in shown) + (f" and {more} more" if more > 0 else "")
    return "\n".join([
        f"🚨 CLUSTER ALERT: {incident['people']} different citizens are facing the same issue",
        f"Problem: {problem}",
        f"Area: {incident['locality']}, {incident.get('district') or ''}",
        f"Department: {department}",
        f"Complaints: {ids}",
        "Each complaint keeps its own priority. Please review them together on the officer dashboard.",
    ])


def e164(number) -> str:
    """Twilio needs +<country code><number>. Accepts 8767674485, 918767674485, +91 87676 74485 and so on."""
    digits = "".join(c for c in str(number) if c.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return "+" + digits


def _flat(text: str) -> str:
    return " | ".join(line.strip() for line in text.splitlines() if line.strip())


def _safe_json(res):
    try:
        return res.json()
    except Exception:
        return {"description": f"HTTP {res.status_code}"}


def _mask_token(message: str, token: str) -> str:
    if token:
        return message.replace(token, "***")
    return message


def target_chats(department: str | None = None) -> list[str]:
    """Combine department-specific [telegram_routes] chat IDs with catch-all TELEGRAM_CHAT_IDS."""
    chats: list[str] = []
    try:
        raw_catchall = str(st.secrets.get("TELEGRAM_CHAT_IDS", ""))
        chats.extend(c.strip() for c in raw_catchall.split(",") if c.strip())
        routes = st.secrets.get("telegram_routes") or {}
        if department and isinstance(routes, dict):
            routed = str(routes.get(department, ""))
            chats.extend(c.strip() for c in routed.split(",") if c.strip())
    except Exception:
        pass
    return list(dict.fromkeys(chats))


def send_whatsapp(text: str, sender: str | None = None):
    """Return (accepted, information). Never raises, so a complaint is never lost."""
    try:
        sid = st.secrets["TWILIO_ACCOUNT_SID"]
        sender = sender or st.secrets.get("TWILIO_WHATSAPP_FROM", SANDBOX_NUMBER[len("whatsapp:"):])
        data = {"From": f"whatsapp:{sender}", "To": f"whatsapp:{e164(st.secrets['MENTOR_PHONE'])}"}
        template = st.secrets.get("TWILIO_CONTENT_SID", "")
        if template:
            first, _, rest = text.partition("\n")
            data["ContentSid"] = template
            data["ContentVariables"] = json.dumps({"1": _flat(first), "2": _flat(rest) or "-"})
        else:
            data["Body"] = text
        res = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, st.secrets["TWILIO_AUTH_TOKEN"]),
            data=data,
            timeout=10,
        )
        body = _safe_json(res)
        if res.ok:
            return True, body.get("sid")
        return False, f"{body.get('message', 'Twilio error')} (HTTP {res.status_code}, code {body.get('code')})"
    except Exception as e:
        return False, str(e)


def send_telegram(text: str, department: str | None = None):
    """Send alert to routed department chat IDs + catch-all TELEGRAM_CHAT_IDS.
    Returns (all_succeeded, info). Never raises."""
    token = ""
    try:
        token = str(st.secrets.get("TELEGRAM_BOT_TOKEN", ""))
        if not token:
            return False, "TELEGRAM_BOT_TOKEN is empty"
        chats = target_chats(department)
        if not chats:
            return False, "TELEGRAM_CHAT_IDS is empty"
        failed = []
        sent_count = 0
        for chat in chats:
            try:
                res = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data={"chat_id": chat, "text": text},
                    timeout=10,
                )
                if res.ok:
                    sent_count += 1
                else:
                    body = _safe_json(res)
                    failed.append(f"{chat}: {body.get('description', res.status_code)}")
            except Exception as inner:
                failed.append(f"{chat}: {_mask_token(str(inner), token)}")
        if failed:
            return False, f"sent {sent_count}/{len(chats)}; failed: " + "; ".join(failed)
        return True, f"sent to {sent_count} chat(s)"
    except Exception as e:
        return False, _mask_token(str(e), token)


def send_alert(text: str, department: str | None = None):
    """Send via Telegram (routed by department + catch-all), falling back to Twilio WhatsApp if configured."""
    try:
        telegram = bool(st.secrets.get("TELEGRAM_BOT_TOKEN")) and bool(target_chats(department))
        whatsapp = "TWILIO_ACCOUNT_SID" in st.secrets
    except Exception:
        telegram = whatsapp = False
    if telegram:
        sent, info = send_telegram(text, department=department)
        if sent or not whatsapp:
            return sent, info
    if whatsapp:
        return send_whatsapp(text)
    return False, "No alert channel configured"

"""Send complaint and cluster alerts to the mentor (demo officer) on WhatsApp, using the Twilio Sandbox."""
import json

import requests
import streamlit as st

SANDBOX_NUMBER = "whatsapp:+14155238886"


URGENT_LEVELS = ("HIGH", "CRITICAL")


def message_for(number: int, draft: dict) -> str:
    """Alert 1: one complaint. HIGH or CRITICAL is sent as urgent at once, on its own."""
    urgent = draft["urgency"] in URGENT_LEVELS
    lines = [
        (f"🚨 URGENT ({draft['urgency']}) complaint" if urgent else "New complaint") + f" - GRV-{number:06d}",
        f"Problem: {draft['category']}",
        f"Area: {draft['locality']}, {draft.get('district') or ''}",
        f"Priority: {draft['urgency']}",
        f"Department: {draft['department']}",
    ]
    # Sensitive details stay inside the officer dashboard
    lines.append("Sensitive case. Open the officer dashboard for details."
                 if draft["sensitive"] else f"Details: {draft['description']}")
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
    if len(digits) == 10:  # no country code: assume India
        digits = "91" + digits
    return "+" + digits


def _flat(text: str) -> str:
    """WhatsApp templates do not allow new lines inside a variable."""
    return " | ".join(line.strip() for line in text.splitlines() if line.strip())


def send_whatsapp(text: str, sender: str | None = None):
    """Return (accepted, information). Never raises, so a complaint is never lost.
    Normal mode sends plain text. If TWILIO_CONTENT_SID is set in secrets, it sends that Twilio template instead
    (for accounts where the sandbox only accepts templates). The template needs two variables {{1}} and {{2}}:
    {{1}} gets the first line of the alert and {{2}} the rest."""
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
            timeout=15,
        )
        body = res.json()
        if res.ok:
            return True, body.get("sid")
        return False, f"{body.get('message', 'Twilio error')} (HTTP {res.status_code}, code {body.get('code')}, {body.get('more_info')})"
    except Exception as e:
        return False, str(e)


def _telegram_targets(department: str | None = None) -> list[str]:
    """Return deduplicated Telegram chat IDs: department's own route (if configured) + catch-all."""
    chats: list[str] = []
    if department:
        try:
            routes = st.secrets.get("telegram_routes") or {}
            dept_val = routes.get(department)
            if dept_val:
                chats.extend(c.strip() for c in str(dept_val).split(",") if c.strip())
        except Exception:
            pass
    catch_all = [c.strip() for c in str(st.secrets.get("TELEGRAM_CHAT_IDS", "")).split(",") if c.strip()]
    chats.extend(catch_all)
    # Deduplicate while preserving order
    return list(dict.fromkeys(chats))


def send_telegram(text: str, department: str | None = None):
    """Send the alert to the department's Telegram chat (plus catch-all TELEGRAM_CHAT_IDS).
    Return (accepted, information). Never raises."""
    try:
        token = st.secrets["TELEGRAM_BOT_TOKEN"]
        chats = _telegram_targets(department)
        if not chats:
            return False, "TELEGRAM_CHAT_IDS is empty"
        failed = []
        for chat in chats:
            res = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                                data={"chat_id": chat, "text": text}, timeout=15)
            if not res.ok:
                failed.append(f"{chat}: {res.json().get('description', res.status_code)}")
        if failed:
            return len(failed) < len(chats), "; ".join(failed)
        return True, f"sent to {len(chats)} chat(s)"
    except Exception as e:
        return False, str(e).replace(str(st.secrets.get("TELEGRAM_BOT_TOKEN", "x")), "***")


def send_alert(text: str, department: str | None = None):
    """The app's one way to send an alert. Telegram if it is set up, otherwise WhatsApp (Twilio).
    Routes to st.secrets['telegram_routes'][department] plus catch-all TELEGRAM_CHAT_IDS."""
    try:
        telegram = "TELEGRAM_BOT_TOKEN" in st.secrets and "TELEGRAM_CHAT_IDS" in st.secrets
        whatsapp = "TWILIO_ACCOUNT_SID" in st.secrets
    except Exception:  # no secrets file at all
        telegram = whatsapp = False
    if telegram:
        sent, info = send_telegram(text, department=department)
        if sent or not whatsapp:
            return sent, info
    return send_whatsapp(text)
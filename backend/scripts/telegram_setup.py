"""Find your Telegram chat id and send a test alert.
1. In Telegram, search @BotFather, send /newbot, follow the steps, copy the token.
2. Put it in .streamlit/secrets.toml:   TELEGRAM_BOT_TOKEN = "123456:ABC..."
3. Open your new bot in Telegram and press Start (send "hi"). Every person who should get alerts does this once.
4. Run from the project root:   python scripts/telegram_setup.py
   It prints the chat ids. Put them in secrets.toml, comma separated:   TELEGRAM_CHAT_IDS = "111111111,222222222"
5. Run it again: it sends a test alert to all of them."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import requests  # noqa: E402
import streamlit as st  # noqa: E402

from backend.services.notify import send_telegram  # noqa: E402

token = st.secrets.get("TELEGRAM_BOT_TOKEN")
if not token:
    raise SystemExit("Add TELEGRAM_BOT_TOKEN to .streamlit/secrets.toml first.")

if "TELEGRAM_CHAT_IDS" not in st.secrets:
    updates = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15).json()
    if not updates.get("ok"):
        raise SystemExit(f"Telegram says: {updates.get('description')}  (is the token correct?)")
    people = {}
    for u in updates["result"]:
        chat = (u.get("message") or {}).get("chat")
        if chat:
            people[chat["id"]] = chat.get("first_name") or chat.get("title") or "?"
    if not people:
        raise SystemExit("No chats yet. Open your bot in Telegram, press Start, send 'hi', then run this again.")
    for chat_id, name in people.items():
        print(f"{name}: {chat_id}")
    raise SystemExit('\nAdd this to secrets.toml (several ids separated by commas):\nTELEGRAM_CHAT_IDS = "' + ",".join(map(str, people)) + '"\nThen run this script again to send a test.')

sent, info = send_telegram("✅ Smart SamadhanSathi test message. Telegram alerts are connected.")
print("Sent! Check Telegram." if sent else f"Not sent: {info}")
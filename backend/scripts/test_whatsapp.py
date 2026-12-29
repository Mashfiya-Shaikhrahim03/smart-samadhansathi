"""Send one test WhatsApp message with the same code the app uses.
Run from the project root:
    python scripts/test_whatsapp.py                    (uses the number in secrets.toml)
    python scripts/test_whatsapp.py +14155238886       (tries another sender number)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import streamlit as st  # noqa: E402

from backend.services.notify import SANDBOX_NUMBER, send_whatsapp  # noqa: E402

override = sys.argv[1] if len(sys.argv) > 1 else None
sender = override or st.secrets.get("TWILIO_WHATSAPP_FROM", SANDBOX_NUMBER.replace("whatsapp:", ""))
phone = str(st.secrets.get("MENTOR_PHONE", "(missing)"))
print("=" * 50)
print(f"FROM NUMBER USED : {sender}")
print(f"  (source: {'typed on the command line' if override else 'TWILIO_WHATSAPP_FROM in secrets.toml' if 'TWILIO_WHATSAPP_FROM' in st.secrets else 'default in the code'})")
print(f"TO (last 4 digits): {phone[-4:]}")
print(f"Account SID starts: {str(st.secrets.get('TWILIO_ACCOUNT_SID', '(missing)'))[:4]}")
print(f"Template mode     : {'ON' if 'TWILIO_CONTENT_SID' in st.secrets else 'off'}")
print("=" * 50)

sent, info = send_whatsapp("✅ Smart SamadhanSathi test message. WhatsApp alerts are connected.", override)
print("Sent! Check the phone." if sent else f"Not sent: {info}")
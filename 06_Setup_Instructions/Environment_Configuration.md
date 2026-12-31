# Environment & Secrets Configuration

Place all values inside `.streamlit/secrets.toml` (gitignored — **never commit real keys**).  
Use dummy placeholders below as a template:

```toml
# Supabase (required for auth, grievances, storage, pgvector RAG)
SUPABASE_URL = "https://your-project.supabase.co"
SUPABASE_KEY = "your-supabase-service-role-key"

# AI & Voice (required for intake, embeddings, attachment reading)
GROQ_API_KEY = "your-groq-api-key"
GEMINI_API_KEY = "your-gemini-api-key"

# Admin Portal Access (minimum 10 characters)
ADMIN_SETUP_KEY = "replace-with-strong-admin-setup-key"

# Telegram Bot Alerts (primary alert channel)
TELEGRAM_BOT_TOKEN = "your-telegram-bot-token"
TELEGRAM_CHAT_IDS = "123456789"

# Optional Observability (Langfuse)
LANGFUSE_PUBLIC_KEY = "pk-lf-..."
LANGFUSE_SECRET_KEY = "sk-lf-..."
LANGFUSE_HOST = "https://cloud.langfuse.com"

# Optional Backup Channel (Twilio WhatsApp Sandbox)
TWILIO_ACCOUNT_SID = "AC..."
TWILIO_AUTH_TOKEN = "your-twilio-auth-token"
MENTOR_PHONE = "+91XXXXXXXXXX"
TWILIO_WHATSAPP_FROM = "+14155238886"

# Optional Department-Specific Telegram Routing (keep as LAST section!)
[telegram_routes]
"Water Supply Department" = "111111111"
"Electricity Distribution Department" = "222222222"
```

## Notes
- `[telegram_routes]` **must be placed last** in `.streamlit/secrets.toml` so TOML does not treat later keys as belonging to that table.
- Local extension state (`data/policy_runtime.db`) is created automatically with zero database migrations.
- `EVIDENCE_INDEX` env var (optional): overrides default `data/evidence_index.json` path used by Extension 4.

"""AI providers: Groq first, Gemini as backup, with cached clients and JSON validation."""
import asyncio
import json
import re

import streamlit as st
from google import genai
from google.genai import types
from groq import Groq

GROQ_CHAT = "openai/gpt-oss-120b"
GROQ_STT = "whisper-large-v3"
GEMINI = "gemini-3.5-flash-lite"

VOICES = {
    "Hindi": "hi-IN-SwaraNeural",
    "Marathi": "mr-IN-AarohiNeural",
    "English": "en-IN-NeerjaNeural",
    "Telugu": "te-IN-ShrutiNeural",
}


@st.cache_resource
def _groq():
    return Groq(api_key=st.secrets["GROQ_API_KEY"], timeout=30, max_retries=1)


@st.cache_resource
def _gemini():
    return genai.Client(api_key=st.secrets["GEMINI_API_KEY"])


def _parse_json_object(text: str) -> dict:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from model, got {type(parsed).__name__}")
    return parsed


def ask_json(system: str, user: str, temperature: float = 0.2):
    """Return (dict, model used, error from main model or None)."""
    try:
        res = _groq().chat.completions.create(
            model=GROQ_CHAT,
            temperature=temperature,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return _parse_json_object(res.choices[0].message.content), GROQ_CHAT, None
    except Exception as e:
        res = _gemini().models.generate_content(
            model=GEMINI,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature,
                response_mime_type="application/json",
            ),
        )
        return _parse_json_object(res.text), GEMINI, str(e)


def transcribe(audio: bytes):
    """Voice to text. Return (text, model used, error from main model or None)."""
    try:
        res = _groq().audio.transcriptions.create(file=("voice.wav", audio), model=GROQ_STT)
        return res.text.strip(), GROQ_STT, None
    except Exception as e:
        res = _gemini().models.generate_content(
            model=GEMINI,
            contents=[
                "Write down exactly what is said, in the same language. Return only the words.",
                types.Part.from_bytes(data=audio, mime_type="audio/wav"),
            ],
        )
        return (res.text or "").strip(), GEMINI, str(e)


def describe_file(data: bytes, mime: str) -> str:
    """Read a photo or PDF (Gemini only). Returns a short description without personal details."""
    res = _gemini().models.generate_content(
        model=GEMINI,
        contents=[
            "This was attached to a civic complaint. In 2-3 sentences, state the civic problem and any "
            "location cue it shows. Leave out people's faces, names, phone numbers, emails, and ID numbers.",
            types.Part.from_bytes(data=data, mime_type=mime),
        ],
    )
    return (res.text or "").strip()


def speak(text: str, language: str):
    """Text to speech (mp3 bytes). Returns None if it fails, so chat still works."""
    async def run():
        import edge_tts

        data = b""
        async for chunk in edge_tts.Communicate(text, VOICES.get(language, VOICES["English"])).stream():
            if chunk["type"] == "audio":
                data += chunk["data"]
        return data

    try:
        asyncio.get_running_loop()
        # Running inside an active event loop; skip blocking call safely
        return None
    except RuntimeError:
        pass

    try:
        return asyncio.run(run()) or None
    except Exception:
        return None

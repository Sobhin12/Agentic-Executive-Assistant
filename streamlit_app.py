"""
Streamlit UI -- now a pure client of the FastAPI backend (api/main.py).

No agent/tool imports here at all. Everything goes over HTTP, the same way
a future React frontend would talk to the same API. This file only knows
about: creating a session, posting chat messages, posting confirmations,
uploading audio for transcription, and fetching TTS audio bytes.

Run the backend first:  uvicorn api.main:app --reload --port 8000
Then:                    streamlit run streamlit_app.py

API_BASE_URL defaults to localhost for native runs; in Docker Compose it's
set to http://api:8000 (the service name) via environment variable.
"""
import os

import requests
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

st.set_page_config(page_title="Executive Assistant", page_icon="🗓️", layout="wide")


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------
def api_create_session() -> str:
    r = requests.post(f"{API_BASE_URL}/session", timeout=10)
    r.raise_for_status()
    return r.json()["session_id"]


def api_chat(session_id: str, message: str) -> dict:
    r = requests.post(
        f"{API_BASE_URL}/chat", json={"session_id": session_id, "message": message}, timeout=60
    )
    r.raise_for_status()
    return r.json()


def api_confirm(session_id: str, decision: str) -> dict:
    r = requests.post(
        f"{API_BASE_URL}/confirm", json={"session_id": session_id, "decision": decision}, timeout=60
    )
    r.raise_for_status()
    return r.json()


def api_calendar() -> list:
    r = requests.get(f"{API_BASE_URL}/calendar", timeout=10)
    r.raise_for_status()
    return r.json()


def api_transcribe(audio_bytes: bytes) -> str:
    files = {"audio": ("clip.wav", audio_bytes, "audio/wav")}
    r = requests.post(f"{API_BASE_URL}/transcribe", files=files, timeout=30)
    r.raise_for_status()
    return r.json()["transcript"]


def api_speak(text: str) -> bytes:
    r = requests.post(f"{API_BASE_URL}/speak", json={"text": text}, timeout=30)
    r.raise_for_status()
    return r.content


# ---------------------------------------------------------------------------
# Session state init
# ---------------------------------------------------------------------------
def init_state():
    if "session_id" not in st.session_state:
        try:
            st.session_state.session_id = api_create_session()
        except requests.RequestException as e:
            st.error(f"Can't reach the API backend at {API_BASE_URL}: {e}")
            st.stop()
        st.session_state.chat = []
        st.session_state.pending_confirmation = None
        st.session_state.last_audio_reply = None
        st.session_state.last_audio_id = None


init_state()
session_id = st.session_state.session_id


# ---------------------------------------------------------------------------
# Sidebar -- calendar view + settings
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("📅 Upcoming meetings")
    try:
        events = api_calendar()
        if events:
            for e in events:
                st.markdown(f"**{e['title']}**  \n{e['start']} → {e['end']}  \n_{', '.join(e['attendees'])}_")
                st.divider()
        else:
            st.caption("No upcoming meetings.")
    except requests.RequestException as e:
        st.caption(f"Couldn't load calendar: {e}")

    st.header("⚙️ Settings")
    st.caption(f"API: `{API_BASE_URL}`")
    st.caption(f"Session: `{session_id[:8]}…`")

    if st.button("🗑️ Clear conversation"):
        for key in ("session_id", "chat", "pending_confirmation", "last_audio_reply", "last_audio_id"):
            st.session_state.pop(key, None)
        st.rerun()


# ---------------------------------------------------------------------------
# Main area
# ---------------------------------------------------------------------------
st.title("🗓️ Voice Executive Assistant")

# Pending confirmation banner
if st.session_state.pending_confirmation:
    pending = st.session_state.pending_confirmation
    st.warning(f"**Waiting on your confirmation:** {pending['description']}")
    col1, col2, _ = st.columns([1, 1, 4])
    with col1:
        if st.button("✅ Yes, confirm", type="primary"):
            result = api_confirm(session_id, "yes")
            st.session_state.chat.append({"role": "assistant", "content": result["reply"]})
            st.session_state.pending_confirmation = result.get("pending_confirmation")
            st.session_state.last_audio_reply = result["reply"]
            st.rerun()
    with col2:
        if st.button("❌ No, cancel"):
            result = api_confirm(session_id, "no")
            st.session_state.chat.append({"role": "assistant", "content": result["reply"]})
            st.session_state.pending_confirmation = result.get("pending_confirmation")
            st.session_state.last_audio_reply = result["reply"]
            st.rerun()

# Chat history
for msg in st.session_state.chat:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])

# Autoplay the most recent assistant reply
if st.session_state.last_audio_reply:
    try:
        audio_bytes = api_speak(st.session_state.last_audio_reply)
        st.audio(audio_bytes, autoplay=True)
    except requests.RequestException as e:
        st.caption(f"(voice playback unavailable: {e})")
    st.session_state.last_audio_reply = None


def handle_user_turn(user_text: str):
    st.session_state.chat.append({"role": "user", "content": user_text})
    result = api_chat(session_id, user_text)
    st.session_state.chat.append({"role": "assistant", "content": result["reply"]})
    st.session_state.pending_confirmation = result.get("pending_confirmation")
    st.session_state.last_audio_reply = result["reply"]
    st.rerun()


# --- Mic input ---
st.subheader("🎙️ Speak")
audio_value = st.audio_input("Record a message")
if audio_value is not None:
    audio_bytes = audio_value.getvalue()
    audio_id = hash(audio_bytes)
    if st.session_state.last_audio_id != audio_id:
        st.session_state.last_audio_id = audio_id
        with st.spinner("Transcribing..."):
            try:
                transcript = api_transcribe(audio_bytes)
            except requests.RequestException as e:
                st.error(f"Transcription failed: {e}")
                transcript = ""
        if transcript:
            handle_user_turn(transcript)
        else:
            st.caption("Didn't catch that — try again.")

# --- Text input fallback ---
st.subheader("⌨️ Or type")
if user_text := st.chat_input("Type a request..."):
    handle_user_turn(user_text)

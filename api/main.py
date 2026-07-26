"""
FastAPI backend.

This is the one interface boundary between "agent logic" and "any UI" —
Streamlit talks to it over HTTP today, and a future React app (or the
mobile app, or a CLI, or anything else) would talk to the exact same
endpoints without touching src/agent.py at all.

Run with:  uvicorn api.main:app --reload --port 8000
"""
from datetime import datetime, timedelta

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from api.schemas import (
    ChatRequest,
    ChatResponse,
    ConfirmRequest,
    MeetingOut,
    PendingConfirmation,
    SessionResponse,
    SpeakRequest,
)
from api.session_manager import session_manager
from src.config import config
from src.logger import get_logger
from src.stt import SpeechToText
from src.tools.calendar_tools import list_meetings
from src.tts import TextToSpeech

log = get_logger(__name__)

app = FastAPI(title="Executive Assistant API", version="1.0")

# CORS wide open for local dev. Lock this down to your actual frontend
# origin(s) before deploying anywhere public.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Deepgram clients are safe to share across requests — instantiate once.
_stt = SpeechToText()
_tts = TextToSpeech()


@app.on_event("startup")
def on_startup():
    config.validate()
    log.info("FastAPI backend started")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/session", response_model=SessionResponse)
def create_session():
    session_id = session_manager.create()
    return SessionResponse(session_id=session_id)


def _to_chat_response(agent, reply: str) -> ChatResponse:
    pending = None
    if agent.gate.has_pending:
        p = agent.gate.pending
        pending = PendingConfirmation(tool_name=p.tool_name, description=p.description)
    return ChatResponse(reply=reply, pending_confirmation=pending)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    try:
        agent = session_manager.get(req.session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown session_id — call POST /session first")

    reply = agent.process(req.message)
    return _to_chat_response(agent, reply)


@app.post("/confirm", response_model=ChatResponse)
def confirm(req: ConfirmRequest):
    try:
        agent = session_manager.get(req.session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown session_id — call POST /session first")

    if req.decision not in ("yes", "no"):
        raise HTTPException(status_code=400, detail="decision must be 'yes' or 'no'")
    if not agent.gate.has_pending:
        raise HTTPException(status_code=409, detail="No pending confirmation for this session")

    reply = agent.process(req.decision)
    return _to_chat_response(agent, reply)


@app.get("/calendar", response_model=list[MeetingOut])
def calendar(days_ahead: int = 14):
    now = datetime.now()
    events = list_meetings(now.isoformat(), (now + timedelta(days=days_ahead)).isoformat())
    return [MeetingOut(**e) for e in sorted(events, key=lambda x: x["start"])]


@app.post("/transcribe")
async def transcribe(audio: UploadFile):
    audio_bytes = await audio.read()
    transcript = _stt.transcribe(audio_bytes)
    return {"transcript": transcript}


@app.post("/speak")
def speak(req: SpeakRequest):
    audio_bytes = _tts.synthesize(req.text)
    return Response(content=audio_bytes, media_type="audio/wav")

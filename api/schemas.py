from typing import Optional

from pydantic import BaseModel


class SessionResponse(BaseModel):
    session_id: str


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ConfirmRequest(BaseModel):
    session_id: str
    decision: str  # "yes" or "no"


class PendingConfirmation(BaseModel):
    tool_name: str
    description: str


class ChatResponse(BaseModel):
    reply: str
    pending_confirmation: Optional[PendingConfirmation] = None


class SpeakRequest(BaseModel):
    text: str


class MeetingOut(BaseModel):
    id: str
    title: str
    start: str
    end: str
    attendees: list[str]

"""
Calendar backend.

Two implementations behind one interface:
  - MockCalendarBackend  : local JSON file, zero setup, used by default.
  - GoogleCalendarBackend: real Google Calendar, used when USE_MOCK_BACKEND=false.

The agent only ever talks to `get_calendar_backend()` — swapping mock vs
real Google is a one-line env var change, nothing else in the codebase
needs to know.
"""
import json
import os
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from src.config import config
from src.logger import get_logger

log = get_logger(__name__)

CALENDAR_FILE = os.path.join(config.DATA_DIR, "calendar.json")


class CalendarBackend(ABC):
    @abstractmethod
    def list_events(self, start_iso: str, end_iso: str) -> list[dict]:
        ...

    @abstractmethod
    def create_event(self, title: str, start_iso: str, end_iso: str, attendees: list[str]) -> dict:
        ...

    @abstractmethod
    def update_event(self, event_id: str, **changes) -> dict:
        ...

    @abstractmethod
    def cancel_event(self, event_id: str) -> bool:
        ...


class MockCalendarBackend(CalendarBackend):
    """Stores events in data/calendar.json. Good enough to fully exercise
    the agent loop, conflict detection, and confirmation gate without any
    external account setup."""

    def __init__(self, path: str = CALENDAR_FILE):
        self.path = path
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            with open(self.path, "w") as f:
                json.dump([], f)

    def _load(self) -> list[dict]:
        with open(self.path, "r") as f:
            return json.load(f)

    def _save(self, events: list[dict]):
        with open(self.path, "w") as f:
            json.dump(events, f, indent=2, default=str)

    def list_events(self, start_iso: str, end_iso: str) -> list[dict]:
        start = datetime.fromisoformat(start_iso)
        end = datetime.fromisoformat(end_iso)
        events = self._load()
        out = [
            e for e in events
            if datetime.fromisoformat(e["start"]) < end
            and datetime.fromisoformat(e["end"]) > start
        ]
        log.debug(f"list_events({start_iso}, {end_iso}) -> {len(out)} events")
        return out

    def create_event(self, title: str, start_iso: str, end_iso: str, attendees: list[str]) -> dict:
        events = self._load()
        event = {
            "id": str(uuid.uuid4())[:8],
            "title": title,
            "start": start_iso,
            "end": end_iso,
            "attendees": attendees,
            "status": "confirmed",
        }
        events.append(event)
        self._save(events)
        log.info(f"Created event {event['id']}: '{title}' at {start_iso}")
        return event

    def update_event(self, event_id: str, **changes) -> dict:
        events = self._load()
        for e in events:
            if e["id"] == event_id:
                e.update(changes)
                self._save(events)
                log.info(f"Updated event {event_id}: {changes}")
                return e
        raise ValueError(f"No event with id {event_id}")

    def cancel_event(self, event_id: str) -> bool:
        events = self._load()
        new_events = [e for e in events if e["id"] != event_id]
        if len(new_events) == len(events):
            log.warning(f"cancel_event: no event with id {event_id}")
            return False
        self._save(new_events)
        log.info(f"Cancelled event {event_id}")
        return True


class GoogleCalendarBackend(CalendarBackend):
    """Real Google Calendar backend. Requires:
      1. A Google Cloud project with the Calendar API enabled
      2. OAuth client credentials saved at GOOGLE_CREDENTIALS_PATH
    First run will open a browser for the OAuth consent flow and cache a
    token at GOOGLE_TOKEN_PATH. See README for step-by-step setup.
    """

    SCOPES = ["https://www.googleapis.com/auth/calendar"]

    def __init__(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        creds = None
        if os.path.exists(config.GOOGLE_TOKEN_PATH):
            creds = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN_PATH, self.SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    config.GOOGLE_CREDENTIALS_PATH, self.SCOPES
                )
                creds = flow.run_local_server(port=0)
            with open(config.GOOGLE_TOKEN_PATH, "w") as f:
                f.write(creds.to_json())

        self.service = build("calendar", "v3", credentials=creds)
        log.info("Connected to Google Calendar")

    def list_events(self, start_iso: str, end_iso: str) -> list[dict]:
        result = self.service.events().list(
            calendarId="primary", timeMin=start_iso + "Z", timeMax=end_iso + "Z",
            singleEvents=True, orderBy="startTime",
        ).execute()
        return result.get("items", [])

    def create_event(self, title: str, start_iso: str, end_iso: str, attendees: list[str]) -> dict:
        body = {
            "summary": title,
            "start": {"dateTime": start_iso, "timeZone": config.TIMEZONE},
            "end": {"dateTime": end_iso, "timeZone": config.TIMEZONE},
            "attendees": [{"email": a} for a in attendees],
        }
        event = self.service.events().insert(calendarId="primary", body=body).execute()
        log.info(f"Created Google Calendar event {event['id']}: '{title}'")
        return event

    def update_event(self, event_id: str, **changes) -> dict:
        event = self.service.events().patch(
            calendarId="primary", eventId=event_id, body=changes
        ).execute()
        log.info(f"Updated Google Calendar event {event_id}")
        return event

    def cancel_event(self, event_id: str) -> bool:
        self.service.events().delete(calendarId="primary", eventId=event_id).execute()
        log.info(f"Cancelled Google Calendar event {event_id}")
        return True


def get_calendar_backend() -> CalendarBackend:
    if config.USE_MOCK_BACKEND:
        return MockCalendarBackend()
    return GoogleCalendarBackend()


# ---------------------------------------------------------------------------
# High-level tool functions exposed to the LLM (these wrap the backend and
# add the conflict-detection / preference logic described in the design).
# ---------------------------------------------------------------------------

_backend = get_calendar_backend()


def check_conflicts(start_iso: str, end_iso: str) -> dict:
    """Check whether a proposed meeting time conflicts with existing events,
    respects the buffer between meetings, and respects the 'no meetings
    before X' preference."""
    start = datetime.fromisoformat(start_iso)
    end = datetime.fromisoformat(end_iso)

    no_before = datetime.strptime(config.NO_MEETINGS_BEFORE, "%H:%M").time()
    if start.time() < no_before:
        return {
            "conflict": True,
            "reason": f"Proposed time is before your preferred start time of {config.NO_MEETINGS_BEFORE}.",
            "conflicting_events": [],
        }

    buffer = timedelta(minutes=config.MEETING_BUFFER_MINUTES)
    window_start = (start - buffer).isoformat()
    window_end = (end + buffer).isoformat()
    nearby = _backend.list_events(window_start, window_end)

    if nearby:
        log.info(f"Conflict found for {start_iso}-{end_iso}: {len(nearby)} nearby event(s)")
        return {
            "conflict": True,
            "reason": "Overlaps or is too close to an existing event.",
            "conflicting_events": nearby,
        }

    return {"conflict": False, "reason": None, "conflicting_events": []}


def schedule_meeting(title: str, start_iso: str, end_iso: str, attendees: list[str]) -> dict:
    """Actually create the event. Should only be called AFTER the
    confirmation gate has approved it."""
    return _backend.create_event(title, start_iso, end_iso, attendees)


def reschedule_meeting(event_id: str, new_start_iso: str, new_end_iso: str) -> dict:
    return _backend.update_event(event_id, start=new_start_iso, end=new_end_iso)


def cancel_meeting(event_id: str) -> bool:
    return _backend.cancel_event(event_id)


def list_meetings(start_iso: str, end_iso: str) -> list[dict]:
    return _backend.list_events(start_iso, end_iso)

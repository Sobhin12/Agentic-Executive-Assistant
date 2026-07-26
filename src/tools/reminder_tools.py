"""
Simple reminder store + background thread that fires due reminders.

Kept intentionally simple for the weekend-project scope: reminders live in
a JSON file, and a daemon thread polls every 30s. The fire callback is
injected by main.py so this module doesn't need to know about TTS.
"""
import json
import os
import threading
import time
import uuid
from datetime import datetime

from src.config import config
from src.logger import get_logger

log = get_logger(__name__)

REMINDER_FILE = os.path.join(config.DATA_DIR, "reminders.json")
_POLL_SECONDS = 30


class ReminderStore:
    def __init__(self, path: str = REMINDER_FILE):
        self.path = path
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            with open(self.path, "w") as f:
                json.dump([], f)
        self._lock = threading.Lock()
        self._on_fire = None  # callback(reminder: dict) set by main.py
        self._stop = threading.Event()
        self._thread = None

    def _load(self) -> list[dict]:
        with self._lock, open(self.path, "r") as f:
            return json.load(f)

    def _save(self, reminders: list[dict]):
        with self._lock, open(self.path, "w") as f:
            json.dump(reminders, f, indent=2)

    def add(self, message: str, remind_at_iso: str, meeting_id: str | None = None) -> dict:
        reminders = self._load()
        r = {
            "id": str(uuid.uuid4())[:8],
            "message": message,
            "remind_at": remind_at_iso,
            "meeting_id": meeting_id,
            "fired": False,
        }
        reminders.append(r)
        self._save(reminders)
        log.info(f"Reminder set: '{message}' at {remind_at_iso}")
        return r

    def due(self) -> list[dict]:
        now = datetime.now()
        reminders = self._load()
        return [
            r for r in reminders
            if not r["fired"] and datetime.fromisoformat(r["remind_at"]) <= now
        ]

    def mark_fired(self, reminder_id: str):
        reminders = self._load()
        for r in reminders:
            if r["id"] == reminder_id:
                r["fired"] = True
        self._save(reminders)

    def set_fire_callback(self, callback):
        """callback(reminder: dict) -> None, called when a reminder is due."""
        self._on_fire = callback

    def start_background_checker(self):
        if self._thread and self._thread.is_alive():
            return

        def _loop():
            log.info("Reminder checker thread started")
            while not self._stop.is_set():
                for r in self.due():
                    log.info(f"Reminder due: '{r['message']}'")
                    if self._on_fire:
                        try:
                            self._on_fire(r)
                        except Exception:
                            log.exception("Reminder fire callback failed")
                    self.mark_fired(r["id"])
                self._stop.wait(_POLL_SECONDS)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()


_store = ReminderStore()


def set_reminder(message: str, remind_at_iso: str, meeting_id: str | None = None) -> dict:
    """Tool function exposed to the LLM."""
    return _store.add(message, remind_at_iso, meeting_id)


def get_reminder_store() -> ReminderStore:
    return _store

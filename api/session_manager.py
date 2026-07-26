"""
In-memory session store: one Agent instance per browser/client session.

Fine for a single-user personal project. If this ever needs to support
multiple concurrent real users, swap the dict for Redis (you've already
worked with Redis session-state patterns) keyed the same way, and this is
the only file that would need to change — callers only see get()/create().
"""
import threading
import time
import uuid

from src.agent import Agent
from src.logger import get_logger

log = get_logger(__name__)

_SESSION_TTL_SECONDS = 60 * 60 * 6  # 6 hours


class SessionManager:
    def __init__(self):
        self._sessions: dict[str, dict] = {}  # session_id -> {"agent": Agent, "last_used": ts}
        self._lock = threading.Lock()

    def create(self) -> str:
        session_id = str(uuid.uuid4())
        with self._lock:
            self._sessions[session_id] = {"agent": Agent(), "last_used": time.time()}
        log.info(f"Created session {session_id}")
        return session_id

    def get(self, session_id: str) -> Agent:
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None:
                raise KeyError(f"Unknown session_id: {session_id}")
            entry["last_used"] = time.time()
            return entry["agent"]

    def cleanup_expired(self):
        now = time.time()
        with self._lock:
            expired = [
                sid for sid, e in self._sessions.items()
                if now - e["last_used"] > _SESSION_TTL_SECONDS
            ]
            for sid in expired:
                del self._sessions[sid]
        if expired:
            log.info(f"Cleaned up {len(expired)} expired session(s)")


session_manager = SessionManager()

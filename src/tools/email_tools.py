"""
Email backend. Same mock/real split as calendar_tools.py.

IMPORTANT: send_email should only ever be invoked by the agent AFTER the
confirmation gate approves it (see src/confirmation.py + src/agent.py).
This module itself doesn't enforce that — it's a plain tool. The gate is
enforced in the agent loop, on purpose, so it's in one obvious place.
"""
import json
import os
import uuid
from abc import ABC, abstractmethod

from src.config import config
from src.logger import get_logger

log = get_logger(__name__)

EMAIL_FILE = os.path.join(config.DATA_DIR, "emails.json")


class EmailBackend(ABC):
    @abstractmethod
    def search(self, query: str, limit: int = 5) -> list[dict]:
        ...

    @abstractmethod
    def send(self, to: str, subject: str, body: str) -> dict:
        ...


class MockEmailBackend(EmailBackend):
    """Local JSON file acting as a fake inbox/sent-mail store, seeded with
    a few sample threads so search_email has something to find."""

    def __init__(self, path: str = EMAIL_FILE):
        self.path = path
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            with open(self.path, "w") as f:
                json.dump(_SEED_EMAILS, f, indent=2)

    def _load(self) -> list[dict]:
        with open(self.path, "r") as f:
            return json.load(f)

    def _save(self, emails: list[dict]):
        with open(self.path, "w") as f:
            json.dump(emails, f, indent=2)

    def search(self, query: str, limit: int = 5) -> list[dict]:
        emails = self._load()
        q = query.lower()
        matches = [
            e for e in emails
            if q in e["subject"].lower()
            or q in e["from"].lower()
            or q in e["body"].lower()
        ]
        log.debug(f"search_email('{query}') -> {len(matches)} matches")
        return matches[:limit]

    def send(self, to: str, subject: str, body: str) -> dict:
        emails = self._load()
        record = {
            "id": str(uuid.uuid4())[:8],
            "from": "me",
            "to": to,
            "subject": subject,
            "body": body,
            "status": "sent",
        }
        emails.append(record)
        self._save(emails)
        log.info(f"Sent email to {to} — subject: '{subject}'")
        return record


class GmailBackend(EmailBackend):
    """Real Gmail backend via the Gmail API. Requires the same OAuth
    credentials file as GoogleCalendarBackend, with the gmail scope added."""

    SCOPES = ["https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/gmail.readonly"]

    def __init__(self):
        import base64
        from email.mime.text import MIMEText

        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        self._MIMEText = MIMEText
        self._b64encode = base64.urlsafe_b64encode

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

        self.service = build("gmail", "v1", credentials=creds)
        log.info("Connected to Gmail")

    def search(self, query: str, limit: int = 5) -> list[dict]:
        result = self.service.users().messages().list(
            userId="me", q=query, maxResults=limit
        ).execute()
        return result.get("messages", [])

    def send(self, to: str, subject: str, body: str) -> dict:
        message = self._MIMEText(body)
        message["to"] = to
        message["subject"] = subject
        raw = self._b64encode(message.as_bytes()).decode()
        sent = self.service.users().messages().send(
            userId="me", body={"raw": raw}
        ).execute()
        log.info(f"Sent Gmail message to {to} — subject: '{subject}'")
        return sent


_SEED_EMAILS = [
    {
        "id": "seed1",
        "from": "priya@example.com",
        "to": "me",
        "subject": "Q3 review deck",
        "body": "Hey, can we sync on the Q3 numbers before Friday's review?",
        "status": "received",
    },
    {
        "id": "seed2",
        "from": "vendor@example.com",
        "to": "me",
        "subject": "Invoice #4521 overdue",
        "body": "This is a reminder that invoice 4521 is now 5 days overdue.",
        "status": "received",
    },
]


def get_email_backend() -> EmailBackend:
    if config.USE_MOCK_BACKEND:
        return MockEmailBackend()
    return GmailBackend()


_backend = get_email_backend()


def search_email(query: str, limit: int = 5) -> list[dict]:
    """Look up past emails/threads matching a query — used to pull context
    before drafting a reply."""
    return _backend.search(query, limit)


def draft_reply(to: str, subject: str, body: str) -> dict:
    """Generate a draft only. Does NOT send. The agent reads this back to
    the user and only calls send_email after explicit confirmation."""
    log.info(f"Drafted (not sent) reply to {to} — subject: '{subject}'")
    return {"to": to, "subject": subject, "body": body, "status": "draft"}


def send_email(to: str, subject: str, body: str) -> dict:
    """Actually sends. Must only be called after the confirmation gate
    approves it — enforced in src/agent.py, not here."""
    return _backend.send(to, subject, body)

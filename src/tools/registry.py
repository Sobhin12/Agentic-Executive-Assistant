"""
Central tool registry.

Each tool has:
  - an OpenAI-function-calling-format schema (sent to the LLM)
  - a python callable
  - a `mutating` flag — True means it changes real-world state (sends an
    email, books/cancels a meeting) and MUST go through the confirmation
    gate in src/agent.py before being executed. Read-only tools run freely.
"""
from src.logger import get_logger
from src.tools.calendar_tools import (
    cancel_meeting,
    check_conflicts,
    list_meetings,
    reschedule_meeting,
    schedule_meeting,
)
from src.tools.email_tools import draft_reply, search_email, send_email
from src.tools.reminder_tools import set_reminder

log = get_logger(__name__)


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "check_conflicts",
            "description": (
                "Check whether a proposed meeting time conflicts with existing "
                "events, the user's buffer preference, or their 'no meetings "
                "before X' preference. ALWAYS call this before proposing or "
                "booking a meeting time."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start_iso": {"type": "string", "description": "ISO 8601 datetime, e.g. 2026-07-27T15:00:00"},
                    "end_iso": {"type": "string", "description": "ISO 8601 datetime"},
                },
                "required": ["start_iso", "end_iso"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_meetings",
            "description": "List existing meetings/events in a time range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "start_iso": {"type": "string"},
                    "end_iso": {"type": "string"},
                },
                "required": ["start_iso", "end_iso"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "schedule_meeting",
            "description": (
                "Book a meeting on the calendar. MUTATING — only call this "
                "after the user has explicitly confirmed the proposed time."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start_iso": {"type": "string"},
                    "end_iso": {"type": "string"},
                    "attendees": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "start_iso", "end_iso", "attendees"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule_meeting",
            "description": "Move an existing meeting to a new time. MUTATING — requires confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_id": {"type": "string"},
                    "new_start_iso": {"type": "string"},
                    "new_end_iso": {"type": "string"},
                },
                "required": ["event_id", "new_start_iso", "new_end_iso"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_meeting",
            "description": "Cancel an existing meeting. MUTATING — requires confirmation.",
            "parameters": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_email",
            "description": "Search past emails/threads for context (e.g. before drafting a reply).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft_reply",
            "description": "Draft an email reply WITHOUT sending it. Always draft first and read it back before sending.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_email",
            "description": "Actually send an email. MUTATING — only call after explicit user confirmation of the drafted content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_reminder",
            "description": "Set a reminder that will be spoken aloud at the given time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {"type": "string"},
                    "remind_at_iso": {"type": "string"},
                    "meeting_id": {"type": "string"},
                },
                "required": ["message", "remind_at_iso"],
            },
        },
    },
]

# name -> (callable, is_mutating)
TOOL_IMPLEMENTATIONS = {
    "check_conflicts": (check_conflicts, False),
    "list_meetings": (list_meetings, False),
    "schedule_meeting": (schedule_meeting, True),
    "reschedule_meeting": (reschedule_meeting, True),
    "cancel_meeting": (cancel_meeting, True),
    "search_email": (search_email, False),
    "draft_reply": (draft_reply, False),
    "send_email": (send_email, True),
    "set_reminder": (set_reminder, False),
}


def is_mutating(tool_name: str) -> bool:
    if tool_name not in TOOL_IMPLEMENTATIONS:
        log.warning(f"Unknown tool '{tool_name}' — treating as mutating to be safe")
        return True
    return TOOL_IMPLEMENTATIONS[tool_name][1]


def call_tool(tool_name: str, arguments: dict):
    if tool_name not in TOOL_IMPLEMENTATIONS:
        raise ValueError(f"Unknown tool: {tool_name}")
    func, _ = TOOL_IMPLEMENTATIONS[tool_name]
    log.debug(f"Calling tool {tool_name}({arguments})")
    result = func(**arguments)
    log.debug(f"Tool {tool_name} returned: {result}")
    return result

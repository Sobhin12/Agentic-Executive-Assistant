"""
Confirmation gate.

Any MUTATING tool call (send_email, schedule_meeting, reschedule_meeting,
cancel_meeting) must pass through here before it's executed. The flow:

  1. Agent decides it wants to call a mutating tool.
  2. Instead of executing immediately, it registers a PendingAction and
     speaks a plain-language description of what it's about to do.
  3. The next user utterance is checked against this gate BEFORE being
     passed back into the normal agent loop.
       - clear affirmative  -> approved, tool executes
       - clear negative     -> cancelled, nothing happens
       - anything else (edit/ambiguous) -> treated as new instruction,
         fed back to the agent to regenerate the proposal, gate stays open

This keeps "did the user actually say yes" logic in one auditable place
instead of scattered through prompt instructions the LLM might ignore.
"""
from dataclasses import dataclass
from typing import Any, Optional

from src.logger import get_logger

log = get_logger(__name__)

_AFFIRMATIVE = {
    "yes", "yeah", "yep", "yup", "confirm", "confirmed", "send it", "book it",
    "do it", "go ahead", "correct", "sounds good", "approve", "approved",
    "send", "book", "ok send it", "okay send it", "please do",
}
_NEGATIVE = {
    "no", "nope", "cancel", "don't", "do not", "stop", "wait", "hold on",
    "abort", "never mind", "nevermind",
}


@dataclass
class PendingAction:
    tool_name: str
    arguments: dict
    description: str  # plain-language summary spoken/shown to the user


class ConfirmationGate:
    def __init__(self):
        self._pending: Optional[PendingAction] = None

    @property
    def has_pending(self) -> bool:
        return self._pending is not None

    @property
    def pending(self) -> Optional[PendingAction]:
        return self._pending

    def request(self, tool_name: str, arguments: dict, description: str) -> PendingAction:
        action = PendingAction(tool_name=tool_name, arguments=arguments, description=description)
        self._pending = action
        log.info(f"Confirmation requested for {tool_name}: {description}")
        return action

    def clear(self):
        self._pending = None

    def resolve(self, user_utterance: str) -> str:
        """Returns one of: 'approved', 'denied', 'unclear'.
        On 'approved' the caller should execute self.pending, then clear().
        On 'denied' the caller should just clear().
        On 'unclear' the pending action stays open — treat the utterance as
        an edit/new instruction and let the agent regenerate the proposal.
        """
        text = user_utterance.strip().lower()

        if any(text == neg or text.startswith(neg + " ") for neg in _NEGATIVE):
            log.info(f"Confirmation denied: '{user_utterance}'")
            return "denied"

        if any(text == aff or text.startswith(aff) for aff in _AFFIRMATIVE):
            log.info(f"Confirmation approved: '{user_utterance}'")
            return "approved"

        log.info(f"Confirmation unclear, treating as edit: '{user_utterance}'")
        return "unclear"

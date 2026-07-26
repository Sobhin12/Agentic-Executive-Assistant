"""
Core agent loop.

process(user_text) -> assistant_text

Handles:
  - normal tool-calling turns (read-only tools execute immediately)
  - intercepting mutating tool calls and routing them through the
    confirmation gate instead of executing them straight away
  - resolving a pending confirmation on the NEXT user turn before doing
    anything else
"""
import json

from src.confirmation import ConfirmationGate
from src.llm_client import llm_client
from src.logger import get_logger
from src.prompts import build_system_prompt
from src.tools.registry import TOOL_SCHEMAS, call_tool, is_mutating

log = get_logger(__name__)

MAX_TOOL_ITERATIONS = 6


class Agent:
    def __init__(self):
        self.gate = ConfirmationGate()
        self.history: list[dict] = [{"role": "system", "content": build_system_prompt()}]

    def process(self, user_text: str) -> str:
        log.info(f"User: {user_text}")

        # 1. If there's a pending mutating action, this turn is first
        #    checked against the confirmation gate, not sent straight to the LLM.
        if self.gate.has_pending:
            outcome = self.gate.resolve(user_text)
            if outcome == "approved":
                return self._execute_pending()
            elif outcome == "denied":
                pending = self.gate.pending
                self.gate.clear()
                self.history.append({"role": "user", "content": user_text})
                reply = "Okay, cancelled. Nothing was changed."
                self.history.append({"role": "assistant", "content": reply})
                log.info(f"Assistant: {reply}")
                return reply
            # "unclear" -> fall through, treat as a correction/new instruction
            # and let the normal agent loop regenerate the proposal.
            log.info("Treating utterance as a correction to the pending action")

        self.history.append({"role": "user", "content": user_text})
        return self._run_agent_loop()

    def _execute_pending(self) -> str:
        action = self.gate.pending
        try:
            result = call_tool(action.tool_name, action.arguments)
            log.info(f"Executed confirmed mutating action {action.tool_name} -> {result}")
            self.history.append({
                "role": "user",
                "content": f"[System note: user confirmed. {action.tool_name} executed successfully: {result}]",
            })
        except Exception as e:
            log.exception(f"Failed to execute confirmed action {action.tool_name}")
            self.history.append({
                "role": "user",
                "content": f"[System note: {action.tool_name} failed with error: {e}]",
            })
        finally:
            self.gate.clear()

        # Let the LLM phrase the final confirmation to the user naturally.
        return self._run_agent_loop()

    def _run_agent_loop(self) -> str:
        for i in range(MAX_TOOL_ITERATIONS):
            message = llm_client.chat(self.history, tools=TOOL_SCHEMAS)

            if not message.tool_calls:
                reply = message.content or ""
                self.history.append({"role": "assistant", "content": reply})
                log.info(f"Assistant: {reply}")
                return reply

            # Model wants to call one or more tools.
            self.history.append({
                "role": "assistant",
                "content": message.content,
                "tool_calls": [tc.model_dump() for tc in message.tool_calls],
            })

            for tc in message.tool_calls:
                tool_name = tc.function.name
                try:
                    arguments = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    log.error(f"Bad JSON arguments from model for {tool_name}: {tc.function.arguments}")
                    arguments = {}

                if is_mutating(tool_name):
                    # Don't execute — hand control back to the model to phrase
                    # a confirmation request, and park the action in the gate.
                    description = self._describe_action(tool_name, arguments)
                    self.gate.request(tool_name, arguments, description)
                    self.history.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": (
                            f"[Not executed yet — awaiting user confirmation. "
                            f"Ask the user to confirm: {description}]"
                        ),
                    })
                else:
                    try:
                        result = call_tool(tool_name, arguments)
                    except Exception as e:
                        log.exception(f"Tool {tool_name} raised an exception")
                        result = {"error": str(e)}
                    self.history.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, default=str),
                    })

            if self.gate.has_pending:
                # Ask the model for one more turn so it can phrase the
                # confirmation question, then stop and wait for the user.
                message = llm_client.chat(self.history, tools=TOOL_SCHEMAS)
                reply = message.content or f"Confirm: {self.gate.pending.description}?"
                self.history.append({"role": "assistant", "content": reply})
                log.info(f"Assistant (awaiting confirmation): {reply}")
                return reply

        log.warning("Hit MAX_TOOL_ITERATIONS without a final answer")
        return "Sorry, I got stuck processing that — could you rephrase?"

    @staticmethod
    def _describe_action(tool_name: str, arguments: dict) -> str:
        if tool_name == "schedule_meeting":
            return (
                f"book '{arguments.get('title')}' from {arguments.get('start_iso')} "
                f"to {arguments.get('end_iso')} with {', '.join(arguments.get('attendees', []))}"
            )
        if tool_name == "reschedule_meeting":
            return f"move meeting {arguments.get('event_id')} to {arguments.get('new_start_iso')}"
        if tool_name == "cancel_meeting":
            return f"cancel meeting {arguments.get('event_id')}"
        if tool_name == "send_email":
            return f"send an email to {arguments.get('to')} with subject '{arguments.get('subject')}'"
        return f"perform {tool_name} with {arguments}"

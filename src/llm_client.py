"""
Thin wrapper around Groq's OpenAI-compatible chat completions endpoint.

Using the `openai` python SDK pointed at Groq's base_url means this code
would also work unmodified against OpenAI, HF Inference Providers, or any
other OpenAI-compatible router — only config.GROQ_BASE_URL / API key /
model name need to change.
"""
from openai import OpenAI

from src.config import config
from src.logger import get_logger

log = get_logger(__name__)


class LLMClient:
    def __init__(self):
        self.client = OpenAI(api_key=config.GROQ_API_KEY, base_url=config.GROQ_BASE_URL)
        self.model = config.GROQ_MODEL

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> "ChatCompletionMessage":
        log.debug(f"LLM request: {len(messages)} messages, model={self.model}")
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools,
            tool_choice="auto" if tools else None,
            temperature=0.3,
        )
        choice = response.choices[0].message
        log.debug(f"LLM response: {choice}")
        return choice


llm_client = LLMClient()

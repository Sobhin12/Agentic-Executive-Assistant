"""
Central configuration loader.
Reads everything from environment variables (see .env.example) so the
same code runs identically on a laptop or inside the Docker container.
"""
import os
from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Config:
    # --- LLM (Groq via OpenAI-compatible endpoint) ---
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_BASE_URL: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

    # --- Deepgram (STT + TTS) ---
    DEEPGRAM_API_KEY: str = os.getenv("DEEPGRAM_API_KEY", "")
    DEEPGRAM_TTS_MODEL: str = os.getenv("DEEPGRAM_TTS_MODEL", "aura-asteria-en")

    # --- Backends ---
    # True (default) = use local JSON-file mock backends, no Google OAuth needed.
    # False = use real Google Calendar / Gmail (requires credentials.json, see README).
    USE_MOCK_BACKEND: bool = _bool("USE_MOCK_BACKEND", default=True)

    GOOGLE_CREDENTIALS_PATH: str = os.getenv("GOOGLE_CREDENTIALS_PATH", "data/credentials.json")
    GOOGLE_TOKEN_PATH: str = os.getenv("GOOGLE_TOKEN_PATH", "data/token.json")

    # --- App behaviour ---
    USER_NAME: str = os.getenv("USER_NAME", "User")
    TIMEZONE: str = os.getenv("TIMEZONE", "Asia/Kolkata")
    NO_MEETINGS_BEFORE: str = os.getenv("NO_MEETINGS_BEFORE", "10:00")
    MEETING_BUFFER_MINUTES: int = int(os.getenv("MEETING_BUFFER_MINUTES", "10"))

    # --- Voice I/O ---
    VOICE_MODE: str = os.getenv("VOICE_MODE", "push_to_talk")  # push_to_talk | text
    SAMPLE_RATE: int = int(os.getenv("SAMPLE_RATE", "16000"))

    # --- Paths ---
    DATA_DIR: str = os.getenv("DATA_DIR", "data")
    LOG_DIR: str = os.getenv("LOG_DIR", "logs")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    @classmethod
    def validate(cls):
        """Fail fast with a clear message instead of a cryptic API error later."""
        missing = []
        if not cls.GROQ_API_KEY:
            missing.append("GROQ_API_KEY")
        if cls.VOICE_MODE == "push_to_talk" and not cls.DEEPGRAM_API_KEY:
            missing.append("DEEPGRAM_API_KEY")
        if missing:
            raise EnvironmentError(
                f"Missing required environment variables: {', '.join(missing)}. "
                f"Copy .env.example to .env and fill these in."
            )


config = Config()

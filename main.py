"""
Entry point for the voice executive assistant.

Modes (set VOICE_MODE in .env):
  - "text"          : type input, read responses in the terminal (fastest for dev/testing)
  - "push_to_talk"   : speak via mic, hear responses via speaker (Deepgram STT/TTS)
"""
import sys

from src.agent import Agent
from src.config import config
from src.logger import get_logger
from src.tools.reminder_tools import get_reminder_store

log = get_logger(__name__)


def run_text_mode(agent: Agent):
    print("=== Executive Assistant (text mode) ===")
    print("Type your request, or 'quit' to exit.\n")
    while True:
        try:
            user_text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break
        if user_text.lower() in ("quit", "exit"):
            break
        if not user_text:
            continue
        reply = agent.process(user_text)
        print(f"assistant> {reply}\n")


def run_voice_mode(agent: Agent):
    from src.stt import SpeechToText
    from src.tts import TextToSpeech

    stt = SpeechToText()
    tts = TextToSpeech()

    print("=== Executive Assistant (push-to-talk voice mode) ===")
    print("Ctrl+C to exit.\n")

    while True:
        try:
            wav_bytes = stt.record_push_to_talk()
            user_text = stt.transcribe(wav_bytes)
            if not user_text:
                print("(didn't catch that, try again)")
                continue
            print(f"you> {user_text}")
            reply = agent.process(user_text)
            print(f"assistant> {reply}")
            tts.speak(reply)
        except KeyboardInterrupt:
            print("\nExiting.")
            break


def main():
    log.info("Starting executive assistant")
    config.validate()

    agent = Agent()

    # Background reminder checker speaks/prints reminders as they come due.
    reminder_store = get_reminder_store()

    def on_reminder_fire(reminder: dict):
        message = f"Reminder: {reminder['message']}"
        print(f"\n🔔 {message}")
        if config.VOICE_MODE == "push_to_talk":
            from src.tts import TextToSpeech
            TextToSpeech().speak(message)

    reminder_store.set_fire_callback(on_reminder_fire)
    reminder_store.start_background_checker()

    if config.VOICE_MODE == "push_to_talk":
        run_voice_mode(agent)
    else:
        run_text_mode(agent)


if __name__ == "__main__":
    try:
        main()
    except EnvironmentError as e:
        print(f"Config error: {e}")
        sys.exit(1)

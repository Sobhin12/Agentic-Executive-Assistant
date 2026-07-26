"""
Text-to-speech via Deepgram Aura.

speak()      -> CLI/native mode: synthesize and play through local speakers.
synthesize() -> returns raw WAV bytes for the caller to handle playback
                itself (used by the FastAPI /speak endpoint, which the
                Streamlit UI and any future frontend call over HTTP).

Written against deepgram-sdk v7.x's typed client (DeepgramClient().speak.v1.audio).
"""
import io

import sounddevice as sd
import soundfile as sf
from deepgram import DeepgramClient

from src.config import config
from src.logger import get_logger

log = get_logger(__name__)


class TextToSpeech:
    def __init__(self):
        self.dg = DeepgramClient(api_key=config.DEEPGRAM_API_KEY)
        self.model = config.DEEPGRAM_TTS_MODEL

    def speak(self, text: str):
        """CLI/native mode: synthesize and play through local speakers."""
        if not text.strip():
            return
        log.info(f"Speaking: '{text}'")
        try:
            audio_bytes = self.synthesize(text)
            data, samplerate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
            sd.play(data, samplerate)
            sd.wait()
        except Exception:
            log.exception("Deepgram TTS failed — falling back to printing text only")
            print(f"[assistant]: {text}")

    def synthesize(self, text: str) -> bytes:
        """Returns WAV-encoded audio bytes — used both by speak() above and
        by the FastAPI /speak endpoint for browser playback."""
        try:
            chunks = self.dg.speak.v1.audio.generate(
                text=text,
                model=self.model,
                encoding="linear16",
                container="wav",
            )
            audio_bytes = b"".join(chunks)
            log.debug(f"Synthesized {len(audio_bytes)} bytes of audio")
            return audio_bytes
        except Exception:
            log.exception("Deepgram TTS synthesis failed")
            raise

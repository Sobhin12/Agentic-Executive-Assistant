"""
Speech-to-text via Deepgram, push-to-talk style (CLI mode):
  - press Enter to start recording
  - press Enter again to stop
  - the recorded clip is sent to Deepgram's pre-recorded transcription API

The FastAPI /transcribe endpoint reuses transcribe() directly with audio
bytes uploaded from the browser (Streamlit's st.audio_input), so this
class is shared between the CLI and the API server.

Written against deepgram-sdk v7.x's typed client (DeepgramClient().listen.v1.media).
"""
import io
import wave

import numpy as np
import sounddevice as sd
from deepgram import DeepgramClient

from src.config import config
from src.logger import get_logger

log = get_logger(__name__)


class SpeechToText:
    def __init__(self):
        self.dg = DeepgramClient(api_key=config.DEEPGRAM_API_KEY)
        self.sample_rate = config.SAMPLE_RATE

    def record_push_to_talk(self) -> bytes:
        """Blocks: press Enter to start, speak, press Enter to stop.
        Returns WAV-encoded audio bytes."""
        input("\n🎙️  Press Enter to start speaking...")
        log.info("Recording started")
        frames = []
        stream = sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="int16")
        stream.start()
        try:
            import threading
            stop_flag = threading.Event()

            def _wait_for_enter():
                input("🛑 Press Enter to stop...\n")
                stop_flag.set()

            t = threading.Thread(target=_wait_for_enter, daemon=True)
            t.start()

            while not stop_flag.is_set():
                data, _ = stream.read(1024)
                frames.append(data.copy())
        finally:
            stream.stop()
            stream.close()

        log.info(f"Recording stopped, {len(frames)} chunks captured")
        audio = np.concatenate(frames, axis=0)
        return self._to_wav_bytes(audio)

    def _to_wav_bytes(self, audio: np.ndarray) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # int16
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio.tobytes())
        return buf.getvalue()

    def transcribe(self, wav_bytes: bytes) -> str:
        """Accepts raw WAV bytes (from the mic recorder or an uploaded
        browser recording) and returns the transcript string."""
        try:
            response = self.dg.listen.v1.media.transcribe_file(
                request=wav_bytes,
                model="nova-2",
                smart_format=True,
                language="en",
            )
            transcript = response.results.channels[0].alternatives[0].transcript
            log.info(f"Transcribed: '{transcript}'")
            return transcript
        except Exception:
            log.exception("Deepgram transcription failed")
            return ""

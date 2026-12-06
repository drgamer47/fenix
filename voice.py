"""Local speech-to-text with Whisper (faster-whisper). Audio never leaves this PC.

The model downloads once on first use (base.en is about 140 MB) to the Hugging Face cache folder.
Set "whisper_model" in config.json: "tiny.en" (fastest), "base.en" (default), "small.en" (most accurate, slower).
"""
import logging
import threading
import time

import numpy as np

from fenix_tools import config

SAMPLE_RATE = 16000
_model = None
_lock = threading.Lock()
log = logging.getLogger("fenix.voice")


def get_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            name = config.load().get("whisper_model", "base.en")
            started = time.time()
            _model = WhisperModel(name, device="cpu", compute_type="int8")
            log.info("Whisper %s loaded in %.1fs", name, time.time() - started)
    return _model


def transcribe(pcm16: bytes) -> str:
    """16 kHz mono signed 16-bit PCM -> text."""
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size < SAMPLE_RATE * 0.3:  # under 0.3 s: nothing said
        return ""
    started = time.time()
    segments, _ = get_model().transcribe(
        audio, language="en", beam_size=1,
        vad_filter=True,  # skip silence, which also stops Whisper inventing words in quiet audio
        condition_on_previous_text=False,
        hotwords="Fenix",  # the assistant's name; otherwise it's often written "Phoenix"
    )
    text = " ".join(s.text.strip() for s in segments).strip()
    log.info("transcribed %.1fs of audio in %.1fs: %r", audio.size / SAMPLE_RATE, time.time() - started, text[:100])
    return text


def synthesize(text: str) -> bytes:
    """Text -> MP3 in Fenix's voice (Microsoft neural voice via the edge-tts library; sends the text to Microsoft)."""
    import asyncio

    import edge_tts

    async def run() -> bytes:
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, config.load().get("tts_voice", "en-GB-RyanNeural")).stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
        return bytes(audio)

    started = time.time()
    audio = asyncio.run(run())
    log.info("spoke %d chars in %.1fs", len(text), time.time() - started)
    return audio

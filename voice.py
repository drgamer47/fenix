"""Local speech-to-text with Whisper (faster-whisper). Audio never leaves this PC.

The model downloads once on first use (base.en is about 140 MB) to the Hugging Face cache folder.
Set "whisper_model" in config.json: "tiny.en" (fastest), "base.en" (default), "small.en" (most accurate, slower).
"""
import logging
import re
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


def _transcribe(pcm16: bytes) -> tuple[str, float, float]:
    """16 kHz mono signed 16-bit PCM -> (text, audio seconds, processing seconds)."""
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size < SAMPLE_RATE * 0.3:  # under 0.3 s: nothing said
        return "", 0.0, 0.0
    secs = audio.size / SAMPLE_RATE
    # A short silent lead-in: Whisper sometimes drops a first word (often the wake word) that starts instantly.
    audio = np.concatenate([np.zeros(int(SAMPLE_RATE * 0.5), dtype=np.float32), audio])
    started = time.time()
    segments, _ = get_model().transcribe(
        audio, language="en", beam_size=1,
        vad_filter=True,  # skip silence, which also stops Whisper inventing words in quiet audio
        condition_on_previous_text=False,
        hotwords="Fenix, Captain",  # the names Fenix answers to; otherwise "Fenix" is often written "Phoenix"
    )
    text = " ".join(s.text.strip() for s in segments).strip()
    return text, secs, time.time() - started


def transcribe(pcm16: bytes) -> str:
    """Push-to-talk: everything said is meant for Fenix."""
    text, secs, took = _transcribe(pcm16)
    log.info("transcribed %.1fs of audio in %.1fs: %r", secs, took, text[:100])
    return text


# The names Fenix answers to, including common ways Whisper spells them.
WAKE = re.compile(r"\b(fenix|phoenix|phenix|fennix|finix|captain|capt)\b\.?", re.IGNORECASE)
# Filler around a bare wake word ("Hey Fenix.", "Okay, Captain?") that leaves nothing to answer.
FILLER = re.compile(r"^(hey|hi|hello|ok|okay|yo|um|uh|so|and|excuse me|you there|are you there|wake up)$", re.IGNORECASE)


# Phrases Whisper invents from noise or breathing; never treat these as a follow-up question.
NOISE = re.compile(r"^(thank you|thanks|thanks for watching|you|bye|okay|ok|um|uh|hmm|mm|yeah|so|oh|ah)$", re.IGNORECASE)
# "Fenix, stop" while Fenix is talking.
STOP = re.compile(r"\b(stop|quiet|shut up|enough|cancel|never ?mind|hush|silence|be quiet|that's all)\b", re.IGNORECASE)
# Without his name, only a few words that are plainly an interruption count; longer speech may be his own voice
# coming back through the speakers, or other people talking.
CUT_IN = re.compile(r"^((hey|ok|okay|alright) )?((stop|wait|quiet|pause|enough|hush|shut up|be quiet|hold on|never ?mind)"
                    r"( (it|there|talking|please|a second|a sec))? ?)+$", re.IGNORECASE)


def listen(pcm16: bytes, mode: str = "wake") -> dict:
    """Always-on listening: transcribe a stretch of speech and report whether it was addressed to Fenix.

    mode "wake":     only speech containing "Fenix"/"Captain" counts.
    mode "followup": just after Fenix answered, any real speech counts (no name needed).
    mode "barge":    talking over Fenix. "stop", "wait"... alone, or his name with a stop word -> {"stop": True};
                     any other real speech is the next request ("named" if it has his name in it).
    Returns {"wake": False} for anything else; that speech is discarded and its words never logged.
    {"wake": True, "text": ...} with text "" means only the name was said (so wait for the question).
    """
    text, secs, took = _transcribe(pcm16)
    bare = re.sub(r"[^\w' ]+", " ", text).strip()
    if mode == "barge":
        words = " ".join(bare.split())
        if text and (CUT_IN.match(words) or (WAKE.search(text) and STOP.search(text))):
            log.info("interrupted by voice (%.1fs)", took)
            return {"wake": False, "stop": True}
        if not bare or NOISE.match(bare):
            return {"wake": False}
        named = WAKE.search(text) is not None
        rest = " ".join(re.sub(r"[^\w']+", " ", WAKE.sub(" ", text)).split())
        only_name = named and (not rest or FILLER.match(rest) is not None)
        log.info("talked over (%.1fs of speech, %.1fs to check)", secs, took)  # words not logged: may be echo
        return {"wake": True, "text": "" if only_name else text, "named": named}
    if mode == "followup" and bare and not NOISE.match(bare) and not WAKE.search(text):
        log.info("follow-up in %.1fs of speech (%.1fs): %r", secs, took, text[:100])
        return {"wake": True, "text": text}
    if not text or not WAKE.search(text):
        log.info("heard %.1fs of speech (not for Fenix), %.1fs to check", secs, took)
        return {"wake": False}
    rest = WAKE.sub(" ", text)
    rest = re.sub(r"[^\w']+", " ", rest).strip()
    only_name = not rest or FILLER.match(rest) is not None
    log.info("wake word in %.1fs of speech (%.1fs): %r", secs, took, text[:100])
    return {"wake": True, "text": "" if only_name else text}


def synthesize(text: str) -> bytes:
    """Text -> MP3 in Fenix's voice (Microsoft neural voice via the edge-tts library; sends the text to Microsoft)."""
    import asyncio

    import edge_tts

    async def run() -> bytes:
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, config.load().get("tts_voice", "en-GB-RyanNeural"),
                                               rate=config.load().get("tts_rate", "+12%")).stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
        return bytes(audio)

    started = time.time()
    audio = asyncio.run(run())
    log.info("spoke %d chars in %.1fs", len(text), time.time() - started)
    return audio

"""Local speech-to-text with faster-whisper, if installed. Audio never leaves the machine.

Installed 2026-10-30: faster-whisper 1.2.1; model Systran/faster-whisper-base.en (145 MB) in the
Hugging Face cache. The model loads from that cache only (no network); set VOICE_STT_ALLOW_DOWNLOAD=1
to let it fetch a model that is not cached yet (e.g. after changing VOICE_STT_MODEL).
"""
import io
import os
import time
import wave

MODEL_NAME = os.environ.get("VOICE_STT_MODEL", "base.en")
ALLOW_DOWNLOAD = os.environ.get("VOICE_STT_ALLOW_DOWNLOAD") == "1"
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
# Biases recognition towards the words commands use.
VOCAB = ("Temenos Visualizer form. Add a label, text box, dropdown, button, calendar, image, flex, row, section, "
         "segment, component, placeholder. Move, delete, rename, undo, save, horizontal, vertical, percent, dp.")
_model = None


def available():
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _samples(wav_bytes):
    """PCM WAV bytes -> float32 mono samples at 16 kHz.

    Decoded here instead of by faster-whisper, whose decoder (PyAV) call breaks on av 19."""
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"expected 16-bit PCM WAV, got {8 * width}-bit")
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != 16000:
        n = int(len(audio) * 16000 / rate)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def transcribe(wav_bytes):
    """WAV bytes (16-bit PCM; the browser sends 16 kHz mono) -> (text, milliseconds)."""
    global _model
    from faster_whisper import WhisperModel
    if _model is None:
        _model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8", local_files_only=not ALLOW_DOWNLOAD)
    t0 = time.time()
    segments, _info = _model.transcribe(_samples(wav_bytes), language="en", beam_size=1, vad_filter=True,
                                        initial_prompt=VOCAB)
    text = " ".join(s.text.strip() for s in segments).strip()
    return text, round((time.time() - t0) * 1000)

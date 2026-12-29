"""Small audio helpers for the local models (standard library + NumPy only).

The local speech models expect 16 kHz mono float samples; the browser microphone gives a WAV file
at 44.1 or 48 kHz. The local voice model returns float samples that must become a WAV file again.
"""
import io
import wave

import numpy as np

TARGET_RATE = 16_000


class AudioError(ValueError):
    pass


def wav_to_mono16k(data):
    """WAV bytes -> float32 samples in [-1, 1], mono, 16 kHz."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as exc:
        raise AudioError("Local models need a PCM WAV file (the microphone recording is one)") from exc
    if width == 1:
        x = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        x = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768
    elif width == 4:
        x = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648
    else:
        raise AudioError(f"Unsupported sample width: {width} bytes")
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    return resample(x, rate, TARGET_RATE)


def resample(x, rate_in, rate_out):
    """Linear interpolation: enough for speech recognition, and needs no extra library."""
    if rate_in == rate_out or len(x) == 0:
        return x.astype(np.float32)
    duration = len(x) / rate_in
    n_out = int(round(duration * rate_out))
    t_in = np.arange(len(x)) / rate_in
    t_out = np.arange(n_out) / rate_out
    return np.interp(t_out, t_in, x).astype(np.float32)


def float_to_wav(samples, rate):
    """float samples in [-1, 1] -> 16-bit PCM WAV bytes."""
    x = np.clip(np.asarray(samples, dtype=np.float32).ravel(), -1, 1)
    pcm = (x * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(pcm)
    return buf.getvalue()

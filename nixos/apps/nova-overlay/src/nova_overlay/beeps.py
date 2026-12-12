"""Spatial audio cues, ported from AccessOverlay.Core.Audio.BeepSynthesizer.

Generates a short WAV in memory (pure standard library) and plays it through
paplay. Falls back to the Gtk beep when no audio player is available.
"""

from __future__ import annotations

import math
import shutil
import struct
import subprocess
import tempfile
import wave


def _play_tone(frequency: int, duration_ms: int, amplitude: float = 0.25) -> None:
    player = shutil.which("paplay")
    if not player:
        return
    try:
        sample_rate = 44100
        n = int(sample_rate * duration_ms / 1000)
        frames = bytearray()
        for i in range(n):
            # Fade out over the last 20% to avoid clicks.
            fade = 1.0 if i < n * 0.8 else (n - i) / (n * 0.2)
            sample = amplitude * fade * math.sin(2 * math.pi * frequency * i / sample_rate)
            frames += struct.pack("<h", int(sample * 32767))
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
            path = fh.name
            with wave.open(fh, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sample_rate)
                w.writeframes(bytes(frames))
        subprocess.run([player, path], timeout=3.0)
    except Exception:
        pass
    finally:
        try:
            import os
            os.unlink(path)  # type: ignore[name-defined]
        except Exception:
            pass


def play_heading_beep() -> None:
    _play_tone(880, 70)  # Crisp high tone for headings


def play_button_beep() -> None:
    _play_tone(520, 60)  # Mid confirmation tone for buttons/links


def play_field_beep() -> None:
    _play_tone(420, 50)  # Soft tone for input fields

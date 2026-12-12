"""Routes readable text to the best available speech output.

Ported from AccessOverlay.Core.Speech.SpeechRouter. On Linux the router
prefers Linda through linda-speak (Nova OS), then Speech Dispatcher (spd-say),
then espeak-ng directly. Linda speaks in its own voice and rate, so the rate and
volume settings only apply to spd-say and espeak-ng.
All subprocess calls are time-limited so speech can never block the overlay.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Callable, Optional

_SUBPROCESS_TIMEOUT = 8.0
_RATE_SCALE = 5.0  # spd-say rate is -100..100; our UI range is -10..10


class SpeechRouter:
    def __init__(self, speak_cmd: Optional[str] = None) -> None:
        self._speak_cmd = speak_cmd
        self.current_output = "None"
        self.output_changed: list[Callable[[str], None]] = []
        self._rate = 0
        self._volume = 100

    @property
    def rate(self) -> int:
        return self._rate

    @rate.setter
    def rate(self, value: int) -> None:
        self._rate = max(-10, min(10, value))

    @property
    def volume(self) -> int:
        return self._volume

    @volume.setter
    def volume(self, value: int) -> None:
        self._volume = max(0, min(100, value))

    def _linda(self) -> Optional[str]:
        if self._speak_cmd not in (None, "linda-speak"):
            return None
        return shutil.which("linda-speak")

    def refresh_status(self) -> None:
        if self._linda():
            self._set_output("Linda")
            return
        self._set_output("Speech Dispatcher" if shutil.which(self._speak_cmd or "spd-say") else "None")

    def speak(self, text: str, interrupt: bool = True) -> None:
        if not text or not text.strip():
            return
        linda = self._linda()
        if linda:
            try:
                if interrupt:
                    self.cancel()
                subprocess.run([linda, "--", text], timeout=_SUBPROCESS_TIMEOUT)
                self._set_output("Linda")
                return
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
        executable = shutil.which(self._speak_cmd or "spd-say")
        if executable:
            try:
                if interrupt:
                    self.cancel()
                args = [executable, "-r", str(int(self._rate * _RATE_SCALE))]
                if self._volume < 100:
                    args += ["-i", str(int(self._volume * 100 / 100))]
                args += [text]
                subprocess.run(args, timeout=_SUBPROCESS_TIMEOUT)
                self._set_output("Speech Dispatcher")
                return
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
        if shutil.which("espeak-ng"):
            try:
                subprocess.run(
                    ["espeak-ng", "-s", str(175 + self._rate * 5), text],
                    timeout=_SUBPROCESS_TIMEOUT,
                )
                self._set_output("espeak-ng")
                return
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
        print(f"[speech fallback] {text}", file=sys.stderr)
        self._set_output("None")

    def cancel(self) -> None:
        linda = self._linda()
        if linda:
            try:
                subprocess.run([linda, "--stop"], timeout=_SUBPROCESS_TIMEOUT / 2)
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
            return
        executable = shutil.which(self._speak_cmd or "spd-say")
        if executable:
            try:
                subprocess.run([executable, "-C"], timeout=_SUBPROCESS_TIMEOUT / 2)
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

    def _set_output(self, name: str) -> None:
        if self.current_output == name:
            return
        self.current_output = name
        for cb in self.output_changed:
            try:
                cb(name)
            except Exception:
                pass

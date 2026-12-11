"""Speech router tests with a fake spd-say on PATH."""

import os

import pytest

from goon_overlay.speech import SpeechRouter

FAKE_SPD = """#!/usr/bin/env python3
import os, sys
log = os.environ.get("FAKE_SPD_LOG", "")
if log:
    with open(log, "a") as fh:
        fh.write("FAKE_SPD_CALLED " + " ".join(sys.argv[1:]) + "\\n")
"""


@pytest.fixture()
def fake_say(tmp_path):
    log_path = tmp_path / "spd.log"
    if os.name == "nt":
        exe = tmp_path / "spd-say.cmd"
        exe.write_text('@echo off\r\necho FAKE_SPD_CALLED %*>> "%FAKE_SPD_LOG%"\r\n')
    else:
        exe = tmp_path / "spd-say"
        exe.write_text(FAKE_SPD)
        exe.chmod(0o755)
    old_path = os.environ.get("PATH", "")
    old_log = os.environ.get("FAKE_SPD_LOG", "")
    os.environ["PATH"] = f"{tmp_path}{os.pathsep}{old_path}"
    os.environ["FAKE_SPD_LOG"] = str(log_path)
    yield log_path
    os.environ["PATH"] = old_path
    if old_log:
        os.environ["FAKE_SPD_LOG"] = old_log
    else:
        os.environ.pop("FAKE_SPD_LOG", None)


def _calls(log_path) -> list[str]:
    if not log_path.exists():
        return []
    # cmd.exe %* quotes args containing spaces on Windows; strip the quotes.
    return [line.strip().replace('"', "") for line in log_path.read_text().splitlines() if line.strip()]


def test_speak_uses_spd_say_when_available(fake_say):
    router = SpeechRouter(speak_cmd="spd-say")
    router.speak("hello world")
    # Interrupt mode cancels first, exactly like the Windows router.
    assert _calls(fake_say) == ["FAKE_SPD_CALLED -C", "FAKE_SPD_CALLED -r 0 hello world"]
    assert router.current_output == "Speech Dispatcher"


def test_speak_no_interrupt_skips_cancel(fake_say):
    router = SpeechRouter(speak_cmd="spd-say")
    router.speak("hello world", interrupt=False)
    assert _calls(fake_say) == ["FAKE_SPD_CALLED -r 0 hello world"]


def test_rate_maps_to_spd_range(fake_say):
    router = SpeechRouter(speak_cmd="spd-say")
    router.rate = 10
    router.speak("fast")
    router.rate = -10
    router.speak("slow")
    calls = _calls(fake_say)
    assert "-r 50 fast" in calls[1]
    assert "-r -50 slow" in calls[-1]


def test_rate_clamped():
    router = SpeechRouter()
    router.rate = 99
    assert router.rate == 10
    router.rate = -99
    assert router.rate == -10


def test_blank_text_not_spoken(fake_say):
    router = SpeechRouter(speak_cmd="spd-say")
    router.speak("   ")
    assert _calls(fake_say) == []


def test_cancel_sends_stop_flag(fake_say):
    router = SpeechRouter(speak_cmd="spd-say")
    router.cancel()
    assert _calls(fake_say) == ["FAKE_SPD_CALLED -C"]


def test_output_changed_callback(fake_say):
    seen = []
    router = SpeechRouter(speak_cmd="spd-say")
    router.output_changed.append(seen.append)
    router.speak("hi")
    assert seen == ["Speech Dispatcher"]

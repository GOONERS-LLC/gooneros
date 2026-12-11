"""Screen reader announcements on Nova OS.

Nova's announcements go to Linda with linda-speak, which calls the speech service
Linda runs (the Linux stand-in for nvdaControllerClient64.dll): Linda queues them in
its own voice. Without Linda running, linda-speak uses speech-dispatcher.
"""

import subprocess


def make_borderless_accessible(tk_root):
    """Windows-only window style fix; nothing to do under MATE."""


def announce(text):
    """Speak text through speech-dispatcher without waiting."""
    if not text:
        return
    try:
        subprocess.Popen(["linda-speak", "--", str(text)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def cancel_speech():
    try:
        subprocess.Popen(["linda-speak", "--stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def announce_state(state, detail=""):
    """Announce a state change with a human-readable message."""
    messages = {
        "idle": "Nova ready",
        "listening": "Listening for your command",
        "listening_followup": "Listening for follow up",
        "thinking": "Processing your request",
        "speaking": "Nova speaking",
        "muted": "Microphone muted",
        "unmuted": "Microphone on",
        "error": "Error occurred",
        "apikey_needed": "Gemini API key needed. Open Settings to set it up.",
        "screen_on": "Screen sharing on. Nova can see your screen.",
        "screen_off": "Screen sharing off.",
    }
    msg = messages.get(state, state)
    if detail:
        msg = f"{msg}: {detail}"
    announce(msg)


def announce_error(error_text):
    """Announce an error to the screen reader."""
    announce(f"Error: {error_text}")


def announce_warning(warning_text):
    """Announce a warning to the screen reader."""
    announce(f"Warning: {warning_text}")


def announce_success(success_text):
    """Announce a success message to the screen reader."""
    announce(success_text)

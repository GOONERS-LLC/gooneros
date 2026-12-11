"""Actions that only exist on Nova OS: Linda, the Nova OS scripts and apps, radios, power modes,
settings panels, and a memory Nova keeps between conversations.

look_at_screen is declared here and answered by assistant/brain.py, which sends a screenshot to
Gemini with the question.
"""

import json
import os
import subprocess
from datetime import datetime

MEMORY_FILE = os.path.join(os.path.expanduser("~"), ".local", "share", "nova", "memory.json")
MAX_MEMORIES = 200


def _run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]} is not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]} took too long"


def _start(cmd):
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except FileNotFoundError:
        return False


# ── Memory ─────────────────────────────────────────────────────────────────

def load_memories():
    try:
        with open(MEMORY_FILE) as f:
            items = json.load(f)
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _save_memories(items):
    os.makedirs(os.path.dirname(MEMORY_FILE), exist_ok=True)
    tmp = MEMORY_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(items[-MAX_MEMORIES:], f, indent=1)
    os.replace(tmp, MEMORY_FILE)


def remember(fact):
    fact = " ".join(str(fact).split())
    if not fact:
        return "Nothing to remember."
    items = load_memories()
    if any(m["fact"].lower() == fact.lower() for m in items):
        return "I already know that."
    items.append({"fact": fact, "when": datetime.now().strftime("%Y-%m-%d")})
    _save_memories(items)
    return f"I'll remember that {fact}."


def forget(fact):
    q = str(fact).lower().strip()
    items = load_memories()
    keep = [m for m in items if q not in m["fact"].lower()]
    if len(keep) == len(items):
        return f"I don't have anything about '{fact}'."
    _save_memories(keep)
    return f"Forgot {len(items) - len(keep)} thing(s) about '{fact}'."


def list_memories():
    items = load_memories()
    if not items:
        return "I haven't been asked to remember anything yet."
    return "Things I remember: " + "; ".join(m["fact"] for m in items)


# ── Linda ──────────────────────────────────────────────────────────────────

def linda_control(action):
    action = str(action).lower()
    if action == "restart":
        return "Restarting Linda." if _start(["novaos-backup-reader"]) else "Couldn't restart Linda."
    if action == "stop_speech":
        _run(["linda-speak", "--stop"])
        return "Stopped speech."
    if action in ("on", "off", "toggle"):
        running = _run(["pgrep", "-u", str(os.getuid()), "-f", "linda"])[0] == 0
        if action == "toggle" or (action == "on") != running:
            _start(["screen-reader-toggle"])
            return "Turning Linda " + ("off." if running else "on.")
        return f"Linda is already {'on' if running else 'off'}."
    if action == "say":
        return "Use speak_through_linda with the text."
    return f"Unknown Linda action '{action}'. Use on, off, toggle, restart or stop_speech."


def speak_through_linda(text):
    _run(["linda-speak", "--", str(text)])
    return "Said it through Linda."


# ── Radios and network ─────────────────────────────────────────────────────

def set_wifi(on):
    code, out = _run(["nmcli", "radio", "wifi", "on" if on else "off"])
    return f"Wi-Fi {'on' if on else 'off'}." if code == 0 else f"Couldn't change Wi-Fi: {out}"


def connect_wifi(network_name):
    """Connect to a saved or open network; new secured networks need the password in Settings."""
    code, out = _run(["nmcli", "--wait", "20", "device", "wifi", "connect", network_name], timeout=30)
    if code == 0:
        return f"Connected to {network_name}."
    if "Secrets were required" in out or "password" in out.lower():
        _start(["nm-connection-editor"])
        return f"{network_name} needs a password. I've opened the network settings to enter it."
    return f"Couldn't connect to {network_name}: {out}"


def set_bluetooth(on):
    code, out = _run(["bluetoothctl", "power", "on" if on else "off"])
    return f"Bluetooth {'on' if on else 'off'}." if code == 0 else f"Couldn't change Bluetooth: {out}"


def list_bluetooth_devices():
    code, out = _run(["bluetoothctl", "devices"])
    names = [l.split(" ", 2)[2] for l in out.splitlines() if l.startswith("Device ") and l.count(" ") >= 2]
    return "Paired or known devices: " + ", ".join(names) if names else "No Bluetooth devices known."


def connect_bluetooth(device_name):
    code, out = _run(["bluetoothctl", "devices"])
    q = device_name.lower()
    for l in out.splitlines():
        parts = l.split(" ", 2)
        if len(parts) == 3 and q in parts[2].lower():
            code, res = _run(["bluetoothctl", "connect", parts[1]], timeout=30)
            return f"Connected to {parts[2]}." if code == 0 else f"Couldn't connect to {parts[2]}: {res}"
    _start(["blueman-manager"])
    return f"No known device called {device_name}. I've opened Bluetooth so you can pair it."


# ── Power and desktop switches ─────────────────────────────────────────────

def set_power_mode(mode):
    mode = {"saver": "power-saver", "battery": "power-saver", "power-saver": "power-saver",
            "balanced": "balanced", "normal": "balanced",
            "performance": "performance", "fast": "performance"}.get(str(mode).lower())
    if not mode:
        return "Say power saver, balanced or performance."
    code, out = _run(["powerprofilesctl", "set", mode])
    return f"Power mode set to {mode}." if code == 0 else f"Couldn't set power mode: {out}"


def get_power_mode():
    code, out = _run(["powerprofilesctl", "get"])
    return f"Power mode is {out}." if code == 0 else f"Couldn't read power mode: {out}"


_SCRIPTS = {
    "do_not_disturb": ("do-not-disturb", "Toggled do not disturb."),
    "touchpad": ("touchpad-toggle", "Toggled the touchpad."),
    "game_mode": ("game-mode", "Toggled game mode."),
    "camera": ("camera-toggle", "Toggled the camera."),
    "low_power": ("low-power-mode", "Toggled low power mode."),
    "dim_screen": ("dim-screen", "Toggled screen dimming."),
    "keyboard_backlight": ("kbd-backlight", "Toggled the keyboard backlight."),
}


def toggle_setting(setting):
    key = str(setting).lower().replace(" ", "_").replace("-", "_")
    if key not in _SCRIPTS:
        return "I can toggle: " + ", ".join(k.replace("_", " ") for k in _SCRIPTS) + "."
    cmd, done = _SCRIPTS[key]
    code, out = _run([cmd])
    return done if code == 0 else f"Couldn't toggle {setting}: {out}"


_PANELS = {
    "display": ["mate-display-properties"], "screen": ["mate-display-properties"],
    "sound": ["pavucontrol"], "audio": ["pavucontrol"],
    "network": ["nm-connection-editor"], "wifi": ["nm-connection-editor"],
    "bluetooth": ["blueman-manager"],
    "keyboard": ["mate-keyboard-properties"], "shortcuts": ["mate-keybinding-properties"],
    "mouse": ["mate-mouse-properties"], "touchpad": ["mate-mouse-properties"],
    "power": ["mate-power-preferences"], "appearance": ["mate-appearance-properties"],
    "accessibility": ["mate-at-properties"], "printers": ["system-config-printer"],
    "date": ["mate-time-admin"], "all": ["mate-control-center"], "settings": ["mate-control-center"],
}


def open_settings_panel(panel):
    cmd = _PANELS.get(str(panel).lower().strip())
    if not cmd:
        return "I can open: " + ", ".join(sorted(_PANELS)) + "."
    return f"Opened {panel} settings." if _start(cmd) else f"Couldn't open {panel} settings."


# ── Desktop awareness ──────────────────────────────────────────────────────

def get_active_window():
    code, wid = _run(["xdotool", "getactivewindow"])
    if code:
        return "No window has focus."
    _, name = _run(["xdotool", "getwindowname", wid])
    _, cls = _run(["xprop", "-id", wid, "WM_CLASS"])
    app = cls.split('"')[-2] if cls.count('"') >= 2 else "unknown app"
    return f"The focused window is '{name}' ({app})."


def read_selected_text():
    code, out = _run(["xclip", "-selection", "primary", "-o"])
    return f"Selected text: {out[:4000]}" if code == 0 and out else "No text is selected."


def take_screenshot_file():
    code, out = _run(["screenshot"])
    return "Screenshot taken and copied to the clipboard." if code == 0 else f"Screenshot failed: {out}"


def read_web_article(url=""):
    """Read the article in the browser (or at url) aloud with reading-mode."""
    return "Reading the article." if _start(["reading-mode"] + ([url] if url else [])) else "Couldn't start reading mode."


def play_on_spotify(query):
    from urllib.parse import quote
    _start(["xdg-open", f"spotify:search:{quote(query)}"])
    return f"Opened Spotify's search for {query}. Press Enter on the top result to play."


def gooner_search():
    return "Opened Nova Search." if _start(["gooner-search"]) else "Couldn't open search."


# ── Screen, sound tools, stream deck, the rest of Nova OS ──────────────────

def screen_off():
    """The screen goes dark now (the computer keeps running); any key or touch wakes it."""
    code, out = _run(["xset", "dpms", "force", "off"])
    return "Screen off. Press any key to wake it." if code == 0 else f"Couldn't turn the screen off: {out}"


def get_brightness():
    code, out = _run(["nova-brightness", "get"])
    return f"Brightness is {out} percent." if code == 0 else "Couldn't read the brightness."


def play_sound_clip(number=1):
    code, out = _run(["novaos-soundboard", "play", str(int(number))])
    return f"Playing clip {number}." if code == 0 else f"Couldn't play clip {number}: {out}"


def list_sound_clips():
    code, out = _run(["novaos-soundboard", "list"])
    if code != 0 or not out:
        return "No soundboard clips."
    names = [line.split("\t")[0] for line in out.splitlines() if line.strip()]
    return "Soundboard clips: " + "; ".join(f"{i}, {n}" for i, n in enumerate(names, 1))


def stop_sound_clips():
    _run(["novaos-soundboard", "stop"])
    return "Stopped the soundboard."


def set_voice_effect(effect):
    code, out = _run(["novaos-soundboard", "voice", effect])
    return f"Voice effect: {effect}." if code == 0 else f"Couldn't change the voice: {out}"


def set_noise_cancelling(level):
    code, out = _run(["novaos-soundboard", "noise", level])
    return f"Noise cancelling {level}." if code == 0 else f"Couldn't change noise cancelling: {out}"


_PATTERN_WORDS = {"tap": "tap", "press": "tap", "double": "double", "triple": "triple", "quad": "quad",
                  "four": "quad", "hold": "hold"}


def set_stream_deck_key(key, action, pattern="tap"):
    """Gives a laptop key a job on the stream deck: the action is in the user's own words and Nova
    carries it out when the key is used, or a soundboard clip number."""
    try:
        info = json.loads(_run(["novaos-streamdeck", "info"])[1] or "{}")
    except ValueError:
        info = {}
    rows = (info.get("decks") or [{}])[0].get("keys", [])
    want = key.strip().lower().replace("key", "").strip()
    code = next((r[0] for r in rows if r[1].lower() == want), None)
    if code is None:
        code = next((r[0] for r in rows if r[1].lower().startswith(want)), None)
    if code is None:
        return f"I couldn't find a key called {key}. Open Stream Deck and use Add a key by pressing it."
    pat = _PATTERN_WORDS.get(pattern.split()[0].lower(), "tap")
    words = action.strip()
    value = f"clip:{words.split()[-1]}" if words.lower().startswith(("clip", "soundboard clip")) and words.split()[-1].isdigit() \
        else f"nova:{words}"
    cmd = ["novaos-streamdeck", "set-key", str(code), value] if pat == "tap" else \
        ["novaos-streamdeck", "set-pattern", str(code), pat, value]
    rc, out = _run(cmd)
    return f"Done: {pat} on {key} now does: {words}." if rc == 0 else f"Couldn't set that key: {out}"


def open_stream_deck():
    return "Opened Stream Deck." if _start(["nova-streamdeck"]) else "Couldn't open Stream Deck."


def open_launchpad():
    return "Opened Launchpad." if _start(["nova-launchpad"]) else "Couldn't open Launchpad."


def show_goontionary():
    return "Here's one from the Goontionary." if _start(["novaos-goontionary", "--menu"]) else "Couldn't open the Goontionary."


def get_temperatures():
    """CPU temperature and the fan mode, from the kernel's sensors."""
    temps = []
    for zone in sorted(os.listdir("/sys/class/thermal")) if os.path.isdir("/sys/class/thermal") else []:
        try:
            kind = open(f"/sys/class/thermal/{zone}/type").read().strip()
            t = int(open(f"/sys/class/thermal/{zone}/temp").read()) / 1000
        except (OSError, ValueError):
            continue
        if kind in ("x86_pkg_temp", "acpitz", "TCPU") and t > 0:
            temps.append(f"{kind.replace('x86_pkg_temp', 'processor')} {t:.0f} degrees")
    try:
        profile = open("/sys/firmware/acpi/platform_profile").read().strip()
    except OSError:
        profile = "unknown"
    return ("; ".join(temps) or "No temperature sensors found") + f". Fan mode: {profile}."


def look_at_screen(question="What is on the screen?"):
    """Answered by Brain (it needs Gemini); here only so the registry has it."""
    return "Screen description is not available."


ACTIONS = {f.__name__: f for f in (
    remember, forget, list_memories, linda_control, speak_through_linda,
    set_wifi, connect_wifi, set_bluetooth, list_bluetooth_devices, connect_bluetooth,
    set_power_mode, get_power_mode, toggle_setting, open_settings_panel,
    get_active_window, read_selected_text, take_screenshot_file, read_web_article,
    play_on_spotify, gooner_search, look_at_screen,
    screen_off, get_brightness, play_sound_clip, list_sound_clips, stop_sound_clips, set_voice_effect,
    set_noise_cancelling, set_stream_deck_key, open_stream_deck, open_launchpad, show_goontionary,
    get_temperatures,
)}


def _s(name, desc, props=None, required=None):
    d = {"name": name, "description": desc, "parameters": {"type": "object", "properties": props or {}}}
    if required:
        d["parameters"]["required"] = required
    return d


def _str(desc):
    return {"type": "string", "description": desc}


TOOL_DECLARATIONS = [
    _s("remember", "Save a lasting fact about the user or their preferences, to use in later conversations. "
       "Use when the user says 'remember', or states a lasting preference.", {"fact": _str("The fact, in one sentence")}, ["fact"]),
    _s("forget", "Delete remembered facts that contain the given words.", {"fact": _str("Words in the fact to forget")}, ["fact"]),
    _s("list_memories", "Say everything Nova remembers about the user."),
    _s("linda_control", "Control Linda, the user's screen reader: turn it on or off, restart it when it is stuck or silent, or stop its speech.",
       {"action": {"type": "string", "enum": ["on", "off", "toggle", "restart", "stop_speech"]}}, ["action"]),
    _s("speak_through_linda", "Say text in Linda's voice, queued after what Linda is saying.", {"text": _str("Text to speak")}, ["text"]),
    _s("set_wifi", "Turn Wi-Fi on or off.", {"on": {"type": "boolean"}}, ["on"]),
    _s("connect_wifi", "Connect to a Wi-Fi network by name.", {"network_name": _str("The network's name (SSID)")}, ["network_name"]),
    _s("set_bluetooth", "Turn Bluetooth on or off.", {"on": {"type": "boolean"}}, ["on"]),
    _s("list_bluetooth_devices", "List known Bluetooth devices, such as headphones."),
    _s("connect_bluetooth", "Connect a known Bluetooth device, such as AirPods or headphones.",
       {"device_name": _str("Part of the device's name")}, ["device_name"]),
    _s("set_power_mode", "Set the laptop's power mode.",
       {"mode": {"type": "string", "enum": ["power-saver", "balanced", "performance"]}}, ["mode"]),
    _s("get_power_mode", "Say the current power mode."),
    _s("toggle_setting", "Turn a Nova OS switch on or off: do not disturb, touchpad, game mode, camera, low power, dim screen, keyboard backlight.",
       {"setting": {"type": "string", "enum": sorted(_SCRIPTS)}}, ["setting"]),
    _s("open_settings_panel", "Open a settings window: display, sound, network, bluetooth, keyboard, shortcuts, mouse, power, appearance, accessibility, printers, date, all.",
       {"panel": _str("Which settings")}, ["panel"]),
    _s("get_active_window", "Say which window and app has focus."),
    _s("read_selected_text", "Get the text the user has selected, to explain, summarise or translate it."),
    _s("take_screenshot_file", "Take a screenshot and copy it to the clipboard."),
    _s("read_web_article", "Read the web article in the browser aloud, without menus and adverts.",
       {"url": _str("Optional address; the browser's current page when empty")}),
    _s("play_on_spotify", "Search Spotify for a song, artist, album or playlist.", {"query": _str("What to play")}, ["query"]),
    _s("gooner_search", "Open Nova Search, Nova OS's search for apps, files and settings."),
    _s("look_at_screen", "Look at the user's screen once and answer a question about it, such as what an image shows, "
       "what a dialog says or where a button is. The user is blind, so describe clearly.",
       {"question": _str("What to find out from the screen")}, ["question"]),
    _s("screen_off", "Turn the screen off now; the computer keeps running and any key wakes it. "
       "Use for 'turn my screen off' or 'blank the screen'."),
    _s("get_brightness", "Say the screen brightness, 0 to 100."),
    _s("play_sound_clip", "Play a soundboard clip, into the speakers and the microphone.",
       {"number": {"type": "integer", "description": "Clip number, 1 is the first"}}, ["number"]),
    _s("list_sound_clips", "List the soundboard clips by number and name."),
    _s("stop_sound_clips", "Stop every soundboard clip."),
    _s("set_voice_effect", "Change the voice effect on what the user sends through the microphone.",
       {"effect": {"type": "string", "enum": ["normal", "deep", "demon", "chipmunk", "robot", "radio", "echo"]}}, ["effect"]),
    _s("set_noise_cancelling", "Set microphone noise cancelling.",
       {"level": {"type": "string", "enum": ["off", "light", "medium", "strong"]}}, ["level"]),
    _s("set_stream_deck_key", "Give a laptop key a job on the stream deck (used while an external keyboard is "
       "plugged in): a tap, double tap, triple tap, four taps or press and hold of that key then does the action.",
       {"key": _str("The key's name, such as F5, Q, Left Control, 1, Space"),
        "action": _str("What it should do, in the user's words, or 'clip N' for a soundboard clip"),
        "pattern": {"type": "string", "enum": ["tap", "double", "triple", "quad", "hold"]}}, ["key", "action"]),
    _s("open_stream_deck", "Open the Stream Deck app to set up keys."),
    _s("open_launchpad", "Open Launchpad, every app on one screen."),
    _s("show_goontionary", "Show an entry from the user's Goontionary."),
    _s("get_temperatures", "Say how hot the processor is and which fan mode is on."),
]

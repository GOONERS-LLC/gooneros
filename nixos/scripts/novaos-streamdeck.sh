#!/usr/bin/env bash
# Stream deck mode and trackpad gestures.
#
# When an external keyboard or mouse is plugged in (USB or Bluetooth), the laptop's own keyboard
# (the "AT Translated Set 2 keyboard") stops typing and its keys run actions instead: soundboard
# clips, Spotify tracks, media keys, apps, Linda commands. Unplugging the last external device
# gives the keyboard back. The trackpad then does gestures too: Linda's (next and previous object,
# activate, read all, stop speech, as NVDA's touch gestures) and the desktop's (overview, switch
# app, volume). Linda says "Stream deck on" and "Stream deck off". Hold Escape for 2 seconds on any
# keyboard to turn it off or on by hand.
#
# How it shares the keyboard with Linda: linda-keyd grabs every real keyboard while Linda runs.
# To take the laptop keyboard this service revokes linda-keyd's handle on that one device
# (pidfd_getfd + EVIOCREVOKE), which linda-keyd reads as the keyboard going away, and grabs it
# itself; linda-keyd finds it again on its next scan, sees it is busy and retries every 2 seconds,
# so it takes the keyboard back by itself when the stream deck lets go. Keys left to the desktop
# (Escape, F1 to F12, Shift, the Windows key, the Copilot key) go out through this service's own
# virtual keyboard. Nothing is touched while the sign-in screen (GDM) is in front.
#
#   novaos-streamdeck run              the service (novaos-streamdeck.service, as root)
#   novaos-streamdeck info             JSON for Nova Settings: actions, keys, gestures, state
#   novaos-streamdeck set-key CODE ACTION [PAD] | unset-key CODE [PAD] | set-gesture GESTURE ACTION
#   novaos-streamdeck set-pattern CODE PATTERN ACTION [PAD]   PATTERN: double, triple, quad or hold;
#       one key then does up to five things: a tap (set-key), two, three or four quick taps, and a hold.
#       ACTION none clears that pattern.
#       ACTION: a built-in one (info lists them) or cmd:, app:, open:, type:, keys:, say:, linda:,
#       clip:, track: with a value (see CUSTOM below). Any key code works, from any keyboard.
#   novaos-streamdeck learn [SECONDS]  the next key pressed on a held keyboard, as JSON (for Settings)
#   novaos-streamdeck pad NAME on|off  a keyboard (a macro pad, a numpad) that is a stream deck always
#   novaos-streamdeck set OPTION VALUE  enabled on|off, trackpad deck|always|off,
#                                          trigger typed|keyboard|any|mouse, announce on|off
#   novaos-streamdeck toggle           off now, or on again (also Ctrl+Alt+Escape on any keyboard)
#   novaos-streamdeck ignore NAME on|off  a USB or Bluetooth device that never turns it on
#   novaos-streamdeck reset            the default layout again
#   novaos-streamdeck devices          what counts as external, the laptop keyboard, the trackpad
#   novaos-streamdeck layout           the current layout, as text
# Settings live in ~/.config/novaos/streamdeck.json (only what differs from the defaults).
exec python3 -u - "$@" <<'PY'
import ctypes, errno, fcntl, json, os, pwd, select, socket, struct, subprocess, sys, threading, time

CONF_NAME = ".config/novaos/streamdeck.json"
STATE_DIR = "/run/novaos-streamdeck"
TEST = os.environ.get("NOVAOS_STREAMDECK_TEST") == "1"   # accept uinput test devices (WSL tests)
INTERNAL_KEYBOARD = "AT Translated Set 2 keyboard"
HOLD_TOGGLE = 2.0        # seconds Escape is held to turn the stream deck off or on
TAP_GAP = 0.32           # seconds: a key's next tap within this counts towards double, triple, quad
HOLD_TIME = 0.55         # seconds held down to count as a hold
PATTERNS = ("double", "triple", "quad", "hold")
DOUBLE_TAP = 0.3
TAP_MOVE_MM, SWIPE_MM, TAP_TIME = 4.0, 9.0, 0.35

# --- what keys and gestures can do ---------------------------------------------------------------
SPOTIFY = {1: "2LxAeJ9KUj1GRS9oeHgQ3i", 2: "7556LMF1GR5QawF5PHLjI7", 3: "1RzoeeRcPa63IPbe0m3fH9",
           5: "2oBd6KgXMeh0alqHHli0J4", 6: "4WJr8tNR67GVpKKzJjF6bx", 7: "3Q3YJGjUX0TPplc1ycHNqA"}
QA = "quick-actions"
SB = "novaos-soundboard"
# id: (label, kind, argument, flags). Kinds: run (a command in the desktop session), linda (a Linda
# command), keys (keys typed on the virtual keyboard), pass (the key itself), none.
# Flags: r = repeats while held, s = said when it runs (apps, which take a while to open).
ACTIONS = {"none": ("Nothing", "none", None, ""), "pass": ("Normal key", "pass", None, "")}
for n in range(1, 10):
    ACTIONS[f"clip-{n}"] = (f"Soundboard clip {n}", "run", [SB, "play", str(n)], "")
ACTIONS["clips-stop"] = ("Stop soundboard", "run", [SB, "stop"], "")
ACTIONS["voice-next"] = ("Next voice effect", "run", [SB, "voice", "next"], "")
ACTIONS["voice-previous"] = ("Previous voice effect", "run", [SB, "voice", "previous"], "")
ACTIONS["voice-normal"] = ("Normal voice", "run", [SB, "voice", "normal"], "")
ACTIONS["noise-strong"] = ("Noise cancelling strong", "run", [SB, "noise", "strong"], "")
ACTIONS["noise-off"] = ("Noise cancelling off", "run", [SB, "noise", "off"], "")
ACTIONS["sb-mic-mute"] = ("Mute what I send", "run", [SB, "mic-mute", "toggle"], "")
for n, track in SPOTIFY.items():
    ACTIONS[f"track-{n}"] = (f"Spotify track {n}", "run", [QA, "track", track], "")
ACTIONS.update({
    "play-pause": ("Play or pause", "run", [QA, "play-pause"], ""),
    "next": ("Next track", "run", [QA, "next"], ""),
    "previous": ("Previous track", "run", [QA, "previous"], ""),
    "mic": ("Microphone mute", "run", [QA, "mic"], ""),
    "mute": ("Mute sound", "run", ["volume-mute"], ""),
    "volume-down": ("Volume down", "run", [QA, "volume-down"], "r"),
    "volume-up": ("Volume up", "run", [QA, "volume-up"], "r"),
    "brightness-down": ("Brightness down", "run", [QA, "brightness-down"], "r"),
    "brightness-up": ("Brightness up", "run", [QA, "brightness-up"], "r"),
    "screenshot": ("Screenshot", "run", [QA, "screenshot"], ""),
    "linda-next": ("Linda next object", "linda", "next", "r"),
    "linda-previous": ("Linda previous object", "linda", "previous", "r"),
    "linda-activate": ("Linda activate", "linda", "activate", ""),
    "linda-current": ("Linda read current object", "linda", "current", ""),
    "linda-parent": ("Linda out of group", "linda", "parent", ""),
    "linda-child": ("Linda into group", "linda", "child", ""),
    "linda-focus": ("Linda read focus", "linda", "reportfocus", ""),
    "linda-sayall": ("Linda read all", "linda", "sayall", ""),
    "linda-stop": ("Linda stop speech", "linda", "stop", ""),
    "linda-title": ("Linda read window title", "linda", "title", ""),
    "linda-time": ("Linda say time", "linda", "time", ""),
    "overview": ("Nova Search", "keys", [125], ""),
    "show-desktop": ("Show desktop", "keys", [29, 56, 32], ""),
    "switch-app": ("Switch app", "keys", [56, 15], ""),
    "switch-app-back": ("Switch app backwards", "keys", [56, 42, 15], ""),
    "close-window": ("Close window", "keys", [56, 62], ""),
    "right-click": ("Right-click menu", "keys", [127], ""),
    "app-spotify": ("Spotify", "run", [QA, "spotify"], "s"),
    "app-soundboard": ("Soundboard", "run", ["nova-soundboard"], "s"),
    "app-audio-centre": ("Audio Centre", "run", ["nova-audio"], "s"),
    "app-files": ("Files", "run", ["caja", "--browser"], "s"),
    "app-nova-drop": ("Nova Drop", "run", ["nova-drop"], "s"),
    "app-nova": ("Nova", "run", ["nova", "--talk"], "s"),
    "app-text-editor": ("Text editor", "run", ["pluma"], "s"),
    "app-settings": ("Settings", "run", ["nova-settings"], "s"),
    "app-browser": ("Browser", "run", [QA, "chrome"], "s"),
    "app-terminal": ("Terminal", "run", ["mate-terminal"], "s"),
})

# Every key's name, by its Linux key code, so any key of any keyboard (a numpad, media keys, F13
# to F24, a macro pad's extra keys) can be named and set.
KEY_NAMES = {1: "Escape", 14: "Backspace", 15: "Tab", 28: "Enter", 29: "Left Control", 41: "Backtick",
             42: "Left Shift", 43: "Hash", 54: "Right Shift", 55: "Numpad star", 56: "Left Alt", 57: "Space",
             58: "Caps Lock", 69: "Num Lock", 70: "Scroll Lock", 74: "Numpad minus", 78: "Numpad plus",
             83: "Numpad full stop", 86: "Backslash", 96: "Numpad Enter", 97: "Right Control", 98: "Numpad slash",
             99: "Print Screen", 100: "Right Alt", 102: "Home", 103: "Up arrow", 104: "Page Up",
             105: "Left arrow", 106: "Right arrow", 107: "End", 108: "Down arrow", 109: "Page Down",
             110: "Insert", 111: "Delete", 113: "Mute", 114: "Volume down", 115: "Volume up", 116: "Power",
             117: "Numpad equals", 119: "Pause", 120: "Scale", 121: "Numpad comma", 125: "Windows key",
             126: "Right Windows key", 127: "Menu key", 128: "Stop", 133: "Copy", 135: "Paste", 137: "Cut",
             138: "Help", 139: "Menu", 140: "Calculator", 142: "Sleep", 143: "Wake up", 148: "Programme 1",
             149: "Programme 2", 150: "Web", 152: "Screen lock", 155: "Mail", 156: "Bookmarks", 157: "Computer",
             158: "Back", 159: "Forward", 161: "Eject", 163: "Next track key", 164: "Play or pause key",
             165: "Previous track key", 166: "Stop key", 167: "Record", 168: "Rewind", 171: "Config",
             172: "Home page", 173: "Refresh", 176: "Edit", 177: "Scroll up", 178: "Scroll down",
             200: "Play", 201: "Pause key", 207: "Play key", 208: "Fast forward", 210: "Print", 212: "Camera",
             217: "Search", 224: "Brightness down key", 225: "Brightness up key", 226: "Media",
             227: "Switch video mode", 228: "Keyboard light toggle", 229: "Keyboard light down",
             230: "Keyboard light up", 238: "Wireless", 240: "Unknown key", 248: "Microphone mute key",
             0x1d0: "Fn", 0x247: "Assistant key", 0x249: "Emoji picker", 0x24a: "Dictate"}
KEY_NAMES.update({1 + n: str(n % 10) for n in range(1, 11)})
KEY_NAMES.update({12: "Minus", 13: "Equals", 26: "Left bracket", 27: "Right bracket", 39: "Semicolon",
                  40: "Apostrophe", 51: "Comma", 52: "Full stop", 53: "Slash"})
KEY_NAMES.update({16 + i: c for i, c in enumerate("QWERTYUIOP")})
KEY_NAMES.update({30 + i: c for i, c in enumerate("ASDFGHJKL")})
KEY_NAMES.update({44 + i: c for i, c in enumerate("ZXCVBNM")})
KEY_NAMES.update({58 + n: f"F{n}" for n in range(1, 11)})
KEY_NAMES.update({87: "F11", 88: "F12"})
KEY_NAMES.update({183 + n: f"F{13 + n}" for n in range(12)})
KEY_NAMES.update({c: f"Numpad {n}" for c, n in ((71, 7), (72, 8), (73, 9), (75, 4), (76, 5), (77, 6),
                                                 (79, 1), (80, 2), (81, 3), (82, 0))})
for _n in range(32):
    KEY_NAMES.setdefault(0x2c0 + _n, f"Macro key {_n + 1}")         # KEY_MACRO1 and on


def key_name(code):
    return KEY_NAMES.get(code, f"Key {code}")


# The laptop keys Settings lists, in keyboard order. Any other key is added there by pressing it.
KEYS = [(c, key_name(c)) for c in
        [1] + list(range(59, 69)) + [87, 88, 41] + list(range(2, 16)) + list(range(16, 29)) + [58] +
        list(range(30, 41)) + [43, 42, 86] + list(range(44, 55)) + [29, 125, 56, 57, 100, 127, 97, 110, 111,
        102, 107, 104, 109, 103, 108, 105, 106, 99]]
DEFAULT_KEYS = {
    **{1 + n: f"clip-{n}" for n in range(1, 10)}, 11: "clips-stop", 12: "volume-down", 13: "volume-up",
    14: "clips-stop",
    16: "track-1", 17: "track-2", 18: "track-3", 19: "track-5", 20: "track-6", 21: "track-7",
    22: "previous", 23: "play-pause", 24: "next", 25: "mic",
    30: "app-spotify", 31: "app-soundboard", 32: "app-audio-centre", 33: "app-files", 34: "app-nova-drop",
    35: "app-nova", 36: "app-text-editor", 37: "app-settings", 38: "app-browser",
    44: "mute", 45: "volume-down", 46: "volume-up", 47: "brightness-down", 48: "brightness-up",
    49: "linda-time", 50: "linda-title", 51: "linda-previous", 52: "linda-next", 53: "linda-sayall",
    105: "linda-previous", 106: "linda-next", 103: "linda-parent", 108: "linda-child", 28: "linda-activate",
    57: "play-pause", 15: "switch-app", 29: "linda-stop", 97: "linda-stop", 127: "right-click",
    1: "pass", 42: "pass", 54: "pass", 125: "pass",
    41: "voice-next", 43: "sb-mic-mute",
}
# A macro pad (a keyboard set to be a stream deck all the time) starts with its numbers on the clips.
DEFAULT_PAD_KEYS = {**{1 + n: f"clip-{n}" for n in range(1, 10)}, 11: "clips-stop",
                    **{c: f"clip-{n}" for c, n in ((79, 1), (80, 2), (81, 3), (75, 4), (76, 5), (77, 6),
                                                   (71, 7), (72, 8), (73, 9))}, 82: "clips-stop"}
# Keys that type (letters, digits, punctuation, Space, Enter, the numpad...) do nothing unless given an
# action; every other key (function keys, media keys, the Copilot key) keeps working as normal.
TYPING = set(range(2, 15)) | set(range(15, 29)) | set(range(30, 42)) | set(range(43, 54)) | \
    set(range(71, 84)) | {55, 57, 86, 58, 56, 100, 29, 97, 96, 98, 117, 121}

FINGERS = {1: "1 finger", 2: "2 fingers", 3: "3 fingers", 4: "4 fingers"}
MOTIONS = [("tap", "tap"), ("double-tap", "double tap"), ("swipe-left", "swipe left"),
           ("swipe-right", "swipe right"), ("swipe-up", "swipe up"), ("swipe-down", "swipe down")]
GESTURES = [(f"{f}-{m}", f"{FINGERS[f]} {t}") for f in (1, 2, 3, 4) for m, t in MOTIONS]
DEFAULT_GESTURES = {
    "1-swipe-right": "linda-next", "1-swipe-left": "linda-previous", "1-tap": "linda-current",
    "1-double-tap": "linda-activate", "1-swipe-up": "linda-parent", "1-swipe-down": "linda-child",
    "2-tap": "linda-stop", "2-double-tap": "play-pause", "2-swipe-down": "linda-sayall",
    "2-swipe-up": "linda-title", "2-swipe-left": "previous", "2-swipe-right": "next",
    "3-swipe-up": "overview", "3-swipe-down": "show-desktop", "3-swipe-left": "switch-app-back",
    "3-swipe-right": "switch-app", "3-tap": "linda-time",
    "4-swipe-up": "volume-up", "4-swipe-down": "volume-down", "4-tap": "mute", "4-swipe-left": "clips-stop",
    "4-swipe-right": "app-soundboard",
}
# trigger: "typed" (default): an external keyboard once it has typed a letter, digit or Space, so a
# mouse's wireless receiver (which shows the system keyboard interfaces it never uses) never counts;
# "keyboard": any external device that can type; "any": a keyboard or a mouse; "mouse".
DEFAULTS = {"enabled": True, "trigger": "typed", "trackpad": "deck", "announce": True}
TRIGGERS = ("typed", "keyboard", "any", "mouse")
TYPED_KEYS = set(range(2, 12)) | set(range(16, 26)) | set(range(30, 39)) | set(range(44, 51)) | {57}

# Actions with a value of the user's own, written "kind:value":
#   cmd:   a shell command          app:   an app, by its .desktop name (gtk-launch)
#   open:  a file, folder or link   type:  text typed out (UK keyboard layout)
#   keys:  keys pressed together, as ctrl+shift+t or super+d
#   say:   words Linda says         linda: a Linda command (next, previous, activate, sayall, stop...)
#   clip:  a soundboard clip number track: a Spotify track (its link or id)
#   nova:  anything in plain words, done by Nova: "turn my screen off", "open Spotify"
CUSTOM = {"cmd": "Command", "app": "App", "open": "Open", "type": "Type", "keys": "Press keys",
          "say": "Say", "linda": "Linda", "clip": "Soundboard clip", "track": "Spotify track",
          "nova": "Ask Nova"}
LINDA_WORDS = ("next", "previous", "activate", "current", "parent", "child", "focus", "reportfocus", "sayall",
               "stop", "title", "time")

# Typing text and pressing named keys: a UK keyboard's key for each character (True = with Shift).
UK = {" ": (57, False), "\n": (28, False), "\t": (15, False), "`": (41, False), "¬": (41, True),
      "-": (12, False), "_": (12, True), "=": (13, False), "+": (13, True), "[": (26, False), "{": (26, True),
      "]": (27, False), "}": (27, True), ";": (39, False), ":": (39, True), "'": (40, False), "@": (40, True),
      "#": (43, False), "~": (43, True), ",": (51, False), "<": (51, True), ".": (52, False), ">": (52, True),
      "/": (53, False), "?": (53, True), "\\": (86, False), "|": (86, True)}
for _i, _c in enumerate("1234567890"):
    UK[_c] = (2 + _i, False)
    UK['!"£$%^&*()'[_i]] = (2 + _i, True)
for _code, _c in KEY_NAMES.items():
    if len(_c) == 1 and _c.isalpha():
        UK[_c.lower()], UK[_c] = (_code, False), (_code, True)
KEY_WORDS = {name.lower().replace(" ", ""): code for code, name in KEY_NAMES.items()}
KEY_WORDS.update({"ctrl": 29, "control": 29, "shift": 42, "alt": 56, "altgr": 100, "super": 125, "win": 125,
                  "windows": 125, "meta": 125, "esc": 1, "return": 28, "del": 111, "pgup": 104, "pgdn": 109,
                  "up": 103, "down": 108, "left": 105, "right": 106, "menu": 127, "print": 99, "space": 57})


def parse_keys(text):
    codes = []
    for word in text.lower().replace(" ", "").split("+"):
        if word not in KEY_WORDS:
            return None
        codes.append(KEY_WORDS[word])
    return codes or None


def action_label(a):
    kind, _, value = (a or "").partition(":")
    if value and kind in CUSTOM:
        return f"{CUSTOM[kind]}: {value}"
    return ACTIONS.get(a, ACTIONS["none"])[0]


def valid_action(a):
    kind, _, value = a.partition(":")
    if a in ACTIONS:
        return True
    if not value or kind not in CUSTOM:
        return False
    if kind == "keys":
        return parse_keys(value) is not None
    if kind == "clip":
        return value.isdigit()
    if kind == "linda":
        return value in LINDA_WORDS
    return True


# --- settings --------------------------------------------------------------------------------------
def conf_path(home):
    return os.path.join(home, CONF_NAME)


def load_conf(home):
    try:
        with open(conf_path(home)) as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    c = {k: raw.get(k, v) for k, v in DEFAULTS.items()}
    c["ignore"] = [str(n) for n in raw.get("ignore") or []]

    def keymap(defaults, saved):
        keys = dict(defaults)
        for k, v in (saved or {}).items():
            try:
                keys[int(k)] = str(v)
            except ValueError:
                pass
        return keys
    c["keys"] = keymap(DEFAULT_KEYS, raw.get("keys"))
    # Macro pads: keyboards that are a stream deck all the time, each with its own keys.
    c["pads"] = {str(n): keymap(DEFAULT_PAD_KEYS, m) for n, m in (raw.get("pads") or {}).items()}
    gestures = dict(DEFAULT_GESTURES)
    gestures.update({str(k): str(v) for k, v in (raw.get("gestures") or {}).items()})
    c["gestures"] = gestures
    c["saved_keys"] = {int(k) for k in (raw.get("keys") or {}) if str(k).isdigit()}
    # Press patterns: {deck: {code: {"double": action, "triple": ..., "quad": ..., "hold": ...}}}.
    c["patterns"] = {}
    for deck, m in (raw.get("patterns") or {}).items():
        for k, pats in (m or {}).items():
            try:
                code = int(k)
            except ValueError:
                continue
            good = {pt: str(a) for pt, a in (pats or {}).items() if pt in PATTERNS and a and a != "none"}
            if good:
                c["patterns"].setdefault(str(deck), {})[code] = good
                if deck == "laptop":
                    c["saved_keys"].add(code)
    return c


def save_conf(home, change):
    path = conf_path(home)
    try:
        with open(path) as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    change(raw)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(raw, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def key_action(keys, code):
    a = keys.get(code)
    if a is None:
        return "none" if code in TYPING else "pass"
    return a


# --- input devices -------------------------------------------------------------------------------
EV_SYN, EV_KEY, EV_REL, EV_ABS, EV_MSC = 0, 1, 2, 3, 4
EVENT = struct.Struct("llHHi")
EVIOCGRAB, EVIOCREVOKE = 0x40044590, 0x40044591
BUS_USB, BUS_BLUETOOTH = 0x03, 0x05
BTN_LEFT, BTN_TOUCH = 0x110, 0x14a
BTN_TOOLS = {0x145: 1, 0x14d: 2, 0x14e: 3, 0x14f: 4, 0x148: 5}   # FINGER, DOUBLETAP, TRIPLETAP, QUADTAP, QUINTTAP
ABS_MT_SLOT, ABS_MT_X, ABS_MT_Y, ABS_MT_ID = 0x2f, 0x35, 0x36, 0x39


def bits(words):
    out, n = set(), 0
    for word in reversed(words.split()):
        v = int(word, 16)
        for b in range(64):
            if v >> b & 1:
                out.add(n + b)
        n += 64
    return out


class Dev:
    def __init__(self, entry):
        self.name, self.bus, self.sysfs, self.node, self.usb_id = "", 0, "", None, ""
        self.ev = self.key = self.rel = self.abs = self.prop = set()
        for line in entry.splitlines():
            if line.startswith("I: "):
                f = dict(p.split("=", 1) for p in line[3:].split())
                self.bus = int(f.get("Bus", "0"), 16)
                self.usb_id = f"{f.get('Vendor', '0')}:{f.get('Product', '0')}"
            elif line.startswith("N: Name="):
                self.name = line[8:].strip().strip('"')
            elif line.startswith("S: Sysfs="):
                self.sysfs = line[9:].strip()
            elif line.startswith("H: Handlers="):
                ev = [h for h in line[12:].split() if h.startswith("event")]
                self.node = f"/dev/input/{ev[0]}" if ev else None
            elif line.startswith("B: "):
                kind, _, value = line[3:].partition("=")
                setattr(self, {"EV": "ev", "KEY": "key", "REL": "rel", "ABS": "abs", "PROP": "prop"}.get(kind, "_x"),
                        bits(value))

    @property
    def virtual(self):
        return "/devices/virtual/" in self.sysfs

    def keyboard(self):
        return {30, 44, 57} <= self.key           # A, Z, Space

    def mouse(self):
        return ({0, 1} <= self.rel and BTN_LEFT in self.key) or \
            (ABS_MT_X in self.abs and BTN_LEFT in self.key)

    def fixed_usb(self):
        """An internal USB device: the USB port it hangs from is marked fixed by the firmware."""
        path = "/sys" + self.sysfs
        while path.startswith("/sys/devices") and len(path) > 12:
            try:
                with open(os.path.join(path, "removable")) as f:
                    return f.read().strip() == "fixed"
            except OSError:
                path = os.path.dirname(path)
        return False


def scan():
    try:
        with open("/proc/bus/input/devices") as f:
            text = f.read()
    except OSError:
        return []
    return [d for d in (Dev(e) for e in text.split("\n\n") if e.strip()) if d.node]


def classify(devs, c):
    """(laptop keyboard, laptop trackpad, external devices that turn the stream deck on, keyboards to
    watch for Escape held, every external keyboard or mouse found). The laptop keyboard is the AT
    keyboard; the trackpad is the built-in multitouch pointer (I2C or PS/2, not USB or Bluetooth);
    external devices are USB or Bluetooth keyboards and mice on a removable port. Each device gets a
    kind: "laptop keyboard", "trackpad", "keyboard" or "mouse"."""
    internal = touchpad = None
    external, watch, candidates, pads = [], [], [], []
    ignore = set(c.get("ignore") or [])
    for d in devs:
        test_ok = TEST and d.name.startswith("Nova OS test")
        if d.name.startswith("Nova OS stream deck"):
            continue
        if d.name.endswith(INTERNAL_KEYBOARD) and (not d.virtual or test_ok) and d.keyboard():
            d.kind = "laptop keyboard"
            internal = internal or d
            continue
        if d.name == "Linda virtual keyboard" or (d.keyboard() and (not d.virtual or test_ok)):
            watch.append(d)
        if d.virtual and not test_ok:
            continue
        if ABS_MT_X in d.abs and 0x145 in d.key and 0 in d.prop and 1 not in d.prop \
                and d.bus not in (BUS_USB, BUS_BLUETOOTH):
            d.kind = "trackpad"
            touchpad = touchpad or d
            continue
        if d.bus in (BUS_USB, BUS_BLUETOOTH) and not d.fixed_usb():
            kind = "keyboard" if d.keyboard() else "mouse" if d.mouse() else None
            if not kind:
                continue
            d.kind = kind
            # A macro pad (a keyboard set to be a stream deck all the time) is held whenever it is
            # plugged in, and does not turn the laptop keyboard into one.
            d.pad = kind == "keyboard" and d.name in c["pads"]
            trigger = c["trigger"] if c["trigger"] in TRIGGERS else "typed"
            d.counts = not d.pad and d.name not in ignore and (
                trigger == "any" or trigger == kind or (trigger == "typed" and kind == "keyboard"))
            d.needs_typing = trigger == "typed"
            candidates.append(d)
            if d.pad:
                pads.append(d)
            elif d.counts:
                external.append(d)
    return internal, touchpad, external, watch, candidates, pads


def grab(fd, on):
    fcntl.ioctl(fd, EVIOCGRAB, 1 if on else 0)


def absinfo(fd, code):
    buf = bytearray(24)
    fcntl.ioctl(fd, 0x80184540 + code, buf)
    return struct.unpack("6i", buf)     # value, min, max, fuzz, flat, resolution


def keys_down(fd):
    buf = bytearray(96)
    fcntl.ioctl(fd, 0x80000000 | (len(buf) << 16) | (0x45 << 8) | 0x18, buf)
    return any(buf)


_libc = ctypes.CDLL(None, use_errno=True)


def revoke_linda_keyd(node):
    """Makes linda-keyd let go of one device: its own handle on it is revoked, which it reads as the
    device going away. Only linda-keyd's handles are touched (the desktop's are left alone)."""
    target = os.path.realpath(node)
    done = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() != "linda-keyd":
                    continue
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        pidfd = _libc.syscall(434, int(pid), 0)          # pidfd_open
        if pidfd < 0:
            continue
        try:
            for n in fds:
                try:
                    if os.readlink(f"/proc/{pid}/fd/{n}") != target:
                        continue
                except OSError:
                    continue
                dup = _libc.syscall(438, pidfd, int(n), 0)   # pidfd_getfd
                if dup < 0:
                    log(f"cannot reach linda-keyd's handle: errno {ctypes.get_errno()}")
                    continue
                try:
                    fcntl.ioctl(dup, EVIOCREVOKE, 0)
                    done += 1
                except OSError as e:
                    log(f"revoke failed: {e}")
                finally:
                    os.close(dup)
        finally:
            os.close(pidfd)
    return done


# --- the virtual keyboard for keys left to the desktop ----------------------------------------------
class Virtual:
    def __init__(self):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, 0x40045564, EV_KEY)          # UI_SET_EVBIT
        fcntl.ioctl(self.fd, 0x40045564, EV_SYN)
        for code in range(1, 256):
            fcntl.ioctl(self.fd, 0x40045565, code)        # UI_SET_KEYBIT
        for code in range(0x160, 0x300):                   # every key past the mouse and joystick buttons
            fcntl.ioctl(self.fd, 0x40045565, code)
        name = b"Nova OS stream deck keys"
        setup = name.ljust(80, b"\0") + struct.pack("HHHHI", 0x06, 0x676f, 0x5344, 1, 0) + bytes(256 * 4)
        os.write(self.fd, setup)
        fcntl.ioctl(self.fd, 0x5501)                       # UI_DEV_CREATE
        self.down = set()
        time.sleep(0.3)

    def key(self, code, value):
        os.write(self.fd, EVENT.pack(0, 0, EV_KEY, code, value) + EVENT.pack(0, 0, EV_SYN, 0, 0))
        if value == 1:
            self.down.add(code)
        elif value == 0:
            self.down.discard(code)

    def combo(self, codes):
        for c in codes:
            self.key(c, 1)
        for c in reversed(codes):
            self.key(c, 0)

    def release_all(self):
        for c in list(self.down):
            self.key(c, 0)


# --- the desktop session in front ------------------------------------------------------------------
class User:
    def __init__(self, name, uid, home):
        self.name, self.uid, self.home = name, uid, home
        self.env = {"XDG_RUNTIME_DIR": f"/run/user/{uid}", "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
                    "XDG_SESSION_TYPE": "x11", "DISPLAY": ":0", "XAUTHORITY": f"{home}/.Xauthority",
                    "PATH": f"/run/wrappers/bin:/etc/profiles/per-user/{name}/bin:/run/current-system/sw/bin", "HOME": home, "USER": name}

    def run(self, argv):
        if os.getuid() == self.uid:
            cmd = argv
        else:
            cmd = ["runuser", "-u", self.name, "--", "env", *[f"{k}={v}" for k, v in self.env.items()], *argv]
        try:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError as e:
            log(f"cannot run {argv[0]}: {e}")

    def linda(self, word):
        """A command to Linda through the Nova OS add-on's socket; False when Linda is not there."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            s.sendto(word.encode(), f"/run/user/{self.uid}/novaos-linda.sock")
            return True
        except OSError:
            return False
        finally:
            s.close()

    def say(self, text):
        if not self.linda("say " + text):
            self.run(["linda-speak", "--", text])


def front_user():
    if TEST and os.environ.get("NOVAOS_STREAMDECK_USER"):
        p = pwd.getpwnam(os.environ["NOVAOS_STREAMDECK_USER"])
        return User(p.pw_name, p.pw_uid, p.pw_dir)
    try:
        sid = subprocess.run(["loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value"],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        if not sid:
            return None
        out = subprocess.run(["loginctl", "show-session", sid, "-p", "Name", "-p", "User", "-p", "Class",
                              "-p", "Type", "-p", "Active", "-p", "LockedHint"],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    info = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    # The sign-in screen (its gdm-greeter users, class "greeter") is never touched.
    if info.get("Active") != "yes" or info.get("Class") != "user" or info.get("Type") not in ("wayland", "x11"):
        return None
    name = info.get("Name", "")
    if not name or name.startswith(("gdm", "lightdm")):
        return None
    try:
        p = pwd.getpwnam(name)
    except KeyError:
        return None
    if p.pw_uid < 1000:
        return None
    u = User(p.pw_name, p.pw_uid, p.pw_dir)
    u.locked_hint = info.get("LockedHint") == "yes"
    return u


def screen_locked(user):
    """Whether the session's screen is locked or blank: logind's LockedHint, or MATE's screensaver
    (org.mate.ScreenSaver, active on the lock screen and while the screen is blanked). Unknown
    counts as locked, so a password is never typed into a stream deck."""
    if TEST:
        return os.path.exists("/tmp/novaos-streamdeck-test-locked")
    if getattr(user, "locked_hint", False):
        return True
    try:
        out = subprocess.run(["runuser", "-u", user.name, "--", "env", f"DBUS_SESSION_BUS_ADDRESS={user.env['DBUS_SESSION_BUS_ADDRESS']}",
                              "gdbus", "call", "--session", "--timeout", "2", "--dest", "org.mate.ScreenSaver",
                              "--object-path", "/org/mate/ScreenSaver", "--method", "org.mate.ScreenSaver.GetActive"],
                             capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return "false" not in out.stdout


def log(text):
    print(text, flush=True)


# --- trackpad gestures -----------------------------------------------------------------------------
class Gestures:
    def __init__(self, fd, fire):
        self.fd, self.fire = fd, fire
        ranges = {}
        for code in (ABS_MT_X, ABS_MT_Y):
            _v, lo, hi, _f, _fl, res = absinfo(fd, code)
            ranges[code] = res if res > 0 else max(1, (hi - lo) / 100.0)   # units per mm
        self.per_mm_x, self.per_mm_y = ranges[ABS_MT_X], ranges[ABS_MT_Y]
        self.slot = 0
        self.slots = {}           # slot -> [start x, start y, x, y, active]
        self.tools = 0
        self.touching = False
        self.start = 0.0
        self.max_fingers = 0
        self.clicked = False
        self.pending = None       # (fingers, time) of a tap that may become a double tap

    def event(self, etype, code, value, now):
        if etype == EV_ABS:
            if code == ABS_MT_SLOT:
                self.slot = value
            elif code == ABS_MT_ID:
                if value >= 0:
                    self.slots[self.slot] = [None, None, None, None, True]
                elif self.slot in self.slots:
                    self.slots[self.slot][4] = False
            elif code in (ABS_MT_X, ABS_MT_Y):
                s = self.slots.setdefault(self.slot, [None, None, None, None, True])
                i = 0 if code == ABS_MT_X else 1
                if s[i] is None:
                    s[i] = value
                s[2 + i] = value
        elif etype == EV_KEY:
            if code in BTN_TOOLS:
                if value:
                    self.tools = max(self.tools, BTN_TOOLS[code])
            elif code == BTN_LEFT and value:
                self.clicked = True
            elif code == BTN_TOUCH:
                if value and not self.touching:
                    self.touching, self.start, self.max_fingers, self.clicked = True, now, 0, False
                    self.tools = 0
                    self.slots = {k: v for k, v in self.slots.items() if v[4]}
                    for v in self.slots.values():
                        v[0], v[1] = v[2], v[3]
                elif not value and self.touching:
                    self.touching = False
                    self.end(now)
        elif etype == EV_SYN and self.touching:
            active = sum(1 for v in self.slots.values() if v[4])
            self.max_fingers = max(self.max_fingers, active, self.tools)

    def end(self, now):
        fingers = min(4, max(1, self.max_fingers))
        moves = [((v[2] - v[0]) / self.per_mm_x, (v[3] - v[1]) / self.per_mm_y)
                 for v in self.slots.values() if None not in v[:4]]
        dx = sum(m[0] for m in moves) / len(moves) if moves else 0.0
        dy = sum(m[1] for m in moves) / len(moves) if moves else 0.0
        dist = max(abs(dx), abs(dy))
        took = now - self.start
        self.slots = {k: v for k, v in self.slots.items() if v[4]}
        if dist < TAP_MOVE_MM and (took < TAP_TIME or self.clicked):
            self.tap(fingers, now)
        elif dist >= SWIPE_MM:
            if abs(dx) >= abs(dy):
                self.fire(f"{fingers}-swipe-{'right' if dx > 0 else 'left'}")
            else:
                self.fire(f"{fingers}-swipe-{'down' if dy > 0 else 'up'}")

    def tap(self, fingers, now):
        if self.pending and self.pending[0] == fingers and now - self.pending[1] <= DOUBLE_TAP + TAP_TIME:
            self.pending = None
            self.fire(f"{fingers}-double-tap")
            return
        self.flush(force=True)
        if self.fire(f"{fingers}-double-tap", check=True):
            self.pending = (fingers, now)        # wait: this may be the first tap of a double tap
        else:
            self.fire(f"{fingers}-tap")

    def flush(self, now=None, force=False):
        if self.pending and (force or (not self.touching and now - self.pending[1] > DOUBLE_TAP)):
            fingers = self.pending[0]
            self.pending = None
            self.fire(f"{fingers}-tap")

    def timeout(self, now):
        if self.pending and not self.touching:
            return max(0.0, DOUBLE_TAP - (now - self.pending[1]))
        return None


# --- the service -------------------------------------------------------------------------------------
LEARN_REQUEST = ".config/novaos/streamdeck-learn"
TOGGLE_REQUEST = ".config/novaos/streamdeck-toggle"


def learned_path(uid):
    return f"{STATE_DIR}/learned-{uid}.json"


class Deck:
    def __init__(self):
        self.user = None
        self.conf = load_conf("/nonexistent")
        self.conf_mtime = None
        self.virtual = None
        self.held = {}            # node -> {"fd", "name", "deck"}: keyboards held ("laptop" or a pad's name)
        self.tpad = None          # (path, fd, Gestures) of the trackpad while held
        self.watch = {}           # path -> fd, keyboards watched for Escape held
        self.esc_down = {}        # fd -> when Escape went down
        self.swallow = set()      # (node, code) of a key pressed to teach Settings, whose release is dropped
        self.paused = False
        self.external_names = ()
        self.deck_on = False
        self.pads_on = set()
        self.last_repeat = 0.0
        self.taps = {}            # (deck, code) -> tap counting for keys with press patterns
        self.esc_internal = None  # when the laptop keyboard's Escape went down while held
        self.mods = {}            # fd or node -> Control and Alt keys down, for Ctrl+Alt+Escape
        self.typed = set()        # (node, name) of external keyboards that have typed since plugged in
        self.probes = {}          # node -> fd of external keyboards not yet seen typing
        self.unlocked_since = None
        self.locked = True
        os.makedirs(STATE_DIR, exist_ok=True)

    # settings
    def reload(self):
        if self.user is None:
            return
        req = os.path.join(self.user.home, TOGGLE_REQUEST)
        if os.path.exists(req):
            try:
                fresh = time.time() - os.stat(req).st_mtime < 10
                os.unlink(req)
            except OSError:
                fresh = False
            if fresh:
                self.pending_toggle = True
        path = conf_path(self.user.home)
        try:
            m = os.stat(path).st_mtime
        except OSError:
            m = None
        if m != self.conf_mtime or self.conf.get("_home") != self.user.home:
            self.conf_mtime = m
            self.conf = load_conf(self.user.home)
            self.conf["_home"] = self.user.home

    def write_state(self, internal, touchpad, external, candidates):
        state = {"deck": self.deck_on, "paused": self.paused, "external": [d.name for d in external],
                 "devices": [{"name": d.name, "kind": d.kind, "counts": d.counts, "pad": d.pad,
                              "typed": (d.node, d.name) in self.typed} for d in candidates],
                 "locked": self.locked,
                 "pads_on": sorted(self.pads_on),
                 "keyboard": internal.name if internal else None, "trackpad": touchpad.name if touchpad else None,
                 "gestures": self.tpad is not None, "user": self.user.name if self.user else None}
        try:
            tmp = STATE_DIR + "/state.json.tmp"
            with open(tmp, "w") as f:
                json.dump(state, f)
            os.chmod(tmp, 0o644)
            os.replace(tmp, STATE_DIR + "/state.json")
        except OSError:
            pass

    def ensure_virtual(self):
        if self.virtual is None:
            try:
                self.virtual = Virtual()
            except OSError as e:
                log(f"no virtual keyboard: {e}")
        return self.virtual

    # keyboards: the laptop's while it is a stream deck, and macro pads
    def take_keyboard(self, d, deck):
        try:
            fd = os.open(d.node, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as e:
            log(f"cannot open {d.node}: {e}")
            return False
        try:
            if keys_down(fd):
                os.close(fd)
                return False     # again on the next scan, once every key is up
        except OSError:
            pass
        for attempt in range(30):
            try:
                grab(fd, True)
                while True:      # what was read before the grab went to the desktop already
                    try:
                        if not os.read(fd, EVENT.size * 64):
                            break
                    except BlockingIOError:
                        break
                self.held[d.node] = {"fd": fd, "name": d.name, "deck": deck}
                log(f"holding {d.name} ({d.node}) as {deck}")
                return True
            except OSError as e:
                if e.errno != errno.EBUSY:
                    log(f"cannot grab {d.node}: {e}")
                    break
                if attempt == 0 or attempt == 10:
                    n = revoke_linda_keyd(d.node)
                    log(f"{d.node} busy; linda-keyd handles revoked: {n}")
                time.sleep(0.1)
        os.close(fd)
        return False

    def release_keyboard(self, node):
        h = self.held.pop(node, None)
        if not h:
            return
        if self.virtual:
            self.virtual.release_all()
        try:
            grab(h["fd"], False)
        except OSError:
            pass
        os.close(h["fd"])
        if h["deck"] == "laptop":
            self.esc_internal = None
        self.swallow = {s for s in self.swallow if s[0] != node}
        log(f"let go of {node} (linda-keyd takes it back within 2 seconds)")

    def laptop_node(self):
        return next((n for n, h in self.held.items() if h["deck"] == "laptop"), None)

    # the trackpad
    def take_trackpad(self, d):
        fd = None
        try:
            fd = os.open(d.node, os.O_RDONLY | os.O_NONBLOCK)
            grab(fd, True)
            self.tpad = (d.node, fd, Gestures(fd, self.gesture))
            log(f"trackpad gestures on {d.name} ({d.node})")
            return True
        except OSError as e:
            log(f"cannot take the trackpad {d.node}: {e}")
            if fd is not None:
                os.close(fd)
            return False

    def release_trackpad(self):
        if self.tpad:
            try:
                grab(self.tpad[1], False)
            except OSError:
                pass
            os.close(self.tpad[1])
            log(f"trackpad {self.tpad[0]} back to normal")
            self.tpad = None

    # actions
    def type_text(self, text):
        v = self.ensure_virtual()
        if not v:
            return
        for ch in text:
            key = UK.get(ch)
            if not key:
                continue
            code, shift = key
            if shift:
                v.key(42, 1)
            v.key(code, 1)
            v.key(code, 0)
            if shift:
                v.key(42, 0)
            time.sleep(0.004)

    def do(self, action, speak_label=False, repeat=False):
        if not action or self.user is None:
            return
        kind, _, value = action.partition(":")
        if value and kind in CUSTOM:
            if repeat and kind not in ("keys", "linda"):
                return
            if kind == "cmd":
                self.user.run(["sh", "-c", value])
            elif kind == "app":
                self.user.run(["gtk-launch", value.removesuffix(".desktop")])
            elif kind == "open":
                self.user.run(["xdg-open", os.path.expanduser(value) if value.startswith("~") else value])
            elif kind == "type":
                self.type_text(value)
            elif kind == "keys":
                codes = parse_keys(value)
                v = self.ensure_virtual()
                if codes and v:
                    v.combo(codes)
            elif kind == "say":
                self.user.say(value)
            elif kind == "linda":
                self.user.linda(value)
            elif kind == "clip":
                self.user.run([SB, "play", value])
            elif kind == "nova":
                self.user.run(["nova", "--ask", value])
            elif kind == "track":
                self.user.run([QA, "track", value.rstrip("/").split("/")[-1].split("?")[0]])
            if self.conf["announce"] and not repeat and kind in ("app", "open"):
                self.user.say(action_label(action).split(": ", 1)[1].removesuffix(".desktop"))
            return
        label, kind, arg, flags = ACTIONS.get(action, ACTIONS["none"])
        if repeat and "r" not in flags:
            return
        if kind == "run":
            self.user.run(arg)
        elif kind == "linda":
            if not self.user.linda(arg) and not repeat:
                log(f"Linda is not listening ({arg})")
        elif kind == "keys":
            v = self.ensure_virtual()
            if v:
                v.combo(arg)
        if self.conf["announce"] and not repeat and kind in ("run", "keys") and ("s" in flags or speak_label):
            self.user.say(label)

    def gesture(self, gid, check=False):
        a = self.conf["gestures"].get(gid, "none")
        if check:
            return a not in ("none", "pass")
        log(f"gesture {gid}: {a}")
        if a in ("none", "pass"):
            return False
        self.do(a, speak_label=True)
        return True

    def known_path(self):
        return f"/var/lib/novaos-streamdeck/keyboards-{self.user.uid}.json" if self.user else None

    def known_keyboards(self):
        path = self.known_path()
        if not path:
            return set()
        try:
            with open(path) as f:
                return set(json.load(f))
        except (OSError, ValueError):
            return set()

    def remember(self, ident):
        """Keyboards that have typed, kept by USB id and name (never a mouse receiver, which never types)."""
        path = self.known_path()
        if not path or not ident:
            return
        known = self.known_keyboards() | {ident}
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w") as f:
                json.dump(sorted(known), f)
            os.chmod(path + ".tmp", 0o644)
            os.replace(path + ".tmp", path)
        except OSError as e:
            log(f"cannot remember {ident}: {e}")

    def probe(self, now):
        for node, fd in list(self.probes.items()):
            buf = bytearray(96)
            try:
                fcntl.ioctl(fd, 0x80000000 | (len(buf) << 16) | (0x45 << 8) | 0x18, buf)
            except OSError:
                continue
            if any(buf[c // 8] >> (c % 8) & 1 for c in TYPED_KEYS):
                name = self.probe_names.get(node, node)
                self.typed.add((node, name))
                self.remember(self.probe_ids.get(node))
                os.close(self.probes.pop(node))
                log(f"{name} typed: it counts as an external keyboard")

    def chord(self, src, code, value):
        """Ctrl+Alt+Escape on any keyboard: the stream deck off at once, or on again."""
        mods = self.mods.setdefault(src, set())
        if code in (29, 97, 56, 100):
            (mods.add if value else mods.discard)(code)
            return False
        if code != 1 or value != 1 or not (mods & {29, 97}) or not (mods & {56, 100}):
            return False
        self.mods.clear()
        self.toggle(by="Ctrl+Alt+Escape")
        return True

    def toggle(self, by):
        if self.user is None:
            return
        if self.deck_on:
            self.paused = True
            log(f"off by {by}")
        elif self.paused:
            self.paused = False
            log(f"on again by {by}")
        else:
            # Off because no external keyboard has typed yet: every one plugged in counts from now.
            for node in list(self.probes):
                self.typed.add((node, self.probe_names.get(node, node)))
                os.close(self.probes.pop(node))
            log(f"on by {by}")
        self.update()
        if not self.deck_on and not self.paused:
            self.user.say("No external keyboard" if not self.locked else "Screen is locked")

    def toggle_pause(self):
        self.paused = not self.paused
        log("paused by Escape held" if self.paused else "resumed by Escape held")
        self.update()

    def keymap(self, deck):
        return self.conf["keys"] if deck == "laptop" else self.conf["pads"].get(deck, DEFAULT_PAD_KEYS)

    def learn(self, node, deck, code):
        """Settings asked for the next key pressed: tell it which, instead of running the key's action."""
        if self.user is None:
            return False
        req = os.path.join(self.user.home, LEARN_REQUEST)
        try:
            if time.time() - os.stat(req).st_mtime > 60:
                os.unlink(req)
                return False
            os.unlink(req)
        except OSError:
            return False
        try:
            tmp = learned_path(self.user.uid) + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"deck": deck, "code": code, "name": key_name(code)}, f)
            os.chmod(tmp, 0o644)
            os.replace(tmp, learned_path(self.user.uid))
        except OSError:
            return False
        self.swallow.add((node, code))
        log(f"taught Settings: {key_name(code)} on {deck}")
        return True

    def patterns_for(self, deck, code):
        return self.conf.get("patterns", {}).get(deck, {}).get(code)

    def tap_key(self, deck, code, value, now):
        """A key with press patterns: taps are counted, a hold fires while the key is down."""
        pats = self.patterns_for(deck, code)
        st = self.taps.setdefault((deck, code), {"count": 0, "down": None, "held": False, "due": None})
        if value == 1:
            st["down"], st["held"], st["due"] = now, False, None
        elif value == 0 and st["down"] is not None:
            st["down"] = None
            if st["held"]:
                st["count"] = 0
                return
            st["count"] += 1
            if st["count"] >= 4 or (st["count"] == 3 and "quad" not in pats) or \
                    (st["count"] == 2 and "triple" not in pats and "quad" not in pats) or \
                    (st["count"] == 1 and not any(p in pats for p in ("double", "triple", "quad"))):
                self.fire_taps(deck, code)
            else:
                st["due"] = now + TAP_GAP

    def fire_taps(self, deck, code):
        st = self.taps.get((deck, code))
        if not st or not st["count"]:
            return
        n, st["count"], st["due"] = st["count"], 0, None
        pats = self.patterns_for(deck, code) or {}
        name = {1: None, 2: "double", 3: "triple"}.get(n, "quad")
        a = pats.get(name) if name else None
        if a is None:
            a = key_action(self.keymap(deck), code)
            if a in ("pass", "none"):
                return
        log(f"key {key_name(code)} on {deck}, {name or 'tap'}: {a}")
        self.do(a)

    def tap_timers(self, now):
        """Fires counted taps once no further tap follows, and holds once held long enough.
        Returns the seconds until the next thing is due, or None."""
        soonest = None
        for (deck, code), st in list(self.taps.items()):
            if st["due"] is not None:
                if now >= st["due"]:
                    self.fire_taps(deck, code)
                else:
                    soonest = min(soonest or 9, st["due"] - now)
            if st["down"] is not None and not st["held"]:
                pats = self.patterns_for(deck, code) or {}
                if "hold" in pats:
                    if now - st["down"] >= HOLD_TIME:
                        st["held"], st["count"], st["due"] = True, 0, None
                        log(f"key {key_name(code)} on {deck}, hold: {pats['hold']}")
                        self.do(pats["hold"])
                    else:
                        soonest = min(soonest or 9, st["down"] + HOLD_TIME - now)
        return soonest

    def on_key(self, node, code, value, now):
        """A key of a keyboard held as a stream deck."""
        deck = self.held[node]["deck"]
        if (node, code) in self.swallow:
            if value == 0:
                self.swallow.discard((node, code))
            return
        if self.chord(node, code, value):
            self.esc_internal = None
            return
        if value == 1 and self.learn(node, deck, code):
            return
        keys = self.keymap(deck)
        if code == 1 and deck == "laptop":    # Escape: a tap is its action, holding it turns the deck off
            if value == 1:
                self.esc_internal = now
            elif value == 0 and self.esc_internal is not None:
                held = now - self.esc_internal
                self.esc_internal = None
                if held < HOLD_TOGGLE:
                    a = key_action(keys, 1)
                    if a == "pass":
                        v = self.ensure_virtual()
                        v and v.combo([1])
                    else:
                        self.do(a)
            return
        if self.patterns_for(deck, code):
            if value in (0, 1):
                self.tap_key(deck, code, value, now)
            return
        a = key_action(keys, code)
        if a == "pass":
            v = self.ensure_virtual()
            if v:
                v.key(code, value)
            return
        if value == 1:
            log(f"key {key_name(code)} on {deck}: {a}")
            self.do(a)
        elif value == 2 and now - self.last_repeat > 0.12:
            self.last_repeat = now
            self.do(a, repeat=True)

    # the state, every scan
    def update(self):
        self.user = front_user()
        self.pending_toggle = False
        self.reload()
        internal, touchpad, external, watch, candidates, pads = classify(scan(), self.conf)
        # Keyboards are probed until they type: a key's state can be read even while linda-keyd holds it.
        present = {(d.node, d.name) for d in candidates}
        self.typed &= present
        want_probe = {d.node for d in candidates if d.kind == "keyboard" and not d.pad and (d.node, d.name) not in self.typed}
        for node in list(self.probes):
            if node not in want_probe:
                os.close(self.probes.pop(node))
        for node in want_probe - set(self.probes):
            try:
                self.probes[node] = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass
        self.probe_names = {d.node: d.name for d in candidates}
        self.probe_ids = {d.node: f"{d.usb_id} {d.name}" for d in candidates}
        # A keyboard that has typed before counts as soon as it is plugged in (from the next start too).
        known = self.known_keyboards()
        for d in candidates:
            if d.kind == "keyboard" and f"{d.usb_id} {d.name}" in known and (d.node, d.name) not in self.typed:
                self.typed.add((d.node, d.name))
                if d.node in self.probes:
                    os.close(self.probes.pop(d.node))
        external = [d for d in external if not (d.kind == "keyboard" and d.needs_typing)
                    or (d.node, d.name) in self.typed]
        # Never at the lock screen or a blank screen: release at once, take again after 3 s unlocked.
        if self.user is None:
            self.locked, self.unlocked_since = True, None
        elif external or pads or self.held or self.tpad or self.conf["trackpad"] == "always":
            self.locked = screen_locked(self.user)
            if self.locked:
                self.unlocked_since = None
            elif self.unlocked_since is None:
                self.unlocked_since = time.monotonic()
        settled = not self.locked and self.unlocked_since is not None and \
            time.monotonic() - self.unlocked_since >= 3
        names = tuple(sorted(d.name + d.node for d in external))
        if names != self.external_names:
            if self.external_names or names:
                log("external devices: " + (", ".join(d.name for d in external) or "none"))
            if not names:
                self.paused = False      # unplugged: the next device turns it on again
            self.external_names = names
        on = bool(self.user and self.conf["enabled"] and settled)
        # The laptop keyboard.
        laptop = self.laptop_node()
        want_deck = bool(on and external and internal and not self.paused)
        if laptop and (not want_deck or not internal or laptop != internal.node):
            self.release_keyboard(laptop)      # off, or the keyboard came back as a new device
            laptop = None
        if want_deck and not laptop:
            self.ensure_virtual()
            if self.take_keyboard(internal, "laptop") and not self.deck_on:
                self.deck_on = True
                self.user.say("Stream deck on")
        if not want_deck and self.deck_on:
            self.deck_on = False
            if self.user and not self.locked:
                self.user.say("Stream deck off")
        # Macro pads: held whenever they are plugged in.
        want_pads = {d.node: d for d in pads} if on else {}
        for node, h in list(self.held.items()):
            if h["deck"] != "laptop" and (node not in want_pads or want_pads[node].name != h["deck"]):
                self.release_keyboard(node)
        for node, d in want_pads.items():
            if node not in self.held:
                self.ensure_virtual()
                self.take_keyboard(d, d.name)
        now_pads = {h["deck"] for h in self.held.values() if h["deck"] != "laptop"}
        for name in now_pads - self.pads_on:
            self.user and self.user.say(f"{name}: stream deck")
        self.pads_on = now_pads
        # The trackpad.
        tp = self.conf["trackpad"]
        want_tpad = bool(self.user and settled and touchpad and (tp == "always" or (tp == "deck" and self.deck_on)))
        if want_tpad and not self.tpad:
            if self.take_trackpad(touchpad) and tp == "always" and not self.deck_on:
                self.user.say("Trackpad gestures on")
        elif not want_tpad and self.tpad:
            self.release_trackpad()
        elif self.tpad and touchpad and self.tpad[0] != touchpad.node:
            self.release_trackpad()
        # Keyboards watched for Escape held (the external ones, Linda's virtual one).
        want = {d.node for d in watch} if self.user else set()
        if self.user and internal and not self.laptop_node():
            want.add(internal.node)     # paused: Escape held on the laptop keyboard turns it on again
        want -= set(self.held)
        for path in list(self.watch):
            if path not in want:
                fd = self.watch.pop(path)
                self.esc_down.pop(fd, None)
                os.close(fd)
        for path in want - set(self.watch):
            try:
                self.watch[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass
        self.write_state(internal, touchpad, external, candidates)
        if self.pending_toggle:
            self.pending_toggle = False
            self.toggle(by="Settings")

    def shutdown(self, *_):
        for node in list(self.held):
            self.release_keyboard(node)
        self.release_trackpad()
        raise SystemExit(0)

    def run(self):
        import signal
        signal.signal(signal.SIGTERM, self.shutdown)
        log("stream deck service started")
        scanned = 0.0
        while True:
            now = time.monotonic()
            if now - scanned >= 1.0:
                scanned = now
                try:
                    self.update()
                except Exception as e:      # never die holding a keyboard
                    log(f"update failed: {e!r}")
            by_fd = {h["fd"]: node for node, h in self.held.items()}
            fds = list(self.watch.values()) + list(by_fd)
            if self.tpad:
                fds.append(self.tpad[1])
            timeout = 1.0
            if self.probes:
                timeout = 0.03       # a key's press is seen by its state, read this often
                self.probe(now)
            if self.tpad:
                t = self.tpad[2].timeout(now)
                if t is not None:
                    timeout = min(timeout, t)
            for t0 in list(self.esc_down.values()) + ([self.esc_internal] if self.esc_internal else []):
                timeout = min(timeout, max(0.0, t0 + HOLD_TOGGLE - now))
            due = self.tap_timers(now)
            if due is not None:
                timeout = min(timeout, max(0.0, due))
            try:
                ready, _, _ = select.select(fds, [], [], timeout)
            except (OSError, ValueError):
                ready = []
                scanned = 0
            now = time.monotonic()
            for fd in ready:
                try:
                    data = os.read(fd, EVENT.size * 64)
                except OSError:
                    data = b""
                if not data:      # gone (unplugged, or the keyboard reset): the next scan sorts it out
                    if fd in by_fd:
                        self.held.pop(by_fd[fd], None)
                        os.close(fd)
                        if self.virtual:
                            self.virtual.release_all()
                    elif self.tpad and fd == self.tpad[1]:
                        os.close(fd); self.tpad = None
                    else:
                        for p, f in list(self.watch.items()):
                            if f == fd:
                                os.close(f); del self.watch[p]
                    scanned = 0
                    continue
                for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                    _s, _u, etype, code, value = EVENT.unpack_from(data, i)
                    if fd in by_fd:
                        if etype == EV_KEY and by_fd[fd] in self.held:
                            self.on_key(by_fd[fd], code, value, now)
                    elif self.tpad and fd == self.tpad[1]:
                        self.tpad[2].event(etype, code, value, now)
                    elif etype == EV_KEY:
                        if self.chord(fd, code, value):
                            self.esc_down.pop(fd, None)
                        elif code == 1 and value == 1:
                            self.esc_down.setdefault(fd, now)
                        elif code == 1 and value == 0:
                            self.esc_down.pop(fd, None)
            if self.tpad:
                self.tpad[2].flush(now)
            self.tap_timers(now)
            # Escape held long enough, on the laptop keyboard or any other.
            if self.esc_internal is not None and now - self.esc_internal >= HOLD_TOGGLE:
                self.esc_internal = None
                self.toggle_pause()
            for fd, t0 in list(self.esc_down.items()):
                if now - t0 >= HOLD_TOGGLE:
                    self.esc_down.clear()
                    if self.external_names and self.user and self.conf["enabled"]:
                        self.toggle_pause()
                    break


# --- the command line (as the user, for Settings) --------------------------------------------------------
def rows(keys, codes, patterns=None):
    patterns = patterns or {}
    return [[c, key_name(c), key_action(keys, c), action_label(key_action(keys, c)),
             {pt: [a, action_label(a)] for pt, a in patterns.get(c, {}).items()}] for c in codes]


def info():
    home = os.path.expanduser("~")
    c = load_conf(home)
    try:
        with open(STATE_DIR + "/state.json") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    listed = [code for code, _n in KEYS]
    extra = sorted(c["saved_keys"] - set(listed))
    pats = c["patterns"]
    decks = [{"id": "laptop", "name": "Laptop keyboard", "keys": rows(c["keys"], listed + extra, pats.get("laptop"))}]
    for name, keys in sorted(c["pads"].items()):
        codes = sorted(set(keys) | set(pats.get(name, {})))
        decks.append({"id": name, "name": name, "keys": rows(keys, codes, pats.get(name))})
    print(json.dumps({
        "options": {k: c[k] for k in DEFAULTS},
        "ignore": c["ignore"],
        "pads": sorted(c["pads"]),
        "actions": [[k, v[0]] for k, v in ACTIONS.items()],
        "patterns": [["double", "Double tap"], ["triple", "Triple tap"], ["quad", "Four taps"], ["hold", "Press and hold"]],
        "custom": [[k, v] for k, v in CUSTOM.items()],
        "linda": list(LINDA_WORDS),
        "decks": decks,
        "keys": decks[0]["keys"],
        "gestures": [[g, label, c["gestures"].get(g, "none"), action_label(c["gestures"].get(g, "none"))]
                     for g, label in GESTURES],
        "state": state,
    }))


def layout():
    c = load_conf(os.path.expanduser("~"))
    print("Laptop keys:")
    for code in [k for k, _n in KEYS] + sorted(c["saved_keys"] - {k for k, _n in KEYS}):
        a = key_action(c["keys"], code)
        if a not in ("none", "pass"):
            print(f"  {key_name(code)}: {action_label(a)}")
    for name, keys in sorted(c["pads"].items()):
        print(f"{name}:")
        for code in sorted(keys):
            if keys[code] not in ("none", "pass"):
                print(f"  {key_name(code)}: {action_label(keys[code])}")
    print("Trackpad:")
    for g, label in GESTURES:
        a = c["gestures"].get(g, "none")
        if a != "none":
            print(f"  {label}: {action_label(a)}")


def learn(seconds):
    """Waits for the next key pressed on a keyboard the stream deck holds; prints it as JSON."""
    home = os.path.expanduser("~")
    result = learned_path(os.getuid())
    req = os.path.join(home, LEARN_REQUEST)
    os.makedirs(os.path.dirname(req), exist_ok=True)
    try:
        before = os.stat(result).st_mtime
    except OSError:
        before = None
    open(req, "w").close()
    end = time.time() + seconds
    try:
        while time.time() < end:
            try:
                if os.stat(result).st_mtime != before:
                    with open(result) as f:
                        print(f.read())
                    return
            except OSError:
                pass
            time.sleep(0.1)
        sys.exit(1)
    finally:
        try:
            os.unlink(req)
        except OSError:
            pass


def main(argv):
    cmd = argv[0] if argv else "run"
    home = os.path.expanduser("~")
    if cmd == "run":
        if os.geteuid() != 0:
            sys.exit("novaos-streamdeck run needs root (it is novaos-streamdeck.service)")
        Deck().run()
    elif cmd == "info":
        info()
    elif cmd == "toggle":
        req = os.path.join(home, TOGGLE_REQUEST)
        os.makedirs(os.path.dirname(req), exist_ok=True)
        open(req, "w").close()
    elif cmd == "layout":
        layout()
    elif cmd == "learn":
        learn(float(argv[1]) if len(argv) > 1 else 15)
    elif cmd == "devices":
        c = load_conf(home)
        internal, touchpad, external, watch, candidates, pads = classify(scan(), c)
        print("laptop keyboard:", internal.name + " " + internal.node if internal else "none")
        print("trackpad:", touchpad.name + " " + touchpad.node if touchpad else "none")
        for d in candidates:
            print(f"external {d.kind}: {d.name} ({d.node})" +
                  (", macro pad" if d.pad else "" if d.counts else ", ignored"))
        if not candidates:
            print("external: none")
        print("watched for Escape:", ", ".join(d.name for d in watch) or "none")
    elif cmd in ("set-key", "unset-key") and len(argv) in (2, 3, 4) and argv[1].isdigit():
        code = argv[1]
        if cmd == "set-key":
            if len(argv) < 3 or not valid_action(argv[2]):
                sys.exit("set-key CODE ACTION [PAD]: unknown action")
            action, deck = argv[2], (argv[3] if len(argv) == 4 else "laptop")
        else:
            action, deck = None, (argv[2] if len(argv) == 3 else "laptop")

        def change(r):
            if deck == "laptop":
                m = r.setdefault("keys", {})
            else:
                m = r.setdefault("pads", {}).setdefault(deck, {})
            if action is None:
                m.pop(code, None)
            else:
                m[code] = action
        save_conf(home, change)
    elif cmd == "set-pattern" and len(argv) in (4, 5) and argv[1].isdigit() and argv[2] in PATTERNS:
        code, pattern, action = argv[1], argv[2], argv[3]
        deck = argv[4] if len(argv) == 5 else "laptop"
        if action != "none" and not valid_action(action):
            sys.exit("set-pattern CODE PATTERN ACTION [PAD]: unknown action")

        def change(r):
            m = r.setdefault("patterns", {}).setdefault(deck, {}).setdefault(code, {})
            if action == "none":
                m.pop(pattern, None)
            else:
                m[pattern] = action
            if not m:
                r["patterns"][deck].pop(code, None)
        save_conf(home, change)
    elif cmd == "set-gesture" and len(argv) == 3 and argv[1] in dict(GESTURES) and valid_action(argv[2]):
        save_conf(home, lambda r: r.setdefault("gestures", {}).__setitem__(argv[1], argv[2]))
    elif cmd == "pad" and len(argv) == 3 and argv[2] in ("on", "off"):
        def change(r):
            pads = r.setdefault("pads", {})
            if argv[2] == "on":
                pads.setdefault(argv[1], {})
            else:
                pads.pop(argv[1], None)
        save_conf(home, change)
    elif cmd == "set" and len(argv) == 3 and argv[1] in DEFAULTS:
        opt, v = argv[1], argv[2]
        allowed = {"enabled": ("on", "off"), "announce": ("on", "off"), "trackpad": ("deck", "always", "off"),
                   "trigger": TRIGGERS}[opt]
        if v not in allowed:
            sys.exit(f"{opt}: one of {', '.join(allowed)}")
        value = (v == "on") if opt in ("enabled", "announce") else v
        save_conf(home, lambda r: r.__setitem__(opt, value))
    elif cmd == "ignore" and len(argv) == 3 and argv[2] in ("on", "off"):
        def change(r):
            names = [n for n in r.get("ignore", []) if n != argv[1]]
            if argv[2] == "on":
                names.append(argv[1])
            r["ignore"] = names
        save_conf(home, change)
    elif cmd == "reset":
        def change(r):
            r.pop("keys", None)
            r.pop("gestures", None)
            r.pop("patterns", None)
            for name in list(r.get("pads", {})):
                r["pads"][name] = {}
        save_conf(home, change)
    else:
        sys.exit("usage: novaos-streamdeck run|info|layout|devices|learn|set-key|unset-key|set-pattern|set-gesture|"
                 "pad|set|ignore|reset")


try:
    main(sys.argv[1:])
except BrokenPipeError:
    pass
PY

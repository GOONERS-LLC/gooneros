#!/usr/bin/env python3
"""Nova Drop: the Nova OS side of the user's iPhone continuity app (MATE, X11).

A port of the Windows Goon Drop launcher (GoonDropLauncher.exe). There is no web
page any more: this window plus the iPhone app are the whole of Nova Drop.

  * The server (Node, backend/index.js) is the systemd user service
    goondrop.service. This app starts/stops it and shows its log.
  * This app runs in the background for the whole session (autostart with
    --background) and is the server's hands on the desktop, on 127.0.0.1:3945
    (HTTP) and 127.0.0.1:3944 (UDP mouse), as the Windows launcher was:
    media keys (MPRIS/playerctl), volume and mic mute (PipeWire/wpctl), mouse
    and typing (xdotool), clipboard, links, speech, lock/sleep/restart/off,
    PC stats and app list, "Find my PC", and yes/no prompts.
  * PC clipboard -> iPhone, and the browser tab you are on -> iPhone (handoff,
    read through the accessibility tree, like the Windows build did with UIA).
  * goon-drop-launcher FILE... sends files to the iPhone (Files menu "Scripts",
    "Open with", drag and drop onto the window).

Nova OS runs MATE on X11, so it sees clipboard changes made in any app without the keyboard focus.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("GDK_BACKEND", "x11")

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

APP_ID = "os.gooner.GoonDrop"
SERVICE = "goondrop.service"
CONTROL_PORT = 3945
UDP_PORT = 3944
HOME = Path.home()
DATA = Path(os.environ.get("GOONDROP_DATA", HOME / ".local/share/goondrop"))
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "goondrop" / "launcher.json"
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "autostart" / "goondrop-launcher.desktop"
# Caja's Scripts menu (right-click a file, Scripts, Send to Nova Drop).
NAUTILUS_SCRIPT = HOME / ".config/caja/scripts/Send to Nova Drop"
OLD_NAUTILUS_SCRIPT = HOME / ".config/caja/scripts/Send to iPhone"
# Set by the Nix package to store paths.
LAUNCHER = os.environ.get("GOONDROP_LAUNCHER", "goon-drop")
BACKEND = os.environ.get("GOONDROP_BACKEND", "")
DEFAULTS = {"start_hidden": True, "sync_clipboard": True, "share_tab": True, "notify": True,
            "default_device": "", "default_device_name": ""}

# Server log lines that are not worth a spoken notification.
QUIET = ("Nova OS PC", "Sync ", "Shutting down", "Local control command failed", "Typing on PC",
         "Laptop switched Wi-Fi", "Ports ")


# ---------------------------------------------------------------- small helpers

def load_config() -> dict:
    try:
        return {**DEFAULTS, **json.loads(CONFIG.read_text())}
    except Exception:
        return dict(DEFAULTS)


def save_config(cfg: dict) -> None:
    try:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, indent=2))
    except OSError:
        pass


def server_port() -> int:
    try:
        return int((DATA / "goondrop-port.txt").read_text().strip())
    except Exception:
        return 3941


def api(method: str, path: str, body=None, timeout: float = 3.0):
    """Call the local Nova Drop server. Returns parsed JSON (or text), raises on failure."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{server_port()}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf8", "replace")
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def run(*cmd: str, wait: bool = False, timeout: float = 5.0) -> str:
    """Run a command quietly. With wait=True return its output ('' on any failure)."""
    try:
        if wait:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass
    return ""


def notify(message: str, title: str = "Nova Drop") -> None:
    run("notify-send", "-a", "Nova Drop", "-i", "goon-drop", title, message)


def speak(text: str) -> None:
    if shutil.which("linda-speak"):
        run("linda-speak", "-w", text, wait=True, timeout=60)
    elif shutil.which("espeak-ng"):
        run("espeak-ng", text, wait=True, timeout=60)


def in_thread(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True).start()


# ---------------------------------------------------------------- input (xdotool, X11)

class Input:
    """Mouse and keys from the iPhone, through xdotool (X11)."""

    def move(self, dx: int, dy: int) -> None:
        run("xdotool", "mousemove_relative", "--", str(int(dx)), str(int(dy)))

    def click(self, kind: str) -> None:
        run("xdotool", "click", "3" if kind == "right" else "1")

    def type(self, text: str) -> None:
        if text == "{BACKSPACE}":
            run("xdotool", "key", "BackSpace")
        elif text == "{ENTER}":
            run("xdotool", "key", "Return")
        elif text:
            run("xdotool", "type", "--delay", "8", "--", text, wait=True, timeout=60)


# ---------------------------------------------------------------- media and sound

class Media:
    """What is playing (MPRIS via playerctl) and speaker/mic state (PipeWire via wpctl)."""

    SINK, SOURCE = "@DEFAULT_AUDIO_SINK@", "@DEFAULT_AUDIO_SOURCE@"

    def __init__(self) -> None:
        self._cache = (0.0, None)
        self._lock = threading.Lock()

    @staticmethod
    def _volume(target: str):
        out = run("wpctl", "get-volume", target, wait=True, timeout=2)
        m = re.search(r"Volume:\s*([\d.]+)", out)
        if m:
            return float(m.group(1)), "MUTED" in out
        return -1.0, False

    @staticmethod
    def _toggle_mute(target: str, mute=None) -> None:
        value = "toggle" if mute is None else ("1" if mute else "0")
        if not shutil.which("wpctl"):
            pa = "@DEFAULT_SINK@" if target == Media.SINK else "@DEFAULT_SOURCE@"
            run("pactl", f"set-{'sink' if target == Media.SINK else 'source'}-mute", pa, value, wait=True)
            return
        run("wpctl", "set-mute", target, value, wait=True)

    def command(self, cmd: str) -> None:
        # The phone's microphone buttons mute every microphone, as the keys do (mic-mute).
        if cmd in ("mic_toggle", "mic_mute", "mic_unmute") and shutil.which("mic-mute"):
            run("mic-mute", {"mic_toggle": "toggle", "mic_mute": "on", "mic_unmute": "off"}[cmd], wait=True)
            return
        if cmd == "mic_toggle":
            self._toggle_mute(self.SOURCE)
        elif cmd == "mic_mute":
            self._toggle_mute(self.SOURCE, True)
        elif cmd == "mic_unmute":
            self._toggle_mute(self.SOURCE, False)
        elif cmd in ("volume_mute_toggle", "volume_mute"):
            self._toggle_mute(self.SINK)
        elif cmd == "volume_mute_set":
            self._toggle_mute(self.SINK, True)
        elif cmd == "volume_unmute":
            self._toggle_mute(self.SINK, False)
        elif cmd in ("volume_up", "volume_down"):
            step = "5%+" if cmd == "volume_up" else "5%-"
            if shutil.which("wpctl"):
                run("wpctl", "set-volume", "-l", "1.0", self.SINK, step, wait=True)
            else:
                run("pactl", "set-sink-volume", "@DEFAULT_SINK@", ("+" if cmd == "volume_up" else "-") + "5%", wait=True)
        elif cmd == "media_play":
            run("playerctl", "play-pause", wait=True)
        elif cmd == "media_next":
            run("playerctl", "next", wait=True)
        elif cmd == "media_prev":
            run("playerctl", "previous", wait=True)
        with self._lock:
            self._cache = (0.0, None)

    def state(self) -> dict:
        with self._lock:
            stamp, snap = self._cache
            if snap and time.time() - stamp < 1.0:
                return snap
        out = run("playerctl", "metadata", "--format",
                  "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}", wait=True, timeout=2).strip()
        status, player, artist, title = (out.split("\t") + ["", "", "", ""])[:4]
        title = f"{artist} - {title}" if artist and title else (title or "")
        vol, vol_muted = self._volume(self.SINK)
        mic, mic_muted = self._volume(self.SOURCE)
        playing = status == "Playing" and bool(title)
        snap = {
            "available": True, "playing": playing, "notificationState": 2 if playing else 0,
            "title": title, "appName": player, "volume": vol, "volumeMuted": vol_muted,
            "micMuted": mic_muted, "micVolume": mic, "updatedAt": int(time.time() * 1000),
        }
        with self._lock:
            self._cache = (time.time(), snap)
        return snap


def beep_three_times() -> None:
    sound = next((s for s in ("/usr/share/sounds/freedesktop/stereo/bell.oga",
                              "/usr/share/sounds/freedesktop/stereo/complete.oga",
                              "/usr/share/sounds/gnome/default/alerts/glass.ogg") if os.path.exists(s)), None)
    for _ in range(3):
        if sound and shutil.which("pw-play"):
            run("pw-play", sound, wait=True)
        elif sound:
            run("paplay", sound, wait=True)
        time.sleep(0.2)


# ---------------------------------------------------------------- PC stats and apps

class Stats:
    def __init__(self) -> None:
        self._last = None

    def cpu(self) -> int:
        try:
            parts = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
            idle, total = parts[3] + parts[4], sum(parts)
            last, self._last = self._last, (idle, total)
            if last and total > last[1]:
                busy = 100 * (1 - (idle - last[0]) / (total - last[1]))
                return max(5, min(100, int(busy)))
        except Exception:
            pass
        return 15

    @staticmethod
    def ram() -> int:
        try:
            info = dict(l.split(":", 1) for l in Path("/proc/meminfo").read_text().splitlines() if ":" in l)
            total = int(info["MemTotal"].split()[0])
            avail = int(info["MemAvailable"].split()[0])
            return int(100 * (total - avail) / total)
        except Exception:
            return 45

    @staticmethod
    def battery() -> int:
        for cap in sorted(Path("/sys/class/power_supply").glob("BAT*/capacity")):
            try:
                return int(cap.read_text().strip())
            except Exception:
                pass
        return 100

    @staticmethod
    def processes() -> list:
        """The user's desktop apps (processes that have a display), biggest first."""
        uid, me, best = os.getuid(), os.getpid(), {}
        skip = {"bash", "sh", "dbus-daemon", "dbus-broker", "systemd", "gnome-shell", "Xwayland", "pipewire",
                "wireplumber", "pipewire-pulse", "at-spi-bus-launcher", "at-spi2-registryd", "gsd-xsettings",
                "ibus-daemon", "ibus-x11", "ibus-extension-gtk3", "gjs", "python3", "node", "evolution-alarm-notify",
                "xdg-desktop-portal", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk"}
        for p in Path("/proc").iterdir():
            if not p.name.isdigit() or int(p.name) == me:
                continue
            try:
                if p.stat().st_uid != uid:
                    continue
                env = (p / "environ").read_bytes()
                if b"WAYLAND_DISPLAY=" not in env and b"DISPLAY=" not in env:
                    continue
                # Apps the desktop started (not commands run in a terminal).
                ppid = (p / "stat").read_text().rsplit(")", 1)[1].split()[1]
                parent = Path(f"/proc/{ppid}/comm").read_text().strip()
                if parent not in ("systemd", "gnome-shell", "gnome-session-b", "gnome-session", "goon-launcher"):
                    continue
                name = (p / "comm").read_text().strip()
                if name in skip or name.startswith(("gsd-", "gvfs", "goa-", "tracker")):
                    continue
                mem = int((p / "statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024)
                if name not in best or mem > best[name]["memory"]:
                    best[name] = {"id": int(p.name), "name": name, "title": name, "memory": mem}
            except Exception:
                continue
        return sorted(best.values(), key=lambda x: -x["memory"])[:30]

    @staticmethod
    def kill(pid: int) -> str:
        p = Path(f"/proc/{pid}")
        if p.exists() and p.stat().st_uid == os.getuid() and pid != os.getpid():
            name = (p / "comm").read_text().strip()
            os.kill(pid, signal.SIGTERM)
            return name
        return ""


APP_ALIASES = {
    "youtube": "https://www.youtube.com", "netflix": "https://www.netflix.com",
    "chrome": "google-chrome", "edge": "microsoft-edge", "browser": "firefox",
    "notepad": "pluma", "calc": "calculator", "calculator": "goonculator",
    "cmd": "terminal", "command prompt": "terminal", "explorer": "files", "file explorer": "files",
    "taskmgr": "system monitor", "task manager": "system monitor", "word": "libreoffice writer",
    "excel": "libreoffice calc", "powerpoint": "libreoffice impress", "settings": "gooner settings",
}


def open_uri(url: str) -> bool:
    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
    except GLib.Error:
        run("xdg-open", url)
    return False


def open_app(name: str) -> str:
    """Launch an app by (spoken) name. Returns what was opened, or ''."""
    name = APP_ALIASES.get(name.strip().lower(), name.strip().lower())
    if name.startswith(("http://", "https://")):
        open_uri(name)
        return name
    apps = [a for a in Gio.AppInfo.get_all() if a.should_show()]
    for test in (lambda n: n == name, lambda n: n.startswith(name), lambda n: name in n):
        for a in apps:
            ids = (a.get_display_name() or "").lower(), (a.get_id() or "").lower().removesuffix(".desktop")
            if any(test(x) for x in ids):
                a.launch([], None)
                return a.get_display_name()
    return ""


# ---------------------------------------------------------------- handoff (browser tab -> iPhone)

BROWSERS = ("firefox", "chrom", "brave", "edge", "vivaldi", "opera")
TITLE_SUFFIXES = (" — Mozilla Firefox", " - Mozilla Firefox", " - Google Chrome", " - Chromium",
                  " - Brave", " - Microsoft Edge", " - Vivaldi", " - Opera")


def active_browser_tab():
    """(url, title) of the focused browser window's address bar, through AT-SPI."""
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None or not any(b in (app.get_name() or "").lower() for b in BROWSERS):
            continue
        for j in range(app.get_child_count()):
            frame = app.get_child_at_index(j)
            if frame is None or not frame.get_state_set().contains(Atspi.StateType.ACTIVE):
                continue
            title = frame.get_name() or ""
            for s in TITLE_SUFFIXES:
                title = title.removesuffix(s)
            queue, seen = [frame], 0
            while queue and seen < 800:
                node = queue.pop(0)
                seen += 1
                try:
                    role = node.get_role()
                    if role == Atspi.Role.ENTRY:
                        label = (node.get_name() or "").lower()
                        if "address" in label or "search or enter" in label or "location" in label:
                            text = node.get_text_iface()
                            value = Atspi.Text.get_text(text, 0, -1) if text else ""
                            return value.strip(), title
                    if role in (Atspi.Role.DOCUMENT_WEB, Atspi.Role.DOCUMENT_FRAME):
                        continue  # never walk into the page itself
                    queue.extend(c for c in (node.get_child_at_index(k) for k in range(min(node.get_child_count(), 60))) if c)
                except Exception:
                    continue
    return "", ""


# ---------------------------------------------------------------- the control port

class ControlHandler(BaseHTTPRequestHandler):
    app: "GoonDrop" = None  # set by GoonDrop

    def log_message(self, *_):
        pass

    def _send(self, obj=None) -> None:
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}
        except Exception:
            return {}

    def do_OPTIONS(self):
        self._send()

    def do_GET(self):
        a = self.app
        if self.path.startswith("/control/stats"):
            self._send({"cpu": a.stats.cpu(), "ram": a.stats.ram(), "battery": a.stats.battery()})
        elif self.path.startswith("/control/processes"):
            self._send(a.stats.processes())
        elif self.path.startswith("/control/media-state"):
            self._send(a.media.state())
        else:
            self._send({"ok": True})

    def do_POST(self):
        data, a = self._body(), self.app
        if self.path.startswith("/control/prompt"):
            GLib.idle_add(a.prompt, data.get("title", "Nova Drop"), data.get("message", ""),
                          data.get("actionType", ""), data.get("payloadId", ""))
            self._send({"ok": True})
            return
        if self.path.startswith("/control/kill"):
            try:
                name = Stats.kill(int(data.get("id")))
                if name:
                    GLib.idle_add(a.log, f"Closed {name} from the iPhone")
                self._send({"success": bool(name)})
            except Exception:
                self._send({"success": False})
            return
        self._send({"ok": True})  # answer first, as the Windows launcher did
        a.handle_packet(data)


# ---------------------------------------------------------------- the app

class GoonDrop(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.cfg = load_config()
        self.window = None
        self.compact = False
        self.server_proc = None
        self.running = False
        self.pairing = ""
        self.address = ""
        self.last_clip = None
        self.last_tab = ""
        self.recent_notes = {}
        self.input = Input()
        self.media = Media()
        self.stats = Stats()
        self.indicator = None

    # ---- start-up

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()  # keep running with the window hidden
        self.build_window()
        self.start_control_listeners()
        self.ensure_server()
        in_thread(self.follow_server_log)
        self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.clipboard.connect("owner-change", lambda *_: self.check_clipboard())
        GLib.timeout_add_seconds(2, self.check_clipboard)
        GLib.timeout_add_seconds(3, self.tick)
        in_thread(self.handoff_loop)
        self.build_indicator()
        # Right-click a file in Files, Scripts, Send to Nova Drop: on by default (and replaces the
        # old "Send to iPhone" entry). Switching it off in the window sticks.
        if not self.cfg.get("files_menu_off") and not NAUTILUS_SCRIPT.exists():
            self.set_files_menu(True)
        for sig in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.quit_app)

    def do_command_line(self, cmdline):
        args = cmdline.get_arguments()[1:]
        files = [a for a in args if not a.startswith("--")]
        if files:
            for f in files:
                path = Path(f[7:] if f.startswith("file://") else f)
                if not path.is_absolute():
                    path = Path(cmdline.get_cwd() or ".") / path
                self.send_file(str(path))
        elif "--background" in args:
            if not self.cfg["start_hidden"]:
                self.show_window()
        else:
            self.show_window()
        return 0

    # ---- the window

    def build_window(self):
        w = Gtk.ApplicationWindow(application=self, title="Nova Drop")
        w.set_default_size(560, 600)
        w.set_icon_name("goon-drop")
        w.connect("delete-event", lambda *_: (self.hide_window(), True)[1])
        w.connect("key-press-event", self.on_key)
        w.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
        w.connect("drag-data-received", self.on_drop)
        self.window = w

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
        w.add(box)

        self.status = Gtk.Label(label="Starting…", xalign=0, wrap=True, selectable=True)
        self.status.get_accessible().set_name("Status")
        box.pack_start(self.status, False, False, 0)

        self.full = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(self.full, True, True, 0)

        # Send text
        row = Gtk.Box(spacing=8)
        lbl = Gtk.Label(label="_Text:", use_underline=True)
        self.text_entry = Gtk.Entry(hexpand=True, placeholder_text="Text for your iPhone")
        self.text_entry.get_accessible().set_name("Text for iPhone")
        self.text_entry.connect("activate", lambda *_: self.send_text())
        lbl.set_mnemonic_widget(self.text_entry)
        b = Gtk.Button.new_with_mnemonic("_Send text")
        b.connect("clicked", lambda *_: self.send_text())
        for wd in (lbl, self.text_entry, b):
            row.pack_start(wd, wd is self.text_entry, True, 0)
        self.full.pack_start(row, False, False, 0)

        # The phone that everything is sent to: the default device.
        drow = Gtk.Box(spacing=8)
        dlbl = Gtk.Label(label="Send _to:", use_underline=True)
        self.device_combo = Gtk.ComboBoxText(hexpand=True)
        self.device_combo.get_accessible().set_name("Default device")
        dlbl.set_mnemonic_widget(self.device_combo)
        self.device_combo.connect("changed", self.on_device_changed)
        self.device_ids = []
        sendclip = Gtk.Button.new_with_mnemonic("Send c_lipboard")
        sendclip.connect("clicked", lambda *_: self.send_clipboard())
        for wd in (dlbl, self.device_combo, sendclip):
            drow.pack_start(wd, wd is self.device_combo, True, 0)
        self.full.pack_start(drow, False, False, 0)
        self.last_action = Gtk.Label(label="", xalign=0, wrap=True)
        self.last_action.get_accessible().set_name("Last action")
        self.full.pack_start(self.last_action, False, False, 0)

        # Buttons
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=8,
                           row_spacing=8, homogeneous=True)
        flow.set_can_focus(False)
        self.server_button = Gtk.Button.new_with_mnemonic("S_top server")
        self.server_button.connect("clicked", lambda *_: self.toggle_server())
        buttons = [
            ("Send _file", self.choose_files), ("_Ping phone", self.ping_phones),
            (None, None), ("C_ompact", self.toggle_compact), ("_Hide", self.hide_window), ("_Quit", self.quit_app),
        ]
        for label, cb in buttons:
            btn = self.server_button if label is None else Gtk.Button.new_with_mnemonic(label)
            if cb:
                btn.connect("clicked", lambda _b, f=cb: f())
            flow.add(btn)
        for child in flow.get_children():
            child.set_can_focus(False)
        self.full.pack_start(flow, False, False, 0)

        # Recent clips
        clips_label = Gtk.Label(label="_Recent clips (Enter copies)", use_underline=True, xalign=0)
        self.clips = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self.clips.get_accessible().set_name("Recent clips")
        self.clips.connect("row-activated", lambda _l, r: self.copy_clip(r.clip_text))
        clips_label.set_mnemonic_widget(self.clips)
        self.full.pack_start(clips_label, False, False, 0)
        sc = Gtk.ScrolledWindow(min_content_height=110)
        sc.add(self.clips)
        self.full.pack_start(sc, False, True, 0)

        # Options
        opts = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=8)
        opts.set_can_focus(False)
        self.autostart_check = self.option(opts, "Start at _sign-in", self.autostart_enabled(), self.set_autostart)
        self.option(opts, "Start _hidden", self.cfg["start_hidden"], lambda v: self.set_cfg("start_hidden", v))
        self.option(opts, "Sync _clipboard", self.cfg["sync_clipboard"], lambda v: self.set_cfg("sync_clipboard", v))
        self.option(opts, "Share _browser tab", self.cfg["share_tab"], lambda v: self.set_cfg("share_tab", v))
        self.option(opts, "_Notifications", self.cfg["notify"], lambda v: self.set_cfg("notify", v))
        self.option(opts, "Files _menu", NAUTILUS_SCRIPT.exists(), self.files_menu_toggled)
        for child in opts.get_children():
            child.set_can_focus(False)
        self.full.pack_start(opts, False, False, 0)

        # The log is no longer shown: the journal has it. The last thing that happened is announced
        # in the status line instead.
        self.log_buffer = Gtk.TextBuffer()

        # Compact view: status plus one button, always on top, still a drop target.
        self.normal_button = Gtk.Button.new_with_mnemonic("_Normal view")
        self.normal_button.connect("clicked", lambda *_: self.toggle_compact())
        box.pack_start(self.normal_button, False, False, 0)

        box.show_all()
        self.normal_button.hide()
        self.log("Nova Drop for Nova OS")
        self.log(f"Data: {DATA}")
        self.refresh_devices()

    def option(self, parent, label, active, on_toggle):
        c = Gtk.CheckButton.new_with_mnemonic(label)
        c.set_active(active)
        c.connect("toggled", lambda b: on_toggle(b.get_active()))
        parent.add(c)
        return c

    def on_key(self, _w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        if ev.keyval == Gdk.KEY_Escape:
            self.toggle_compact() if self.compact else self.hide_window()
            return True
        if ctrl and ev.keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.quit_app()
            return True
        if ctrl and ev.keyval in (Gdk.KEY_w, Gdk.KEY_W):
            self.hide_window()
            return True
        return False

    def show_window(self):
        self.refresh_clips()
        self.refresh_devices()
        self.window.show()
        self.window.present()
        self.status.grab_focus()
        self.status.select_region(0, 0)

    def hide_window(self):
        self.window.hide()

    def toggle_compact(self):
        self.compact = not self.compact
        self.full.set_visible(not self.compact)
        self.normal_button.set_visible(self.compact)
        self.window.set_keep_above(self.compact)
        self.window.set_opacity(0.92 if self.compact else 1.0)
        if self.compact:
            self.window.resize(260, 120)
            self.log("Compact view: drop files on it. Escape for the normal view.")
            self.normal_button.grab_focus()
        else:
            self.window.resize(560, 600)
            self.status.grab_focus()

    def log(self, message: str) -> bool:
        if not message.startswith(("[", "  ")):  # server lines are in its own journal already
            print(f"goon-drop: {message}", flush=True)
        if not hasattr(self, "log_buffer"):
            return False
        buf = self.log_buffer
        buf.insert(buf.get_end_iter(), f"[{time.strftime('%H:%M:%S')}] {message}\n")
        if buf.get_line_count() > 600:
            buf.delete(buf.get_start_iter(), buf.get_iter_at_line(100))
        if not message.startswith(("[", "  ")) and hasattr(self, "last_action"):
            self.last_action.set_text(message)
        return False

    def set_status(self):
        if self.running:
            text = f"Running. Pairing code {self.pairing or 'loading'}."
            if self.address:
                text += f" Address {self.address}."
        else:
            text = "Stopped. Turn the server on with Start server."
        if self.status.get_text() != text:
            self.status.set_text(text)
        self.server_button.set_label("S_top server" if self.running else "S_tart server")
        self.server_button.set_use_underline(True)
        if self.indicator:
            self.indicator.set_title(f"Nova Drop: {'on' if self.running else 'off'}")

    # ---- tray (when the AppIndicator extension is there)

    def build_indicator(self):
        try:
            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as AI
        except (ValueError, ImportError):
            return
        self.ai = AI
        self.indicator = AI.Indicator.new("goon-drop", "goon-drop", AI.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_status(AI.IndicatorStatus.ACTIVE)
        self.indicator.set_title("Nova Drop")
        self.rebuild_menu([])

    def rebuild_menu(self, clips):
        if not self.indicator:
            return
        menu = Gtk.Menu()

        def item(label, cb):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda *_: cb())
            menu.append(mi)

        item("Open Nova Drop", self.show_window)
        for c in clips:
            text = c.get("text", "")
            short = re.sub(r"\s+", " ", text)[:30] + ("…" if len(text) > 30 else "")
            item(f"Copy: {short}", lambda t=text: self.copy_clip(t))
        item("Send clipboard to phone", self.send_clipboard)
        item("Ping phone", self.ping_phones)
        item("Stop server" if self.running else "Start server", self.toggle_server)
        item("Quit", self.quit_app)
        menu.show_all()
        self.indicator.set_menu(menu)

    # ---- the server

    def systemd_ok(self) -> bool:
        return bool(shutil.which("systemctl")) and run("systemctl", "--user", "cat", SERVICE, wait=True) != ""

    def ensure_server(self):
        def work():
            if self.systemd_ok():
                if run("systemctl", "--user", "is-active", SERVICE, wait=True).strip() != "active":
                    GLib.idle_add(self.log, "Starting the server…")
                    run("systemctl", "--user", "start", SERVICE, wait=True, timeout=20)
            elif not self.health():
                self.start_server_directly()
        in_thread(work)

    def start_server_directly(self):
        DATA.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "GOONDROP_DATA": str(DATA), "PORT": "3941", "NODE_ENV": "production",
               "TEMP_DIR": str(DATA / "temp")}
        try:
            self.server_proc = subprocess.Popen(["node", BACKEND], cwd=str(DATA), env=env, text=True,
                                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            in_thread(self.read_lines, self.server_proc.stdout)
        except Exception as e:
            GLib.idle_add(self.log, f"Could not start the server: {e}")

    def toggle_server(self):
        def work():
            if self.running:
                if self.server_proc:
                    self.server_proc.terminate()
                    self.server_proc = None
                else:
                    run("systemctl", "--user", "stop", SERVICE, wait=True, timeout=20)
                GLib.idle_add(self.log, "Server stopped.")
            else:
                self.ensure_server()
            time.sleep(1.5)
            self.poll_server()
        in_thread(work)

    def health(self) -> bool:
        try:
            return bool(api("GET", "/api/health", timeout=1.5))
        except Exception:
            return False

    def poll_server(self):
        running = self.health()
        pairing = address = ""
        if running:
            try:
                info = api("GET", "/api/qrcode", timeout=3)
                pairing = info.get("pairingCode", "")
                m = re.match(r"https?://([^/?]+)", info.get("pairingUrl", ""))
                address = m.group(1) if m else ""
            except Exception:
                pass

        def apply():
            self.running, self.pairing, self.address = running, pairing, address
            self.set_status()
        GLib.idle_add(apply)

    def follow_server_log(self):
        if not shutil.which("journalctl"):
            return
        try:
            p = subprocess.Popen(["journalctl", "--user", "-u", SERVICE, "-f", "-n", "15", "-o", "cat"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            self.read_lines(p.stdout, notify_after=time.time() + 3)
        except Exception:
            pass

    def read_lines(self, stream, notify_after=0.0):
        for line in stream:
            line = line.rstrip()
            if not line or line.startswith("[UDP-DISCOVERY]"):
                continue
            GLib.idle_add(self.log, line)
            if "[NOTIFY]" in line and time.time() > notify_after:
                self.server_notification(line.split("[NOTIFY]", 1)[1].strip())

    def server_notification(self, msg: str):
        if not self.cfg["notify"] or any(q in msg for q in QUIET):
            return
        now = time.time()
        if now - self.recent_notes.get(msg, 0) < 5:
            return
        self.recent_notes[msg] = now
        notify(msg)

    def tick(self):
        in_thread(self.poll_server)
        if self.window.get_visible():
            self.refresh_clips()
        elif self.indicator and int(time.time()) % 15 < 3:
            self.refresh_clips()
        return True

    # ---- iPhone actions

    def post(self, path, body, ok_msg=None, fail_msg="Nova Drop is not running. Start the server first."):
        def work():
            try:
                api("POST", path, body, timeout=10)
                if ok_msg:
                    GLib.idle_add(self.log, ok_msg)
                return True
            except Exception as e:
                GLib.idle_add(self.log, f"{fail_msg} ({e})")
                notify(fail_msg)
                return False
        in_thread(work)

    # ---- default device

    def target(self) -> dict:
        """The device id the server should send to. Empty means every paired phone."""
        return {"deviceId": self.cfg.get("default_device", "")} if self.cfg.get("default_device") else {}

    def refresh_devices(self):
        def work():
            try:
                devices = api("GET", "/api/internal/devices", timeout=2)
                devices = devices if isinstance(devices, list) else []
            except Exception:
                devices = []
            GLib.idle_add(self.show_devices, devices)
        in_thread(work)

    def show_devices(self, devices):
        self._loading_devices = True
        self.device_combo.remove_all()
        self.device_ids = [""]
        self.device_combo.append_text("All paired phones")
        for d in devices:
            self.device_ids.append(d.get("id", ""))
            state = "" if d.get("online") else " (offline)"
            self.device_combo.append_text(f"{d.get('name', 'Phone')}{state}")
        saved = self.cfg.get("default_device", "")
        if saved and saved not in self.device_ids:
            # The saved phone is not listed (server just started): keep it, and show its name.
            self.device_ids.append(saved)
            self.device_combo.append_text(self.cfg.get("default_device_name") or "Saved phone")
        elif not saved and len(devices) == 1:
            # One paired phone: it is the default without asking.
            saved = devices[0].get("id", "")
            self.cfg["default_device"] = saved
            self.cfg["default_device_name"] = devices[0].get("name", "")
            save_config(self.cfg)
        idx = self.device_ids.index(saved) if saved in self.device_ids else 0
        self.device_combo.set_active(idx)
        self._loading_devices = False
        return False

    def on_device_changed(self, combo):
        if getattr(self, "_loading_devices", False):
            return
        i = combo.get_active()
        if i < 0 or i >= len(self.device_ids):
            return
        self.cfg["default_device"] = self.device_ids[i]
        self.cfg["default_device_name"] = combo.get_active_text() or ""
        save_config(self.cfg)
        say_name = self.cfg["default_device_name"] if self.device_ids[i] else "all paired phones"
        self.log(f"Sending to {say_name}.")

    def send_clipboard(self):
        """Send what is on the clipboard to the default device."""
        def got(_cb, text):
            if not text or not text.strip():
                notify("The clipboard is empty.")
                return
            in_thread(lambda: self._push_text(text))
        self.clipboard.request_text(got)

    def _push_text(self, text: str):
        try:
            api("POST", "/api/internal/clipboard", {"text": text, **self.target()})
            name = self.cfg.get("default_device_name") or "your phone"
            GLib.idle_add(self.log, f"Sent to {name}.")
            notify(f"Sent to {name}.")
        except Exception:
            notify("Nova Drop is not running. Start the server first.")

    def send_text(self):
        text = self.text_entry.get_text().strip()
        if not text:
            self.text_entry.grab_focus()
            return

        def work():
            try:
                api("POST", "/api/internal/clipboard", {"text": text, **self.target()})
                GLib.idle_add(self.text_entry.set_text, "")
                name = self.cfg.get("default_device_name") or "your phone"
                GLib.idle_add(self.log, f"Text sent to {name}.")
                notify(f"Text sent to {name}.")
            except Exception:
                notify("Nova Drop is not running. Start the server first.")
        in_thread(work)

    def send_file(self, path: str):
        if not os.path.isfile(path):
            notify(f"Not a file: {os.path.basename(path)}")
            return
        name = os.path.basename(path)

        def work():
            try:
                api("POST", "/api/internal/send-file", {"filePath": path, **self.target()}, timeout=30)
                GLib.idle_add(self.log, f"Sent {name} to iPhone.")
                notify(f"Sending {name} to iPhone.")
            except Exception as e:
                GLib.idle_add(self.log, f"Could not send {name}: {e}")
                notify("Nova Drop is not running. Start the server first.")
        in_thread(work)

    def choose_files(self):
        d = Gtk.FileChooserNative.new("Send to iPhone", self.window, Gtk.FileChooserAction.OPEN, "_Send", "_Cancel")
        d.set_select_multiple(True)
        if d.run() == Gtk.ResponseType.ACCEPT:
            for f in d.get_filenames():
                self.send_file(f)
        d.destroy()

    def on_drop(self, _w, _ctx, _x, _y, data, _info, _time):
        for uri in data.get_uris() or []:
            path = GLib.filename_from_uri(uri)[0] if uri.startswith("file://") else None
            if path:
                self.send_file(path)

    def ping_phones(self):
        self.post("/api/internal/ping-phones", {}, ok_msg="Pinged your phone.")

    def refresh_clips(self):
        def work():
            try:
                clips = api("GET", "/api/internal/clipboard-history", timeout=2)
                clips = clips if isinstance(clips, list) else []
            except Exception:
                clips = []
            GLib.idle_add(self.show_clips, clips)
        in_thread(work)

    def show_clips(self, clips):
        texts = [c.get("text", "") for c in clips]
        if texts == getattr(self, "_shown_clips", None):
            return
        self._shown_clips = texts
        for row in self.clips.get_children():
            self.clips.remove(row)
        for c in clips:
            text = c.get("text", "")
            row = Gtk.ListBoxRow()
            row.clip_text = text
            short = re.sub(r"\s+", " ", text)
            short = short[:80] + ("…" if len(short) > 80 else "")
            src = c.get("sourceDeviceName", "")
            row.add(Gtk.Label(label=f"{short}  ({src})" if src else short, xalign=0))
            self.clips.add(row)
        if not clips:
            row = Gtk.ListBoxRow(activatable=False)
            row.clip_text = ""
            row.add(Gtk.Label(label="No clips yet", xalign=0))
            self.clips.add(row)
        self.clips.show_all()
        self.rebuild_menu(clips)

    def copy_clip(self, text):
        if text:
            self.set_clipboard(text)
            notify("Copied.")

    # ---- clipboard

    def set_clipboard(self, text: str) -> bool:
        self.last_clip = text
        self.clipboard.set_text(text, -1)
        self.clipboard.store()
        return False

    def check_clipboard(self):
        self.clipboard.request_text(self.on_clip_text)
        return True

    def on_clip_text(self, _cb, text):
        if text is None or text == self.last_clip:
            return
        first = self.last_clip is None
        self.last_clip = text
        if first or not text.strip() or not self.cfg["sync_clipboard"] or not self.running:
            return
        in_thread(lambda: api("POST", "/api/internal/clipboard", {"text": text, **self.target()}))

    # ---- handoff

    def handoff_loop(self):
        while True:
            time.sleep(3)
            if not (self.cfg["share_tab"] and self.running):
                continue
            try:
                url, title = active_browser_tab()
            except Exception:
                continue
            if url and not url.startswith(("http://", "https://")) and "." in url and " " not in url:
                url = "https://" + url
            if url.startswith(("http://", "https://")) and url != self.last_tab:
                self.last_tab = url
                try:
                    api("POST", "/api/internal/handoff", {"url": url, "title": title}, timeout=2)
                except Exception:
                    pass

    # ---- commands from the server (port 3945/3944)

    def start_control_listeners(self):
        ControlHandler.app = self
        try:
            self.httpd = ThreadingHTTPServer(("127.0.0.1", CONTROL_PORT), ControlHandler)
            self.httpd.daemon_threads = True
            in_thread(self.httpd.serve_forever)
        except OSError as e:
            self.log(f"Control port {CONTROL_PORT} is busy: {e}")
        in_thread(self.udp_loop)

    def udp_loop(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", UDP_PORT))
        except OSError as e:
            GLib.idle_add(self.log, f"Mouse port {UDP_PORT} is busy: {e}")
            return
        while True:
            try:
                p = json.loads(s.recv(4096))
                if p.get("type") == "mouse_move":
                    self.input.move(p.get("dx", 0), p.get("dy", 0))
                elif p.get("type") == "mouse_click":
                    self.input.click(p.get("clickType", "left"))
            except Exception:
                continue

    def handle_packet(self, d: dict):
        t = d.get("type", "")
        if t == "mouse_move":
            self.input.move(d.get("dx", 0), d.get("dy", 0))
        elif t == "mouse_click":
            self.input.click(d.get("clickType", "left"))
        elif t == "media":
            self.media.command(d.get("command", ""))
        elif t == "keyboard":
            self.input.type(d.get("command", ""))
        elif t == "set_clipboard":
            GLib.idle_add(self.set_clipboard, d.get("text", ""))
        elif t == "speak":
            speak(d.get("text", ""))
        elif t == "open_app":
            name = d.get("name", "")
            opened = []
            GLib.idle_add(lambda: opened.append(open_app(name)) or False)
            time.sleep(0.5)
            GLib.idle_add(self.log, f"Opened {opened[0]} from the iPhone" if opened and opened[0]
                          else f"No app called {name}")
        elif t == "lock_pc":
            run("loginctl", "lock-session")
        elif t == "sleep_pc":
            run("systemctl", "suspend")
        elif t in ("shutdown_pc", "restart_pc"):
            word = "Shutting down" if t == "shutdown_pc" else "Restarting"
            notify(f"{word} in 3 seconds, from your iPhone.")
            time.sleep(3)
            run("systemctl", "poweroff" if t == "shutdown_pc" else "reboot")
        elif t == "update_pc":
            pass  # Nova OS updates through nixos-rebuild; the iPhone's update button does nothing here.
        elif t == "open_url":
            url = (d.get("url") or "").strip()
            if url.startswith(("http://", "https://")):
                GLib.idle_add(open_uri, url)
                GLib.idle_add(self.log, f"Handoff from iPhone: {url}")
                notify("Opening the link from your iPhone.")
            else:
                GLib.idle_add(self.log, "Ignored a link that is not a web address.")
        elif t == "ping_pc":
            notify("Your iPhone is looking for this PC.", "Find my PC")
            beep_three_times()
            speak("I'm right here. Your iPhone is pinging this PC.")

    def prompt(self, title, message, action, payload_id):
        d = Gtk.MessageDialog(transient_for=self.window if self.window.get_visible() else None,
                              modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.YES_NO, text=title or "Nova Drop")
        d.format_secondary_text(f"{message}\n\nDo you want to {action} this?")
        d.set_keep_above(True)
        answer = d.run()
        d.destroy()
        if answer == Gtk.ResponseType.YES:
            in_thread(lambda: api("POST", "/api/push/action",
                                  {"action": action, "deviceId": "local-windows-pc", "payloadId": payload_id}))
        return False

    # ---- settings

    def set_cfg(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

    def autostart_enabled(self) -> bool:
        try:
            return "Hidden=true" not in AUTOSTART.read_text()
        except OSError:
            return os.path.exists("/etc/xdg/autostart/goondrop-launcher.desktop")

    def set_autostart(self, on: bool):
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=Nova Drop\n"
                             f"Exec={LAUNCHER} --background\nIcon=goon-drop\nNoDisplay=true\n"
                             f"X-GNOME-Autostart-enabled={'true' if on else 'false'}\n"
                             + ("" if on else "Hidden=true\n"))
        self.log("Starts at sign-in." if on else "No longer starts at sign-in.")

    def files_menu_toggled(self, on: bool):
        self.cfg["files_menu_off"] = not on
        save_config(self.cfg)
        self.set_files_menu(on)

    def set_files_menu(self, on: bool):
        try:
            if on:
                NAUTILUS_SCRIPT.parent.mkdir(parents=True, exist_ok=True)
                NAUTILUS_SCRIPT.write_text(f'#!/bin/sh\nexec {LAUNCHER} "$@"\n')
                NAUTILUS_SCRIPT.chmod(0o755)
                self.log("Files: right-click, Scripts, Send to Nova Drop.")
                if OLD_NAUTILUS_SCRIPT.exists():
                    OLD_NAUTILUS_SCRIPT.unlink()
            else:
                for f in (NAUTILUS_SCRIPT, OLD_NAUTILUS_SCRIPT):
                    if f.exists():
                        f.unlink()
        except OSError as e:
            self.log(f"Could not change the Files menu: {e}")

    def quit_app(self, *_):
        if self.server_proc:
            self.server_proc.terminate()
        self.quit()
        return False


def main() -> int:
    GLib.set_prgname("goon-drop")
    GLib.set_application_name("Nova Drop")
    return GoonDrop().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())

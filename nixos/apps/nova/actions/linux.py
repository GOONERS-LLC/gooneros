"""Nova OS (NixOS, MATE on X11) versions of the actions that call Windows APIs.

actions/__init__.py imports this last: OVERRIDES replaces the Windows handlers and
DROPPED removes actions with no use on Nova OS (power plans, restore points, the
Windows Magnifier, winget). Tool declarations for dropped actions are removed too.
"""

import datetime
import os
import platform
import shutil
import subprocess
import time

import psutil

from actions.confirmation import ask_confirmation


def _run(cmd, timeout=15):
    """Run a command and return (exit code, stdout + stderr text)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]} is not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]} timed out"


def _notify(title, body):
    subprocess.Popen(["notify-send", "-a", "Nova", title, body])
    subprocess.Popen(["linda-speak", "-w", f"{title}. {body}"])


# ── Volume, brightness, power ───────────────────────────────────────────────

def set_volume(level):
    level = max(0, min(150, int(level)))
    code, out = _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{level}%"])
    return f"Volume set to {level}%." if code == 0 else f"Couldn't set volume: {out}"


def get_volume():
    code, out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if code != 0:
        return f"Couldn't read volume: {out}"
    # "Volume: 0.45 [MUTED]"
    parts = out.split()
    level = round(float(parts[1]) * 100) if len(parts) > 1 else 0
    muted = " and muted" if "MUTED" in out else ""
    return f"Volume is at {level}%{muted}."


def set_brightness(level):
    level = max(1, min(100, int(level)))
    code, out = _run(["nova-brightness", "set", str(int(level))])
    return f"Brightness set to {level}%." if code == 0 else f"Couldn't set brightness: {out}"


def get_system_info():
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    info = f"CPU is at {cpu}%. Memory: {mem.percent}% used of {round(mem.total / 1024**3, 1)} GB. "
    battery = psutil.sensors_battery()
    if battery:
        info += f"Battery at {round(battery.percent)}%"
        info += " and charging." if battery.power_plugged else "."
    else:
        info += "No battery detected."
    return info + f" Nova OS, Linux {platform.release()}."


_pending_power = None


def _power_later(action, delay_seconds):
    global _pending_power
    delay = max(0, int(delay_seconds))
    # A transient user timer, so "cancel shutdown" can stop it.
    _run(["systemctl", "--user", "stop", "nova-power.timer"])
    code, out = _run(["systemd-run", "--user", "--unit=nova-power", f"--on-active={delay}s",
                      "systemctl", action])
    _pending_power = action if code == 0 else None
    return code, out


def shutdown_pc(delay_seconds=60):
    code, out = _power_later("poweroff", delay_seconds)
    if code:
        return f"Couldn't schedule shutdown: {out}"
    return f"Shutting down in {delay_seconds} seconds. Say 'cancel shutdown' to abort."


def restart_pc(delay_seconds=60):
    code, out = _power_later("reboot", delay_seconds)
    return f"Restarting in {delay_seconds} seconds." if code == 0 else f"Couldn't schedule restart: {out}"


def cancel_shutdown():
    _run(["systemctl", "--user", "stop", "nova-power.timer"])
    return "Shutdown cancelled."


def lock_pc():
    for cmd in (["mate-screensaver-command", "--lock"], ["loginctl", "lock-session"]):
        if _run(cmd)[0] == 0:
            return "Locking your PC."
    return "Couldn't lock the screen."


def _playerctl(verb, done):
    code, out = _run(["playerctl", verb])
    return done if code == 0 else f"No media player answered: {out}"


def media_play_pause():
    return _playerctl("play-pause", "Toggled play/pause.")


def media_next():
    return _playerctl("next", "Skipped to next track.")


def media_previous():
    return _playerctl("previous", "Went back to previous track.")


def media_stop():
    return _playerctl("stop", "Stopped media playback.")


def get_now_playing():
    code, out = _run(["playerctl", "metadata", "--format", "{{status}}: {{title}} by {{artist}}"])
    return out if code == 0 and out else "Nothing is playing."


def set_app_volume(app_name, level):
    """Set one app's volume through PulseAudio's sink inputs (PipeWire answers these)."""
    code, out = _run(["pactl", "-f", "json", "list", "sink-inputs"])
    if code:
        return f"Couldn't list playing apps: {out}"
    import json
    level = max(0, min(150, int(level)))
    hits = []
    for s in json.loads(out or "[]"):
        props = s.get("properties", {})
        name = " ".join(str(props.get(k, "")) for k in
                        ("application.name", "application.process.binary", "media.name"))
        if app_name.lower() in name.lower():
            _run(["pactl", "set-sink-input-volume", str(s["index"]), f"{level}%"])
            hits.append(props.get("application.name", app_name))
    if not hits:
        return f"{app_name} isn't playing any sound right now."
    return f"Set {', '.join(sorted(set(hits)))} to {level}%."


def get_audio_devices():
    code, out = _run(["wpctl", "status"])
    return out[:1500] if code == 0 else f"Couldn't list audio devices: {out}"


def get_display_info():
    code, out = _run(["xrandr", "--current"])
    if code:
        return f"Couldn't read displays: {out}"
    lines = [l for l in out.splitlines() if " connected" in l]
    return "Displays: " + "; ".join(lines) if lines else "No displays found."


# ── Apps ────────────────────────────────────────────────────────────────────

def _desktop_apps():
    from gi.repository import Gio
    return [a for a in Gio.AppInfo.get_all() if a.should_show()]


def launch_app(app_name):
    from difflib import SequenceMatcher
    key = app_name.lower().strip()
    aliases = {"file explorer": "caja", "files": "caja", "file manager": "caja",
               "notepad": "pluma", "text editor": "pluma", "terminal": "mate-terminal",
               "browser": "google chrome", "chrome": "google chrome", "music": "spotify",
               "calculator": "goonculator", "settings": "control center"}
    key = aliases.get(key, key)
    best, score = None, 0.0
    for app in _desktop_apps():
        names = [app.get_display_name().lower(), (app.get_id() or "").lower().removesuffix(".desktop")]
        for n in names:
            s = 1.0 if n == key else 0.9 if key in n else SequenceMatcher(None, key, n).ratio()
            if s > score:
                best, score = app, s
    if best and score > 0.55:
        best.launch([], None)
        return f"Opened {best.get_display_name()}."
    if shutil.which(key.split()[0]):
        subprocess.Popen(key.split(), start_new_session=True)
        return f"Opened {app_name}."
    return f"Couldn't find an app called '{app_name}'. It might not be installed."


def list_installed_apps():
    names = sorted({a.get_display_name() for a in _desktop_apps()})
    return f"{len(names)} apps: " + ", ".join(names)


def list_startup_programs():
    dirs = [os.path.expanduser("~/.config/autostart"), "/etc/xdg/autostart"]
    found = []
    for d in dirs:
        if os.path.isdir(d):
            found += [f.removesuffix(".desktop") for f in os.listdir(d) if f.endswith(".desktop")]
    return "Startup programs: " + ", ".join(sorted(set(found))) if found else "No startup programs."


# ── Windows on screen (wmctrl and xdotool) ─────────────────────────────────

def _windows():
    code, out = _run(["wmctrl", "-l"])
    result = []
    for line in out.splitlines() if code == 0 else []:
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[1] != "-1":
            result.append((parts[0], parts[3]))
    return result


def _find_window(title):
    if not title:
        code, out = _run(["xdotool", "getactivewindow"])
        if code:
            return None, None
        wid = hex(int(out))
        code, name = _run(["xdotool", "getwindowname", out])
        return wid, name
    from difflib import SequenceMatcher
    q = title.lower()
    wins = _windows()
    for wid, name in wins:
        if q in name.lower():
            return wid, name
    scored = sorted(((SequenceMatcher(None, q, n.lower()).ratio(), w, n) for w, n in wins), reverse=True)
    if scored and scored[0][0] > 0.4:
        return scored[0][1], scored[0][2]
    return None, None


def minimize_window(window_title=None):
    wid, name = _find_window(window_title)
    if not wid:
        return f"Couldn't find a window matching '{window_title}'."
    _run(["xdotool", "windowminimize", str(int(wid, 16))])
    return f"Minimized {name}."


def maximize_window(window_title=None):
    wid, name = _find_window(window_title)
    if not wid:
        return f"Couldn't find a window matching '{window_title}'."
    _run(["wmctrl", "-i", "-r", wid, "-b", "add,maximized_vert,maximized_horz"])
    return f"Maximized {name}."


def close_window(window_title=None):
    wid, name = _find_window(window_title)
    if not wid:
        return f"Couldn't find a window matching '{window_title}'."
    _run(["wmctrl", "-i", "-c", wid])
    return f"Closed {name}."


def switch_window(window_title):
    wid, name = _find_window(window_title)
    if not wid:
        return f"Couldn't find a window matching '{window_title}'."
    _run(["wmctrl", "-i", "-a", wid])
    return f"Switched to {name}."


def snap_window(direction, window_title=None):
    wid, name = _find_window(window_title)
    if not wid:
        return f"Couldn't find a window matching '{window_title}'."
    code, out = _run(["xdotool", "getdisplaygeometry"])
    w, h = (int(v) for v in out.split()) if code == 0 else (1920, 1080)
    x = 0 if direction == "left" else w // 2
    _run(["wmctrl", "-i", "-r", wid, "-b", "remove,maximized_vert,maximized_horz"])
    _run(["wmctrl", "-i", "-r", wid, "-e", f"0,{x},0,{w // 2},{h}"])
    return f"Snapped {name} to the {direction}."


# ── Keyboard ───────────────────────────────────────────────────────────────

_KEY_NAMES = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "shift": "shift",
              "win": "super", "windows": "super", "super": "super", "cmd": "super",
              "enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape",
              "tab": "Tab", "space": "space", "backspace": "BackSpace", "delete": "Delete",
              "del": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
              "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
              "printscreen": "Print", "insert": "Insert"}


def type_text(text):
    code, out = _run(["xdotool", "type", "--delay", "8", "--", text], timeout=120)
    return f"Typed {len(text)} characters." if code == 0 else f"Couldn't type: {out}"


def press_keys(keys):
    combos = []
    for combo in keys.replace(" ", "").split(","):
        parts = [_KEY_NAMES.get(p.lower(), p if len(p) > 1 else p.lower()) for p in combo.split("+") if p]
        combos.append("+".join(parts))
    code, out = _run(["xdotool", "key", "--clearmodifiers", *combos])
    return f"Pressed {keys}." if code == 0 else f"Couldn't press {keys}: {out}"


# ── Files and clipboard ────────────────────────────────────────────────────

def open_folder(path):
    full = os.path.expanduser(os.path.expandvars(path))
    if not os.path.exists(full):
        return f"Folder not found: {path}"
    subprocess.Popen(["caja", full], start_new_session=True)
    return f"Opened {full}."


def open_file_explorer(path=None):
    return open_folder(path or "~")


def open_path(path):
    full = os.path.expanduser(path)
    if not os.path.exists(full):
        return f"Not found: {path}"
    subprocess.Popen(["xdg-open", full], start_new_session=True)
    return f"Opened {os.path.basename(full)}."


def find_files(query, directory=None):
    base = os.path.expanduser(directory or "~")
    hits = []
    q = query.lower()
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            if q in f.lower():
                hits.append(os.path.join(root, f))
                if len(hits) >= 20:
                    break
        if len(hits) >= 20:
            break
    if not hits:
        return f"No files matching '{query}' in {base}."
    return f"Found {len(hits)} files:\n" + "\n".join(hits)


def copy_to_clipboard(text):
    p = subprocess.Popen(["xclip", "-selection", "clipboard"], stdin=subprocess.PIPE)
    p.communicate(text.encode())
    return "Copied to clipboard."


def read_clipboard():
    code, out = _run(["xclip", "-selection", "clipboard", "-o"])
    return f"Clipboard: {out}" if code == 0 and out else "The clipboard is empty."


def list_drives():
    lines = []
    for p in psutil.disk_partitions():
        if p.mountpoint.startswith(("/nix/store", "/run", "/boot")):
            continue
        u = psutil.disk_usage(p.mountpoint)
        lines.append(f"{p.mountpoint} ({p.fstype}): {round(u.free / 1024**3, 1)} GB free of "
                     f"{round(u.total / 1024**3, 1)} GB")
    return "\n".join(lines) or "No drives found."


def get_storage_usage(drive=""):
    path = os.path.expanduser(drive or "/")
    u = psutil.disk_usage(path)
    return (f"{path}: {round(u.used / 1024**3, 1)} GB used, {round(u.free / 1024**3, 1)} GB free "
            f"of {round(u.total / 1024**3, 1)} GB ({u.percent}% full).")


def empty_recycle_bin():
    code, out = _run(["gio", "trash", "--empty"])
    return "Emptied the trash." if code == 0 else f"Couldn't empty the trash: {out}"


def get_system_uptime():
    secs = int(time.time() - psutil.boot_time())
    return f"Up for {secs // 86400} days, {secs % 86400 // 3600} hours, {secs % 3600 // 60} minutes."


# ── Shell ──────────────────────────────────────────────────────────────────

def run_command(command, shell="bash"):
    try:
        r = subprocess.run(["bash", "-lc", command], capture_output=True, text=True, timeout=30)
        out = (r.stdout + r.stderr).strip()
        return out[:3000] if out else f"Done (exit code {r.returncode})."
    except subprocess.TimeoutExpired:
        return "The command took longer than 30 seconds and was stopped."


def list_services(status="running"):
    state = {"running": "running", "stopped": "exited"}.get(status, "")
    cmd = ["systemctl", "--user", "list-units", "--type=service", "--no-pager", "--plain", "--no-legend"]
    if state:
        cmd.append(f"--state={state}")
    code, out = _run(cmd)
    names = [l.split()[0] for l in out.splitlines() if l.strip()]
    return f"{len(names)} user services: " + ", ".join(names[:30])


def _service(verb, name):
    code, out = _run(["systemctl", "--user", verb, name])
    return f"{verb.capitalize()}ed {name}." if code == 0 else f"Couldn't {verb} {name}: {out}"


def restart_service(service_name):
    return _service("restart", service_name)


def start_service(service_name):
    return _service("start", service_name)


def stop_service(service_name):
    return _service("stop", service_name)


# ── Timers, reminders, network ─────────────────────────────────────────────

def create_timer(minutes, label=""):
    label = label or f"Timer ({minutes} min)"
    subprocess.Popen(["bash", "-c", 'sleep "$1"; notify-send -u critical -a Nova "Nova timer" "$2 is done"; '
                      'linda-speak -w "$2 is done"', "nova-timer", str(int(float(minutes) * 60)), label],
                     start_new_session=True)
    return f"Timer set for {minutes} minutes."


def get_public_ip():
    import requests
    try:
        ip = requests.get("https://api.ipify.org", timeout=10).text.strip()
        return f"Your public IP is {ip}."
    except Exception as e:
        return f"Couldn't get public IP: {e}"


_awake = None


def keep_awake(minutes=60):
    global _awake
    stop_keeping_awake()
    _awake = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=Nova",
                               "--why=Asked to keep awake", "sleep", str(int(minutes) * 60)])
    return f"Keeping the PC awake for {minutes} minutes."


def stop_keeping_awake():
    global _awake
    if _awake and _awake.poll() is None:
        _awake.terminate()
    _awake = None
    return "The PC can sleep again."


def get_battery_report():
    b = psutil.sensors_battery()
    if not b:
        return "No battery detected."
    left = "" if b.power_plugged or b.secsleft < 0 else f", about {b.secsleft // 3600}h {b.secsleft % 3600 // 60}m left"
    return f"Battery at {round(b.percent)}%{' and charging' if b.power_plugged else ''}{left}."


def pick_color():
    code, out = _run(["zenity", "--color-selection", "--title=Nova colour picker"], timeout=300)
    return f"You picked {out}." if code == 0 else "No colour picked."


OVERRIDES = {f.__name__: f for f in (
    set_volume, get_volume, set_brightness, get_system_info,
    shutdown_pc, restart_pc, cancel_shutdown, lock_pc,
    media_play_pause, media_next, media_previous, media_stop,
    get_now_playing, set_app_volume, get_audio_devices, get_display_info,
    launch_app, list_installed_apps, list_startup_programs,
    minimize_window, maximize_window, close_window, switch_window, snap_window,
    type_text, press_keys,
    open_folder, find_files, copy_to_clipboard, read_clipboard,
    list_drives, get_storage_usage, empty_recycle_bin, get_system_uptime,
    run_command, list_services, restart_service, start_service, stop_service,
    create_timer, get_public_ip, keep_awake, stop_keeping_awake, get_battery_report,
    pick_color,
)}

# Nothing on Nova OS for these to drive: NixOS installs apps from the system config,
# and power plans, restore points, cleanmgr, the Magnifier and window
# transparency are Windows features.
DROPPED = {
    "run_powershell", "install_app", "uninstall_app",
    "set_power_plan", "get_power_plan", "create_restore_point", "disk_cleanup",
    "manage_startup_app", "toggle_magnifier", "set_magnifier_zoom",
    "set_window_transparency", "save_window_layout", "restore_window_layout", "list_layouts",
}

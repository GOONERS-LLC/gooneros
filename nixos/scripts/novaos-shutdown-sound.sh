#!/usr/bin/env bash
# Plays the start-up sound when the computer shuts down or restarts.
# It runs in your session from sign-in and asks the system (logind) to wait a moment before powering
# off. When shutdown starts, logind tells it, the sound plays while the sound system is still up, and
# then the shutdown carries on. The wait is capped at 10 seconds (/etc/systemd/logind.conf.d).
# One copy per session (the lock is held for as long as it runs).
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/novaos-shutdown-sound.lock"
flock -n 9 || exit 0
exec python3 - <<'PY'
import os, subprocess
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
state = {"fd": None}

def take_lock():
    reply, fds = bus.call_with_unix_fd_list_sync(
        "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
        "Inhibit", GLib.Variant("(ssss)", ("shutdown", "Nova OS", "Shutdown sound", "delay")),
        GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, -1, None, None)
    state["fd"] = fds.get(reply.unpack()[0])

def release():
    if state["fd"] is not None:
        os.close(state["fd"])
        state["fd"] = None

played = {"at": 0.0}

def play():
    """Play the sound once per shutdown, whichever of the two triggers comes first."""
    import time
    if time.monotonic() - played["at"] < 30:
        return
    played["at"] = time.monotonic()
    try:
        subprocess.run(["novaos-startup-sound", "--shutdown"], timeout=9)
    except Exception:
        pass

def on_signal(_conn, _sender, _path, _iface, _signal, params):
    going_down = params.unpack()[0]
    if going_down:
        play()
        release()
    else:
        take_lock()          # shutdown was cancelled: be ready for the next one

bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForShutdown",
                     "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, on_signal)

# GNOME ends the session before the system shuts down: it stops this helper (SIGTERM) first, so
# logind's PrepareForShutdown never reached it and no sound played. Play on the stop signal too,
# while the sound server is still up. A plain log out plays it as well, which is fine.
loop = GLib.MainLoop()

def on_stop():
    play()
    release()
    loop.quit()
    return GLib.SOURCE_REMOVE

import signal
try:
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix
    add_signal = GLibUnix.signal_add
except Exception:
    add_signal = GLib.unix_signal_add
for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
    add_signal(GLib.PRIORITY_HIGH, sig, on_stop)
take_lock()
loop.run()
PY

#!/usr/bin/env bash
# Linda reads notifications: every notification shown on the desktop ("app: title. text") is
# spoken through Linda (linda-speak). Quiet while Do Not Disturb is on, or when switched off in
# Nova Settings, Accessibility (~/.config/nova-os/notify-speak.off).
# Runs in the session from sign-in (/etc/xdg/autostart/novaos-notify-speak.desktop).
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/novaos-notify-speak.lock"
flock -n 9 || exit 0
exec python3 - <<'PY'
import os, queue, re, subprocess, threading, time
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
OFF = os.path.expanduser("~/.config/nova-os/notify-speak.off")

def quiet():
    try:
        out = subprocess.run(["dconf", "read", "/org/mate/notification-daemon/do-not-disturb"],
                             capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    return out == "true" or os.path.exists(OFF)
recent = []

def clean(text):
    text = re.sub(r"<[^>]+>", "", text or "")              # notification markup
    return re.sub(r"\s+", " ", text).strip()

def speak(app, summary, body):
    if quiet():                                           # Do Not Disturb, or switched off
        return
    parts = [p for p in (clean(summary), clean(body)) if p]
    if not parts:
        return
    text = ". ".join(parts)
    # Sender names that mean nothing to you ("notify-send" is the tool Nova OS's own scripts use).
    if app and clean(app).lower() not in NO_NAME and clean(app).lower() not in text.lower():
        text = f"{clean(app)}: {text}"
    if text in recent:                                     # the same notice twice in a row
        return
    recent.append(text); del recent[:-5]
    pending.put(text[:400])

def speaker():
    # One at a time, in order; notifications arriving together are said together, so none is lost.
    while True:
        texts = [pending.get()]
        time.sleep(0.4)
        while not pending.empty():
            texts.append(pending.get())
        try:
            subprocess.run(os.environ.get("NOVAOS_SAY", "linda-speak --").split()
                           + [". ".join(texts)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass

pending = queue.Queue()
NO_NAME = {"notify-send", "notify_send", "novaos", "zenity", "python3", "bash", "sh", "gnome-shell", "mate-notification-daemon", ""}
threading.Thread(target=speaker, daemon=True).start()

def on_message(_conn, message, incoming):
    try:
        if (message.get_message_type() == Gio.DBusMessageType.METHOD_CALL
                and message.get_interface() == "org.freedesktop.Notifications"
                and message.get_member() == "Notify"):
            args = message.get_body().unpack()
            GLib.idle_add(speak, args[0], args[3], args[4])
        elif (message.get_message_type() == Gio.DBusMessageType.METHOD_CALL
                and message.get_interface() in ("org.gtk.Notifications", "org.freedesktop.portal.Notification")
                and message.get_member() == "AddNotification"):
            args = message.get_body().unpack()          # (app id, notification id, {title, body, ...})
            data = args[-1] if isinstance(args[-1], dict) else {}
            app = args[0].split(".")[-1] if message.get_interface() == "org.gtk.Notifications" else ""
            GLib.idle_add(speak, app, data.get("title", ""), data.get("body", ""))
    except Exception:
        pass
    return None   # a monitor only listens

# Become a monitor of the session bus for notification calls only.
bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Monitoring",
              "BecomeMonitor",
              GLib.Variant("(asu)", (["type='method_call',interface='org.freedesktop.Notifications',member='Notify'",
                                       "type='method_call',interface='org.gtk.Notifications',member='AddNotification'",
                                       "type='method_call',interface='org.freedesktop.portal.Notification',member='AddNotification'"], 0)),
              None, Gio.DBusCallFlags.NONE, -1, None)
bus.add_filter(on_message)
GLib.MainLoop().run()
PY

#!/usr/bin/env bash
# Alt+F4 as on the Windows desktop. With a window in front, it closes that window.
# With only the desktop or the panel in front, it asks what the computer should do
# (shut down, restart, sleep, sign out, lock). Up/Down choose, Enter does it, Escape cancels.
#   novaos-power-menu alt-f4    what the Alt+F4 key runs
#   novaos-power-menu           the menu itself
if [ "${1:-}" = alt-f4 ]; then
  win=$(xprop -root _NET_ACTIVE_WINDOW 2>/dev/null | awk '{print $NF}')
  type=""
  [ -n "$win" ] && [ "$win" != 0x0 ] && type=$(xprop -id "$win" _NET_WM_WINDOW_TYPE 2>/dev/null)
  case "$type" in
    ""|*DESKTOP*|*DOCK*) ;;                      # desktop or panel: the menu
    *) exec wmctrl -i -c "$win" ;;               # a window: close it, as Alt+F4 always does
  esac
fi

# One copy at a time.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/novaos-power-menu.lock"
flock -n 9 || exit 0
exec python3 - <<'PY'
import os
import subprocess
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk

CHOICES = [
    ("Shut down", ["systemctl", "poweroff"]),
    ("Restart", ["systemctl", "reboot"]),
    ("Sleep", ["systemctl", "suspend"]),
    ("Sign out", ["mate-session-save", "--logout"]),
    ("Lock", ["mate-screensaver-command", "--lock"]),
]


def say(text):
    # Spoken only while Linda runs.
    linda = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "linda"], stdout=subprocess.DEVNULL)
    if linda.returncode == 0:
        subprocess.Popen(["linda-speak", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Menu(Gtk.Window):
    def __init__(self):
        super().__init__(title="Shut down")
        self.set_default_size(360, -1)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_keep_above(True)
        self.set_resizable(False)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", self.on_key)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        self.add(box)
        box.pack_start(Gtk.Label(label="What do you want the computer to do?", xalign=0, wrap=True), False, False, 0)

        self.combo = Gtk.ComboBoxText()
        for text, _cmd in CHOICES:
            self.combo.append_text(text)
        self.combo.set_active(0)
        self.combo.get_accessible().set_name("What do you want the computer to do?")
        box.pack_start(self.combo, False, False, 0)

        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        ok = Gtk.Button.new_with_mnemonic("_OK")
        ok.connect("clicked", lambda *_: self.go())
        cancel = Gtk.Button.new_with_mnemonic("_Cancel")
        cancel.connect("clicked", lambda *_: self.destroy())
        row.pack_start(cancel, False, False, 0)
        row.pack_start(ok, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.show_all()
        self.present_with_time(Gdk.CURRENT_TIME)
        self.combo.grab_focus()
        say("Shut down. Up and Down choose, Enter confirms, Escape cancels.")

    def on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.go()
            return True
        return False

    def go(self):
        cmd = CHOICES[self.combo.get_active()][1]
        self.hide()
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Gtk.main_quit()


Menu()
Gtk.main()
PY

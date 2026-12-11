#!/usr/bin/env python3
"""Soundboard popup (Control+Super+S): a small window over everything with the clips as buttons
and the microphone controls. Escape, Control+Super+S again or clicking elsewhere closes it.

Clips: click one to play it. With "Stack clips" on, a clip plays on top of the ones playing;
off, it stops them first. Any number of clips: type to find one, Enter plays the first match,
1 to 9 play the first nine shown, 0 stops all. The stack setting is saved.
Microphone: play clips into it, mute what you send, hear yourself (with the voice effect),
noise cancelling, voice effect, clip volume.
Everything goes through novaos-soundboard, the same as the full Soundboard window.
"""
import os
import signal
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

SB = "novaos-soundboard"
PIDFILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "goon-soundpad.pid")
NOISE = [("off", "Off"), ("light", "Light"), ("medium", "Medium"), ("strong", "Strong")]

CSS = b"""
window { background-color: #0f0e1a; border: 2px solid #7c5cff; border-radius: 14px; }
label { color: #e6e6f0; }
.title { font-size: 17px; font-weight: bold; }
.dim { color: #9696a8; }
.clip { min-height: 46px; padding: 4px 10px; border-radius: 10px; font-weight: bold;
        background-image: none; background-color: #1f1c36; color: #ffffff; border: 1px solid #3a3560; }
.clip:hover { background-color: #2c2752; border-color: #7c5cff; }
.stop { background-image: none; background-color: #4a1d2a; color: #ffffff; border-radius: 10px; }
"""


def run(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def bg(*args):
    threading.Thread(target=run, args=args, daemon=True).start()


def clips():
    out = []
    for line in run(SB, "list").splitlines():
        title, _tab, path = line.partition("\t")
        if path:
            out.append(title)
    return out


class Pad(Gtk.Window):
    def __init__(self):
        super().__init__(title="Soundboard popup")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_position(Gtk.WindowPosition.MOUSE)
        self.set_default_size(440, -1)
        self.loading = True

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(16)
        self.add(box)

        top = Gtk.Box(spacing=8)
        title = Gtk.Label(label="Soundboard", xalign=0)
        title.get_style_context().add_class("title")
        top.pack_start(title, True, True, 0)
        full = Gtk.Button(label="Open full")
        full.connect("clicked", lambda _b: (subprocess.Popen(["goon-soundboard"], start_new_session=True),
                                            self.close()))
        top.pack_end(full, False, False, 0)
        box.pack_start(top, False, False, 0)

        # Any number of clips: a search box filters them and the list scrolls past 6 rows.
        self.search = Gtk.SearchEntry(placeholder_text="Type to find a clip")
        self.search.connect("search-changed", lambda _e: self.refilter())
        self.search.connect("activate", lambda _e: self.play_shown(0))
        box.pack_start(self.search, False, False, 0)
        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3,
                                min_children_per_line=2, homogeneous=True, row_spacing=6, column_spacing=6)
        self.grid.set_filter_func(self.matches)
        self.grid.set_valign(Gtk.Align.START)
        self.names = clips()
        for i, name in enumerate(self.names):
            b = Gtk.Button(label=name)
            b.get_child().set_ellipsize(3)
            b.get_style_context().add_class("clip")
            b.set_tooltip_text(name)
            b.clip = i + 1
            b.connect("clicked", lambda _b, n=i + 1: bg(SB, "play", str(n)))
            self.grid.add(b)
        if not self.names:
            self.grid.add(Gtk.Label(label="No clips yet: Open full, Add clip."))
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_max_content_height(6 * 52)
        scroll.set_propagate_natural_height(True)
        scroll.add(self.grid)
        box.pack_start(scroll, False, False, 0)

        stop = Gtk.Button(label="Stop all   (0)")
        stop.get_style_context().add_class("stop")
        stop.connect("clicked", lambda _b: bg(SB, "stop"))
        box.pack_start(stop, False, False, 0)

        self.stack = self.switch(box, "Stack clips (play on top of each other)",
                                 run(SB, "stack") == "on", lambda on: bg(SB, "stack", "on" if on else "off"))
        box.pack_start(Gtk.Separator(), False, False, 4)
        self.mix = self.switch(box, "Play clips into the microphone", run(SB, "mix") != "off",
                               lambda on: bg(SB, "mix", "on" if on else "off"))
        self.mute = self.switch(box, "Mute my microphone", run(SB, "mic-mute", "get") == "on",
                                lambda on: bg(SB, "mic-mute", "on" if on else "off"))
        self.hear = self.switch(box, "Hear myself (use headphones)", run(SB, "hear") == "on",
                                lambda on: bg(SB, "hear", "on" if on else "off"))

        noise_now = run(SB, "noise") or "off"
        self.noise = self.combo(box, "Noise cancelling", NOISE, noise_now,
                                lambda v: bg(SB, "noise", v))
        voices = [(v, v.replace("-", " ").capitalize()) for v in run(SB, "voices").split()] or [("normal", "Normal")]
        self.voice = self.combo(box, "Voice effect", voices, run(SB, "voice") or "normal",
                                lambda v: bg(SB, "voice", v))

        row = Gtk.Box(spacing=10)
        row.pack_start(Gtk.Label(label="Clip volume", xalign=0), False, False, 0)
        vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        vol.set_digits(0)
        line = run("pactl", "get-sink-volume", "gooner_soundboard")
        pct = [int(w[:-1]) for w in line.split() if w.endswith("%") and w[:-1].isdigit()]
        vol.set_value(pct[0] if pct else 100)
        vol.connect("value-changed", lambda s: bg("pactl", "set-sink-volume", "gooner_soundboard",
                                                  f"{int(s.get_value())}%"))
        row.pack_start(vol, True, True, 0)
        box.pack_start(row, False, False, 0)

        hint = Gtk.Label(label="Type to find · 1 to 9 play the first nine shown · Enter plays the first · 0 stops · Esc closes", xalign=0)
        hint.get_style_context().add_class("dim")
        box.pack_start(hint, False, False, 0)

        self.connect("key-press-event", self.on_key)
        self.connect("focus-out-event", lambda *_a: GLib.timeout_add(150, self.close_if_unfocused))
        self.connect("destroy", Gtk.main_quit)
        self.loading = False

    def switch(self, box, text, state, changed):
        row = Gtk.Box(spacing=10)
        label = Gtk.Label(label=text, xalign=0)
        sw = Gtk.Switch(valign=Gtk.Align.CENTER)
        sw.set_active(state)
        sw.connect("state-set", lambda _w, on: (None if self.loading else changed(on), False)[1])
        label.set_mnemonic_widget(sw)
        row.pack_start(label, True, True, 0)
        row.pack_end(sw, False, False, 0)
        box.pack_start(row, False, False, 0)
        return sw

    def combo(self, box, text, choices, current, changed):
        row = Gtk.Box(spacing=10)
        label = Gtk.Label(label=text, xalign=0)
        c = Gtk.ComboBoxText()
        for value, shown in choices:
            c.append(value, shown)
        c.set_active_id(current)
        c.connect("changed", lambda w: None if self.loading else changed(w.get_active_id()))
        label.set_mnemonic_widget(c)
        row.pack_start(label, True, True, 0)
        row.pack_end(c, False, False, 0)
        box.pack_start(row, False, False, 0)
        return c

    def matches(self, child):
        words = self.search.get_text().strip().lower()
        b = child.get_child()
        return not words or not hasattr(b, "clip") or words in self.names[b.clip - 1].lower()

    def refilter(self):
        self.grid.invalidate_filter()
        self.resize(self.get_size()[0], 1)    # shrink to the clips shown

    def shown(self):
        return [c.get_child() for c in self.grid.get_children()
                if c.get_child_visible() and self.matches(c) and hasattr(c.get_child(), "clip")]

    def play_shown(self, k):
        shown = self.shown()
        if 0 <= k < len(shown):
            bg(SB, "play", str(shown[k].clip))

    def close_if_unfocused(self):
        # A combo box's list takes focus while open; only close when no window of ours is active.
        if not any(w.is_active() for w in Gtk.Window.list_toplevels() if w.get_visible()):
            self.destroy()
        return False

    def on_key(self, _w, ev):
        key = Gdk.keyval_name(ev.keyval) or ""
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        if key == "Escape":
            self.destroy()
            return True
        if ctrl:
            return False
        if len(key) == 1 and key in "123456789" and not self.search.get_text():
            self.play_shown(int(key) - 1)
            return True
        if key == "0" and not self.search.get_text():
            bg(SB, "stop")
            return True
        if not self.search.has_focus() and self.search.handle_event(ev):   # typing starts a search
            self.search.grab_focus_without_selecting()
            return True
        return False


def main():
    # A second Control+Super+S closes the open popup.
    try:
        with open(PIDFILE) as f:
            pid = int(f.read().strip())
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            if b"goon_soundpad" not in f.read():
                raise OSError("not ours")
        os.kill(pid, signal.SIGTERM)
        os.remove(PIDFILE)
        return 0
    except (OSError, ValueError):
        pass
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    try:
        win = Pad()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM,  # GLibUnix.signal_add on newer PyGObject
                             lambda: (win.destroy(), False)[1])
        win.show_all()
        win.present()
        Gtk.main()
    finally:
        try:
            os.remove(PIDFILE)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

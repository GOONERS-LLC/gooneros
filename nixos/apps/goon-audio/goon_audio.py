#!/usr/bin/env python3
"""Nova OS Audio centre: speakers, microphone, each app's volume and the start-up sound.

One window, top to bottom: Output (device, volume, mute), Input (microphone, level, mute),
Apps (a volume and a mute switch for each app playing sound), Start-up and shutdown sound, and
the Soundboard. Every control has a short name for the screen reader (Linda). F5 refreshes,
Escape closes. Talks to PipeWire through its PulseAudio side (pactl).
"""
import json
import os
import shutil
import subprocess
import sys
import threading

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
except (ImportError, ValueError) as error:
    print(f"Audio centre needs python3-gi and GTK 3: {error}", file=sys.stderr)
    raise SystemExit(1)

HELPER = "novaos-settings-helper"
SOUNDBOARD = "novaos-soundboard"
STARTUP = "novaos-startup-sound"
SOUND = "novaos-sound"
# Louder boosts everything and a limiter keeps it from distorting (novaos-sound).
LOUDNESS = [("off", "Normal"), ("louder", "Louder"), ("loudest", "Loudest")]
STARTUP_SOUNDS = [("clip", "Soundboard clip"), ("soft", "Soft"), ("dawn", "Dawn"), ("droplet", "Droplet"),
                  ("glow", "Glow"), ("breeze", "Breeze"), ("custom", "Your own sound"), ("off", "Off")]


# --- helpers ------------------------------------------------------------------------------------
def output(*args, timeout=10):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def run(*args):
    try:
        return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def spawn(*args):
    try:
        subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def say(text):
    spawn("linda-speak", text)
    return False


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def pactl_json(*what):
    try:
        return json.loads(output("pactl", "-f", "json", "list", *what) or "[]")
    except json.JSONDecodeError:
        return []


def percent(item):
    """The loudest channel's volume as a whole percent."""
    best = 0
    for channel in (item.get("volume") or {}).values():
        try:
            best = max(best, int(str(channel.get("value_percent", "0")).rstrip("%")))
        except (ValueError, AttributeError):
            pass
    return best


def ours(name):
    """The soundboard's own plumbing and monitors are not devices to choose."""
    return name.startswith("gooner_") or name.endswith(".monitor")


def name(widget, text):
    accessible = widget.get_accessible()
    if accessible is not None:
        accessible.set_name(text)
    return widget


def within(focus, widget):
    """Whether the focus is on widget or inside it (a combo box's focus is on its inner button)."""
    return focus is not None and (focus is widget or focus.is_ancestor(widget))


def app_name(stream):
    props = stream.get("properties", {})
    title = props.get("application.name") or props.get("application.process.binary") or "App"
    media = props.get("media.name", "")
    if media and media.lower() != title.lower() and len(media) < 40 and "playback" not in media.lower():
        return f"{title}, {media}"
    return title


# --- the window ---------------------------------------------------------------------------------
class AudioCentre(Gtk.Window):
    def __init__(self):
        super().__init__(title="Audio centre")
        self.set_default_size(640, 640)
        self.set_icon_name("multimedia-volume-control")
        self.updating = False          # True while the window shows new values (no changes sent)
        self.app_rows = {}             # sink-input index -> (scale, switch)
        self.app_key = None

        scroller = Gtk.ScrolledWindow()
        self.add(scroller)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.box.set_border_width(18)
        scroller.add(self.box)

        heading = Gtk.Label(xalign=0)
        heading.set_markup("<big><b>Audio centre</b></big>")
        self.box.pack_start(heading, False, False, 0)

        self.section("Output")
        self.out_combo = self.combo("Output device", self.on_output)
        self.out_scale = self.scale("Volume", self.on_out_volume)
        self.out_mute = self.switch("Mute sound", self.on_out_mute)
        self.loud_combo = self.combo("Loudness", self.on_loudness)
        for value, text in LOUDNESS:
            self.loud_combo.append(value, text)

        self.section("Input")
        self.in_combo = self.combo("Microphone", self.on_input)
        self.in_scale = self.scale("Microphone level", self.on_in_volume)
        self.in_mute = self.switch("Mute microphone", self.on_in_mute)

        self.section("Apps")
        self.apps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.box.pack_start(self.apps_box, False, False, 0)

        self.section("Start-up and shutdown sound")
        current = "off" if os.path.exists("/etc/novaos/startup-sound-off") else (read("/etc/novaos/startup-sound") or "clip")
        self.startup_combo = self.combo("Start-up sound", self.on_startup)
        for value, text in STARTUP_SOUNDS:
            self.startup_combo.append(value, text)
        self.updating = True
        self.startup_combo.set_active_id(current)
        self.updating = False
        self.button("Play the start-up sound", lambda: spawn(STARTUP, "--preview"))
        self.button("Use your own sound file", self.choose_startup_sound)

        self.section("Soundboard")
        self.button("Open the soundboard", lambda: spawn(os.path.join(os.path.dirname(os.path.abspath(__file__)), "goon-soundboard")))

        self.button("Refresh (F5)", self.refresh)
        self.connect("key-press-event", self.on_key)
        self.refresh()
        GLib.timeout_add_seconds(3, self.tick)

    # --- building blocks
    def section(self, text):
        label = Gtk.Label(xalign=0)
        label.set_markup(f"<b>{GLib.markup_escape_text(text)}</b>")
        label.set_margin_top(8)
        self.box.pack_start(label, False, False, 0)

    def row(self, text, widget, parent=None, expand=False):
        row = Gtk.Box(spacing=12)
        caption = Gtk.Label(label=text, xalign=0)
        caption.set_mnemonic_widget(widget)
        row.pack_start(caption, False, False, 0)
        if expand:
            row.pack_start(widget, True, True, 0)
        else:
            row.pack_end(widget, False, False, 0)
        (parent or self.box).pack_start(row, False, False, 0)
        return widget

    def combo(self, text, handler):
        # No accessible name of its own: a GTK 3 combo box's name is its current choice, which Linda
        # reads as its value (and says again when the arrow keys change it); its label, tied by the
        # mnemonic relation in row(), is the name Linda reads.
        combo = Gtk.ComboBoxText()
        combo.connect("changed", lambda c: None if self.updating else handler(c.get_active_id()))
        return self.row(text, combo)

    def scale(self, text, handler, parent=None):
        scale = name(Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5), text)
        scale.set_digits(0)
        scale.set_increments(5, 10)
        scale.set_hexpand(True)
        scale.connect("value-changed", lambda s: None if self.updating else handler(int(s.get_value())))
        return self.row(text, scale, parent, expand=True)

    def switch(self, text, handler, parent=None):
        toggle = name(Gtk.Switch(valign=Gtk.Align.CENTER), text)
        toggle.connect("state-set", lambda _w, state: (None if self.updating else handler(state), False)[1])
        return self.row(text, toggle, parent)

    def button(self, text, handler):
        button = name(Gtk.Button(label=text, halign=Gtk.Align.START), text)
        button.connect("clicked", lambda _b: handler())
        self.box.pack_start(button, False, False, 0)
        return button

    # --- reading the sound system
    def refresh(self):
        def work():
            data = {
                "sinks": pactl_json("sinks"),
                "sources": pactl_json("sources"),
                "inputs": pactl_json("sink-inputs"),
                "default_sink": output("pactl", "get-default-sink"),
                "default_source": output("pactl", "get-default-source"),
                "mix": output(SOUNDBOARD, "mix") == "on" if os.path.exists(SOUNDBOARD) else False,
            }
            data["real_mic"] = output(SOUNDBOARD, "real-mic") if data["mix"] else data["default_source"]
            if os.path.exists(SOUND):
                data["speaker"] = output(SOUND, "speaker") or data["default_sink"]
                data["volume"] = output(SOUND, "volume", "get")
                data["max"] = output(SOUND, "max")
                data["muted"] = output(SOUND, "mute", "get") == "on"
                data["louder"] = output(SOUND, "louder")
                data["mic_muted"] = output(SOUNDBOARD, "mic-mute", "get") == "on"
            else:
                data["speaker"] = data["default_sink"]
            GLib.idle_add(self.show, data)
        threading.Thread(target=work, daemon=True).start()
        return False

    def tick(self):
        if self.is_active():
            self.refresh()
        return True

    def show(self, data):
        self.updating = True
        try:
            self.data = data
            # The first time, every control shows its value (GTK may already have put focus on one).
            focus = self.get_focus() if hasattr(self, "shown") else None
            self.shown = True
            sinks = [s for s in data["sinks"] if not ours(s.get("name", ""))]
            sources = [s for s in data["sources"] if not ours(s.get("name", ""))]
            self.fill(self.out_combo, sinks, data["speaker"], focus)
            self.fill(self.in_combo, sources, data["real_mic"], focus)
            if "volume" in data:
                # One volume for every output (novaos-sound), up to 150 percent without Louder.
                if data.get("max", "").isdigit():
                    self.out_scale.set_range(0, int(data["max"]))
                if data["volume"].isdigit() and focus is not self.out_scale:
                    self.out_scale.set_value(int(data["volume"]))
                if focus is not self.out_mute:
                    self.out_mute.set_active(data["muted"])
                if not within(focus, self.loud_combo) and data.get("louder"):
                    self.loud_combo.set_active_id(data["louder"])
            else:
                sink = next((s for s in data["sinks"] if s.get("name") == data["default_sink"]), None)
                if sink and focus is not self.out_scale:
                    self.out_scale.set_value(percent(sink))
                if sink and focus is not self.out_mute:
                    self.out_mute.set_active(bool(sink.get("mute")))
            mic = next((s for s in data["sources"] if s.get("name") == data["real_mic"]), None)
            if mic and focus is not self.in_scale:
                self.in_scale.set_value(percent(mic))
            # Mute covers everything the microphone sends (with the soundboard, the mix).
            default_in = next((s for s in data["sources"] if s.get("name") == data["default_source"]), None)
            if "mic_muted" in data:
                if focus is not self.in_mute:
                    self.in_mute.set_active(data["mic_muted"])
            elif default_in and focus is not self.in_mute:
                self.in_mute.set_active(bool(default_in.get("mute")))
            self.show_apps(data["inputs"], focus)
        finally:
            self.updating = False
        return False

    def fill(self, combo, items, current, focus):
        key = [(i.get("name"), i.get("description")) for i in items]
        if getattr(combo, "key", None) != key:
            combo.key = key
            combo.remove_all()
            for item in items:
                combo.append(item.get("name", ""), item.get("description") or item.get("name", ""))
        if not within(focus, combo) and current:
            combo.set_active_id(current)

    def show_apps(self, streams, focus):
        # Not Nova OS's own plumbing (the soundboard's links, Louder's output).
        streams = [s for s in streams
                   if not str((s.get("properties") or {}).get("media.name", "")).startswith(
                       ("Soundboard", "Microphone to soundboard", "Louder"))
                   and not str((s.get("properties") or {}).get("node.name", "")).startswith("gooner_")]
        key = tuple((s.get("index"), app_name(s)) for s in streams)
        if key != self.app_key:
            had_focus = focus is not None and focus.is_ancestor(self.apps_box)
            self.app_key = key
            for child in self.apps_box.get_children():
                child.destroy()
            self.app_rows = {}
            if not streams:
                self.apps_box.pack_start(Gtk.Label(label="No apps are playing sound.", xalign=0), False, False, 0)
            for stream in streams:
                index, title = stream.get("index"), app_name(stream)
                scale = self.scale(f"{title} volume", lambda v, i=index: run("pactl", "set-sink-input-volume", str(i), f"{v}%"),
                                   self.apps_box)
                toggle = self.switch(f"Mute {title}", lambda on, i=index: run("pactl", "set-sink-input-mute", str(i), "1" if on else "0"),
                                     self.apps_box)
                self.app_rows[index] = (scale, toggle)
            self.apps_box.show_all()
            if had_focus:
                first = next(iter(self.app_rows.values()), (None,))[0]
                (first or self.in_mute).grab_focus()
        for stream in streams:
            scale, toggle = self.app_rows.get(stream.get("index"), (None, None))
            if scale and focus is not scale:
                scale.set_value(percent(stream))
            if toggle and focus is not toggle:
                toggle.set_active(bool(stream.get("mute")))

    # --- changes
    def on_output(self, sink):
        if sink and os.path.exists(SOUND):
            # novaos-sound moves Louder (or everything playing) there.
            threading.Thread(target=lambda: (run(SOUND, "speaker", sink), GLib.idle_add(self.refresh)), daemon=True).start()
        elif sink:
            run("pactl", "set-default-sink", sink)
            # Move what is already playing too (not the soundboard's links into the microphone mix).
            data = getattr(self, "data", {})
            plumbing = {s.get("index") for s in data.get("sinks", []) if ours(s.get("name", ""))}
            for stream in data.get("inputs", []):
                if stream.get("sink") not in plumbing:
                    run("pactl", "move-sink-input", str(stream.get("index")), sink)
            self.refresh()

    def on_input(self, source):
        if not source:
            return
        if getattr(self, "data", {}).get("mix"):
            threading.Thread(target=lambda: (run(SOUNDBOARD, "mic", source), GLib.idle_add(self.refresh)), daemon=True).start()
        else:
            run("pactl", "set-default-source", source)
            self.refresh()

    def on_out_volume(self, value):
        if os.path.exists(SOUND):
            run(SOUND, "volume", str(value))
        else:
            run("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{value}%")

    def on_out_mute(self, on):
        if os.path.exists(SOUND):
            run(SOUND, "mute", "on" if on else "off")
        else:
            run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if on else "0")

    def on_loudness(self, value):
        if value:
            def work():
                run(SOUND, "louder", value)
                GLib.idle_add(say, dict(LOUDNESS).get(value, value))
                GLib.idle_add(self.refresh)
            threading.Thread(target=work, daemon=True).start()

    def on_in_volume(self, value):
        mic = getattr(self, "data", {}).get("real_mic")
        if mic:
            run("pactl", "set-source-volume", mic, f"{value}%")

    def on_in_mute(self, on):
        # mic-mute: every microphone and the soundboard mix, as the keys do.
        if shutil.which("mic-mute"):
            run("mic-mute", "on" if on else "off")
        elif os.path.exists(SOUNDBOARD):
            run(SOUNDBOARD, "mic-mute", "on" if on else "off")   # unmuting reaches the real microphone too
        else:
            run("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1" if on else "0")

    def on_startup(self, value):
        def work():
            ok = bool(value) and run("pkexec", HELPER, "startup-sound", value)
            if ok and value != "off":
                spawn(STARTUP, "--preview")
            elif not ok:
                GLib.idle_add(say, "The start-up sound could not be changed")
        threading.Thread(target=work, daemon=True).start()

    def choose_startup_sound(self):
        dialog = Gtk.FileChooserNative.new("Choose a start-up sound", self, Gtk.FileChooserAction.OPEN, "Use", "Cancel")
        sounds = Gtk.FileFilter()
        sounds.set_name("Sounds")
        sounds.add_mime_type("audio/*")
        dialog.add_filter(sounds)
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            path = dialog.get_filename()

            def work():
                if run("pkexec", HELPER, "startup-sound-custom", path):
                    spawn(STARTUP, "--preview")
                    GLib.idle_add(lambda: (setattr(self, "updating", True), self.startup_combo.set_active_id("custom"),
                                           setattr(self, "updating", False), False)[-1])
                else:
                    GLib.idle_add(say, "That sound could not be used. Choose a sound file up to 10 megabytes.")
            threading.Thread(target=work, daemon=True).start()
        dialog.destroy()

    def on_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        if event.keyval == Gdk.KEY_F5:
            self.refresh()
            say("Refreshed")
            return True
        return False


if __name__ == "__main__":
    GLib.set_prgname("goon-audio")
    window = AudioCentre()
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    GLib.timeout_add(200, lambda: (window.out_combo.grab_focus(), False)[1])
    Gtk.main()

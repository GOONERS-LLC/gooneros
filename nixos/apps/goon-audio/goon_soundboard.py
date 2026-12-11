#!/usr/bin/env python3
"""Nova OS Soundboard: clips that play to your speakers and into your microphone.

The list of clips: Enter plays one, Delete removes it. Shift+Alt+1 to 9 play clips 1 to 9 from
anywhere, Shift+Alt+0 stops them (Alt+4 still plays the first). Buttons add, rename, remove and
move clips. The sound plumbing is novaos-soundboard's; this window edits its clip list.
"""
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
    print(f"Soundboard needs python3-gi and GTK 3: {error}", file=sys.stderr)
    raise SystemExit(1)

SOUNDBOARD = "novaos-soundboard"
CONF = os.path.expanduser("~/.config/novaos/soundboard")
CLIPS = os.path.join(CONF, "clips.tsv")
STORE = os.path.expanduser("~/.local/share/novaos/soundboard")
FIRST_CLIP = "/usr/share/sounds/gooner/soundboard-clip.mp3"


def run(*args):
    try:
        return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def output(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def say(text):
    try:
        subprocess.Popen(["linda-speak", text], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
    return False


def name(widget, text):
    accessible = widget.get_accessible()
    if accessible is not None:
        accessible.set_name(text)
    return widget


def clean(text):
    return " ".join(text.replace("\t", " ").split()) or "Clip"


def load_clips():
    clips = []
    try:
        with open(CLIPS) as f:
            for line in f:
                title, _tab, path = line.rstrip("\n").partition("\t")
                if path:
                    clips.append([title, path])
    except OSError:
        pass
    return clips or [["Soundboard clip", FIRST_CLIP]]


def save_clips(clips):
    os.makedirs(CONF, exist_ok=True)
    with open(CLIPS + ".new", "w") as f:
        for title, path in clips:
            f.write(f"{clean(title)}\t{path}\n")
    os.replace(CLIPS + ".new", CLIPS)


def hotkey(n):
    if n == 1:
        return "Shift+Alt+1 or Alt+4"
    return f"Shift+Alt+{n}" if n <= 9 else "no shortcut"


class Soundboard(Gtk.Window):
    def __init__(self):
        super().__init__(title="Soundboard")
        self.set_default_size(560, 520)
        self.set_icon_name("audio-x-generic")
        self.clips = load_clips()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(18)
        self.add(box)
        heading = Gtk.Label(xalign=0)
        heading.set_markup("<big><b>Soundboard</b></big>")
        box.pack_start(heading, False, False, 0)

        self.list = name(Gtk.ListBox(), "Clips")
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.connect("row-activated", lambda _l, row: self.play(row.index))
        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.add(self.list)
        box.pack_start(scroller, True, True, 0)

        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4)
        for text, handler in [("Play", lambda: self.play(self.selected())), ("Stop all", self.stop),
                              ("Add clip", self.add_clip), ("Rename", self.rename), ("Remove", self.remove),
                              ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1))]:
            button = name(Gtk.Button(label=text), text)
            button.connect("clicked", lambda _b, h=handler: h())
            buttons.add(button)
        box.pack_start(buttons, False, False, 0)

        row = Gtk.Box(spacing=12)
        caption = Gtk.Label(label="Play into the microphone", xalign=0)
        self.mix = name(Gtk.Switch(valign=Gtk.Align.CENTER), "Play into the microphone")
        self.mix.set_active(output(SOUNDBOARD, "mix") != "off")
        self.mix.connect("state-set", lambda _w, on: (self.set_mix(on), False)[1])
        caption.set_mnemonic_widget(self.mix)
        row.pack_start(caption, True, True, 0)
        row.pack_end(self.mix, False, False, 0)
        box.pack_start(row, False, False, 0)

        row = Gtk.Box(spacing=12)
        caption = Gtk.Label(label="Stack clips (a new clip plays on top of the others)", xalign=0)
        self.stack = name(Gtk.Switch(valign=Gtk.Align.CENTER), "Stack clips")
        self.stack.set_active(output(SOUNDBOARD, "stack") == "on")
        self.stack.connect("state-set", lambda _w, on: (run(SOUNDBOARD, "stack", "on" if on else "off"), False)[1])
        caption.set_mnemonic_widget(self.stack)
        row.pack_start(caption, True, True, 0)
        row.pack_end(self.stack, False, False, 0)
        box.pack_start(row, False, False, 0)

        row = Gtk.Box(spacing=12)
        caption = Gtk.Label(label="Clip volume", xalign=0)
        self.volume = name(Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5), "Clip volume")
        self.volume.set_digits(0)
        self.volume.set_increments(5, 10)
        self.volume.set_value(self.clip_volume())
        self.volume.connect("value-changed", lambda s: run("pactl", "set-sink-volume", "gooner_soundboard",
                                                          f"{int(s.get_value())}%"))
        caption.set_mnemonic_widget(self.volume)
        row.pack_start(caption, False, False, 0)
        row.pack_start(self.volume, True, True, 0)
        box.pack_start(row, False, False, 0)

        self.connect("key-press-event", self.on_key)
        self.fill(0)
        # The sound plumbing, if sign-in has not built it yet.
        threading.Thread(target=run, args=(SOUNDBOARD, "setup"), daemon=True).start()

    def clip_volume(self):
        line = output("pactl", "get-sink-volume", "gooner_soundboard")
        for part in line.split():
            if part.endswith("%"):
                try:
                    return int(part.rstrip("%"))
                except ValueError:
                    pass
        return 100

    def fill(self, select):
        for child in self.list.get_children():
            child.destroy()
        for i, (title, _path) in enumerate(self.clips):
            row = Gtk.ListBoxRow()
            row.index = i
            text = f"{i + 1}. {title}, {hotkey(i + 1)}"
            label = Gtk.Label(label=text, xalign=0)
            label.set_margin_top(6)
            label.set_margin_bottom(6)
            label.set_margin_start(6)
            row.add(label)
            name(row, text)
            self.list.add(row)
        self.list.show_all()
        rows = self.list.get_children()
        if rows:
            target = rows[max(0, min(select, len(rows) - 1))]
            self.list.select_row(target)
            target.grab_focus()

    def selected(self):
        row = self.list.get_selected_row()
        return row.index if row is not None else 0

    def save(self, select):
        save_clips(self.clips)
        self.fill(select)

    # --- actions
    def play(self, index):
        if 0 <= index < len(self.clips):
            run(SOUNDBOARD, "play", str(index + 1))

    def stop(self):
        run(SOUNDBOARD, "stop")

    def set_mix(self, on):
        def work():
            run(SOUNDBOARD, "mix", "on" if on else "off")
            GLib.idle_add(say, "Clips play into the microphone" if on else "Clips play to the speakers only")
        threading.Thread(target=work, daemon=True).start()

    def ask_name(self, title, current):
        dialog = Gtk.Dialog(title=title, transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        entry = name(Gtk.Entry(text=current, activates_default=True), "Clip name")
        label = Gtk.Label(label="Clip name", xalign=0)
        label.set_mnemonic_widget(entry)
        area = dialog.get_content_area()
        area.set_border_width(12)
        area.set_spacing(6)
        area.pack_start(label, False, False, 0)
        area.pack_start(entry, False, False, 0)
        dialog.show_all()
        entry.grab_focus()
        answer = entry.get_text() if dialog.run() == Gtk.ResponseType.OK else None
        dialog.destroy()
        return clean(answer) if answer is not None else None

    def add_clip(self):
        chooser = Gtk.FileChooserNative.new("Add a clip", self, Gtk.FileChooserAction.OPEN, "Add", "Cancel")
        sounds = Gtk.FileFilter()
        sounds.set_name("Sounds")
        sounds.add_mime_type("audio/*")
        chooser.add_filter(sounds)
        path = chooser.get_filename() if chooser.run() == Gtk.ResponseType.ACCEPT else None
        chooser.destroy()
        if not path:
            return
        stem = os.path.splitext(os.path.basename(path))[0].replace("_", " ").replace("-", " ")
        title = self.ask_name("Name the clip", stem)
        if title is None:
            return
        # A copy, so the clip still plays when the original is moved or its drive is gone.
        os.makedirs(STORE, exist_ok=True)
        base = os.path.basename(path)
        dest = os.path.join(STORE, base)
        n = 1
        while os.path.exists(dest):
            n += 1
            dest = os.path.join(STORE, f"{n}-{base}")
        try:
            shutil.copyfile(path, dest)
        except OSError:
            say("That file could not be added")
            return
        self.clips.append([title, dest])
        self.save(len(self.clips) - 1)
        say(f"Added {title}, clip {len(self.clips)}")

    def rename(self):
        i = self.selected()
        if not self.clips:
            return
        title = self.ask_name("Rename the clip", self.clips[i][0])
        if title:
            self.clips[i][0] = title
            self.save(i)

    def remove(self):
        i = self.selected()
        if not self.clips:
            return
        title, path = self.clips[i]
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.YES_NO, text=f"Remove {title}?")
        answer = dialog.run()
        dialog.destroy()
        if answer != Gtk.ResponseType.YES:
            return
        del self.clips[i]
        if path.startswith(STORE + os.sep):
            try:
                os.remove(path)
            except OSError:
                pass
        self.save(i)
        say(f"Removed {title}")

    def move(self, step):
        i = self.selected()
        j = i + step
        if 0 <= i < len(self.clips) and 0 <= j < len(self.clips):
            self.clips[i], self.clips[j] = self.clips[j], self.clips[i]
            self.save(j)
            say(f"Now clip {j + 1}")

    def on_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        if event.keyval == Gdk.KEY_Delete and isinstance(self.get_focus(), Gtk.ListBoxRow):
            self.remove()
            return True
        return False


if __name__ == "__main__":
    GLib.set_prgname("goon-soundboard")
    window = Soundboard()
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    Gtk.main()

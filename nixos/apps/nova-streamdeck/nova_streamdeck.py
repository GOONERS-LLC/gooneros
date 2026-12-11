#!/usr/bin/env python3
"""Stream Deck: what every key does when the laptop keyboard (or a macro pad) is a stream deck.

The left list has every key with what it does. Pick one and the right side sets up to five
actions for it: a tap, a double tap, a triple tap, four taps, and press and hold. Each can be a
built-in action, a soundboard clip, an app, keys to press, text to type, a Linda command, or
anything in your own words for Nova ("turn my screen off"). "Add a key by pressing it" adds any
key on any keyboard the stream deck uses.

The service (novaos-streamdeck, as root) does the work; this window only edits
~/.config/novaos/streamdeck.json through `novaos-streamdeck` and reads `novaos-streamdeck info`.

    nova-streamdeck
"""
import json
import signal
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

DECK = "novaos-streamdeck"
PATTERNS = [("tap", "Tap"), ("double", "Double tap"), ("triple", "Triple tap"),
            ("quad", "Four taps"), ("hold", "Press and hold")]
HINTS = {
    "cmd": "A command, such as: notify-send Hello",
    "open": "A file, folder or website, such as ~/Music or https://www.youtube.com",
    "type": "Text to type",
    "keys": "Keys pressed together, such as ctrl+shift+t, super+d or alt+f4",
    "say": "Words Linda says",
    "clip": "A soundboard clip number",
    "track": "A Spotify track link",
    "nova": "What Nova should do, in your own words, such as: turn my screen off, or open Spotify",
}


def run(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def output(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def say(text):
    try:
        subprocess.Popen(["linda-speak", "--", text], start_new_session=True)
    except OSError:
        pass
    return False


def name(widget, text):
    widget.get_accessible().set_name(text)
    return widget


def label_for(label, widget):
    label.set_mnemonic_widget(widget)
    a, b = label.get_accessible(), widget.get_accessible()
    if a is not None and b is not None:
        from gi.repository import Atk
        a.add_relationship(Atk.RelationType.LABEL_FOR, b)
        b.add_relationship(Atk.RelationType.LABELLED_BY, a)


class StreamDeck(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Stream Deck")
        self.set_default_size(980, 640)
        self.set_icon_name("input-keyboard")
        self.data = {}
        self.deck = "laptop"
        self.current = None       # the key row being edited
        self.loading = False

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.set_border_width(14)
        self.add(outer)

        top = Gtk.Box(spacing=12)
        self.enabled = name(Gtk.Switch(), "Stream deck")
        self.enabled.connect("notify::active", self.on_enabled)
        cap = Gtk.Label(label="_Stream deck", use_underline=True)
        label_for(cap, self.enabled)
        top.pack_start(cap, False, False, 0)
        top.pack_start(self.enabled, False, False, 0)
        self.status = Gtk.Label(xalign=0)
        top.pack_start(self.status, True, True, 0)
        self.deck_choice = Gtk.ComboBoxText()
        self.deck_choice.connect("changed", self.on_deck)
        dcap = Gtk.Label(label="_Keyboard", use_underline=True)
        label_for(dcap, self.deck_choice)
        top.pack_start(dcap, False, False, 0)
        top.pack_start(self.deck_choice, False, False, 0)
        for text, handler in (("_Add a key by pressing it", self.learn), ("Turn off or on _now", self.toggle),
                              ("_Reset", self.reset)):
            b = Gtk.Button.new_with_mnemonic(text)
            b.connect("clicked", lambda _b, h=handler: h())
            top.pack_start(b, False, False, 0)
        outer.pack_start(top, False, False, 0)

        panes = Gtk.Paned()
        outer.pack_start(panes, True, True, 0)
        self.keys = name(Gtk.ListBox(), "Keys")
        self.keys.connect("row-selected", self.on_key_selected)
        scroller = Gtk.ScrolledWindow()
        scroller.set_size_request(400, -1)
        scroller.add(self.keys)
        panes.pack1(scroller, True, False)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_border_width(10)
        self.heading = Gtk.Label(xalign=0)
        right.pack_start(self.heading, False, False, 0)
        self.combos = {}
        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        for i, (pattern, text) in enumerate(PATTERNS):
            lab = Gtk.Label(label=text, xalign=0)
            combo = Gtk.ComboBoxText()
            combo.set_hexpand(True)
            label_for(lab, combo)
            combo.connect("changed", self.on_pick, pattern)
            grid.attach(lab, 0, i, 1, 1)
            grid.attach(combo, 1, i, 1, 1)
            self.combos[pattern] = combo
        right.pack_start(grid, False, False, 0)
        note = Gtk.Label(xalign=0, wrap=True, label=(
            "A key with double, triple or four taps waits a third of a second after a tap to see if "
            "another follows. A key with only a tap acts at once."))
        right.pack_start(note, False, False, 0)

        right.pack_start(Gtk.Separator(), False, False, 6)
        self.options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.pack_start(self.options_box, False, False, 0)
        panes.pack2(right, True, False)

        self.connect("key-press-event", self.on_window_key)
        self.reload()

    # --- data -------------------------------------------------------------------------------
    def reload(self, select=None, message=None):
        try:
            self.data = json.loads(output(DECK, "info") or "{}")
        except json.JSONDecodeError:
            self.data = {}
        if not self.data.get("actions"):
            self.status.set_text("The stream deck service is not running. Restart the computer, then try again.")
            return False
        opts, state = self.data["options"], self.data.get("state") or {}
        self.loading = True
        self.enabled.set_active(opts["enabled"])
        self.status.set_text("On now." if state.get("deck") else
                             "Paused: Control+Alt+Escape turns it on." if state.get("paused") else
                             "Waits for an external keyboard or mouse.")
        self.deck_choice.remove_all()
        for d in self.data["decks"]:
            self.deck_choice.append(d["id"], d["name"])
        if not self.deck_choice.set_active_id(self.deck):
            self.deck = "laptop"
            self.deck_choice.set_active_id("laptop")
        self.loading = False
        self.fill_keys(select)
        self.fill_options()
        if message:
            say(message)
        return False

    def deck_data(self):
        return next((d for d in self.data.get("decks", []) if d["id"] == self.deck), {"keys": []})

    def summary(self, row):
        code, key, tap, tap_label, pats = row
        parts = []
        if tap not in ("pass", "none"):
            parts.append(f"tap {tap_label}")
        for pattern, text in PATTERNS[1:]:
            if pattern in pats:
                parts.append(f"{text.lower()} {pats[pattern][1]}")
        if not parts:
            parts.append("normal key" if tap == "pass" else "nothing")
        return f"{key}: " + ", ".join(parts)

    def fill_keys(self, select=None):
        for child in self.keys.get_children():
            self.keys.remove(child)
        target = None
        for row in self.deck_data()["keys"]:
            r = Gtk.ListBoxRow()
            r.data = row
            text = self.summary(row)
            lab = Gtk.Label(label=text, xalign=0)
            lab.set_line_wrap(True)
            lab.set_margin_top(4)
            lab.set_margin_bottom(4)
            r.add(lab)
            name(r, text)
            self.keys.add(r)
            if select is not None and row[0] == select:
                target = r
        self.keys.show_all()
        if target is not None:
            self.keys.select_row(target)
            target.grab_focus()

    def options(self, current, label):
        acts = [tuple(a) for a in self.data["actions"]]
        custom = [(f"custom:{k}", f"{v}...") for k, v in self.data["custom"]]
        own = [(current, label)] if current and ":" in current else []
        return own + acts + custom

    def on_key_selected(self, _lb, row):
        self.current = getattr(row, "data", None) if row else None
        if not self.current:
            return
        code, key, tap, tap_label, pats = self.current
        self.heading.set_markup(f"<big><b>{GLib.markup_escape_text(key)}</b></big>")
        self.loading = True
        for pattern, combo in self.combos.items():
            combo.remove_all()
            if pattern == "tap":
                current, label = tap, tap_label
            else:
                current, label = pats.get(pattern, ["none", "Nothing"])
            for value, text in self.options(current, label):
                if pattern != "tap" and value == "pass":
                    continue
                combo.append(value, text)
            combo.set_active_id(current) or combo.set_active(0)
        self.loading = False

    def on_pick(self, combo, pattern):
        if self.loading or not self.current:
            return
        value = combo.get_active_id()
        if not value:
            return
        code, key = self.current[0], self.current[1]
        if value.startswith("custom:"):
            kind = value.split(":", 1)[1]
            got = self.ask_value(kind, f"{key}, {dict(PATTERNS)[pattern].lower()}")
            if not got:
                self.on_key_selected(None, self.keys.get_selected_row())
                return
            value = f"{kind}:{got}"
        pad = [] if self.deck == "laptop" else [self.deck]
        if pattern == "tap":
            ok = run(DECK, "set-key", str(code), value, *pad)
        else:
            ok = run(DECK, "set-pattern", str(code), pattern, value, *pad)
        GLib.idle_add(self.reload, code, "Saved" if ok else "Could not save that")

    # --- the top bar ------------------------------------------------------------------------
    def on_enabled(self, switch, _p):
        if not self.loading:
            run(DECK, "set", "enabled", "on" if switch.get_active() else "off")

    def on_deck(self, combo):
        if self.loading:
            return
        self.deck = combo.get_active_id() or "laptop"
        self.fill_keys()

    def toggle(self):
        run(DECK, "toggle")
        GLib.timeout_add(1200, self.reload, None, None)

    def reset(self):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.YES_NO,
                                   text="Put every key, pattern and gesture back to the defaults?")
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.YES:
            run(DECK, "reset")
            self.reload(None, "Stream deck reset")

    # --- general options ----------------------------------------------------------------------
    def fill_options(self):
        for child in self.options_box.get_children():
            self.options_box.remove(child)
        opts = self.data["options"]

        def choice(text, items, current, key):
            row = Gtk.Box(spacing=12)
            lab = Gtk.Label(label=text, xalign=0)
            combo = Gtk.ComboBoxText()
            for v, t in items:
                combo.append(v, t)
            combo.set_active_id(current)
            label_for(lab, combo)
            combo.connect("changed", lambda c: c.get_active_id() and run(DECK, "set", key, c.get_active_id()))
            row.pack_start(lab, True, True, 0)
            row.pack_end(combo, False, False, 0)
            self.options_box.pack_start(row, False, False, 0)

        choice("Turns on with", [("typed", "External keyboard, once it has typed"),
                                 ("keyboard", "Any device with keys"), ("any", "External keyboard or mouse"),
                                 ("mouse", "External mouse only")], opts["trigger"], "trigger")
        choice("Trackpad gestures", [("deck", "With the stream deck"), ("always", "Always"), ("off", "Off")],
               opts["trackpad"], "trackpad")
        choice("Say the app a key opens", [("on", "On"), ("off", "Off")],
               "on" if opts["announce"] else "off", "announce")
        b = Gtk.Button(label="Trackpad gestures and devices (Settings)")
        b.connect("clicked", lambda _b: subprocess.Popen(["nova-settings", "streamdeck"], start_new_session=True))
        self.options_box.pack_start(b, False, False, 0)
        self.options_box.show_all()

    # --- dialogs ------------------------------------------------------------------------------
    def ask_value(self, kind, title):
        label = dict(self.data["custom"]).get(kind, kind)
        dialog = Gtk.Dialog(title=f"{label} for {title}", transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(12)
        caption = Gtk.Label(label=f"{label} for {title}", xalign=0)
        box.pack_start(caption, False, False, 0)
        if kind in ("app", "linda"):
            widget = Gtk.ComboBoxText()
            if kind == "app":
                for a in sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_id()),
                                key=lambda a: a.get_display_name().lower()):
                    widget.append(a.get_id().removesuffix(".desktop"), a.get_display_name())
            else:
                for word in self.data["linda"]:
                    widget.append(word, word)
            widget.set_active(0)
            get = widget.get_active_id
        else:
            hint = Gtk.Label(label=HINTS.get(kind, ""), xalign=0, wrap=True)
            box.pack_start(hint, False, False, 0)
            widget = name(Gtk.Entry(activates_default=True), f"{label} for {title}")
            get = lambda: widget.get_text().strip()  # noqa: E731
        label_for(caption, widget)
        box.pack_start(widget, False, False, 6)
        dialog.show_all()
        widget.grab_focus()
        answer = dialog.run()
        value = get() if answer == Gtk.ResponseType.OK else None
        dialog.destroy()
        return value

    def learn(self):
        dialog = Gtk.Dialog(title="Press the key", transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL)
        dialog.get_content_area().set_border_width(12)
        dialog.get_content_area().pack_start(
            Gtk.Label(label="Press the key to set. Escape cancels.", xalign=0), False, False, 6)
        proc = subprocess.Popen([DECK, "learn", "30"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        found = {}
        state = self.data.get("state") or {}
        window_keys = self.deck == "laptop" and not state.get("deck")

        def on_key(_w, event):
            if event.keyval == Gdk.KEY_Escape:
                dialog.response(Gtk.ResponseType.CANCEL)
                return True
            if not window_keys:
                return False
            found.update(deck="laptop", code=event.hardware_keycode - 8)
            dialog.response(Gtk.ResponseType.OK)
            return True

        def wait():
            out = proc.communicate()[0]
            try:
                found.update(json.loads(out))
                GLib.idle_add(dialog.response, Gtk.ResponseType.OK)
            except (ValueError, TypeError):
                pass
        dialog.connect("key-press-event", on_key)
        threading.Thread(target=wait, daemon=True).start()
        dialog.show_all()
        say("Press the key to set")
        answer = dialog.run()
        dialog.destroy()
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
        if answer != Gtk.ResponseType.OK or "code" not in found:
            return
        self.deck = found.get("deck") or self.deck
        code = found["code"]
        # A key not listed yet gets a row by being set to what it already does.
        if not any(r[0] == code for r in self.deck_data()["keys"]):
            pad = [] if self.deck == "laptop" else [self.deck]
            run(DECK, "set-key", str(code), "pass", *pad)
        self.reload(code, f"{found.get('name') or 'Key'} selected")

    def on_window_key(self, _w, event):
        if event.keyval == Gdk.KEY_F5:
            self.reload(self.current[0] if self.current else None, "Refreshed")
            return True
        return False


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.novaos.StreamDeck", flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.window = None

    def do_activate(self):
        if self.window is None:
            self.window = StreamDeck(self)
        self.window.show_all()
        self.window.present()


if __name__ == "__main__":
    raise SystemExit(App().run(None))

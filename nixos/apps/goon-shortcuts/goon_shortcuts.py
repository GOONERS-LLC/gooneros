#!/usr/bin/env python3
"""Nova OS Keyboard Shortcuts: every desktop shortcut in one list, each with
a Rebind button (and Reset/Clear), grouped and searchable.

Sources (all GSettings in MATE, so changes apply at once and survive rebuilds):
  * Nova OS shortcuts: MATE custom keybindings under /org/mate/desktop/keybindings/
    (apps, quick actions, Linda, Nova), set as defaults by keybindings.nix
  * Marco's window and global keybindings
  * mate-settings-daemon's media keys

MATE stores one shortcut per key as a string; "disabled" means none.
While waiting for a new shortcut the dialog grabs the keyboard, so Super combos can be captured.
"""
from __future__ import annotations

import re
import subprocess
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

CUSTOM_SCHEMA = "org.mate.control-center.keybinding"
CUSTOM_DIR = "/org/mate/desktop/keybindings/"
WIN = "org.mate.Marco.window-keybindings"
GLOBAL = "org.mate.Marco.global-keybindings"
MEDIA = "org.mate.SettingsDaemon.plugins.media-keys"

# Friendly names (and section) for the shortcuts people look for. Anything
# not listed still appears, under "More", with a name made from its key.
NAMED = {
    (GLOBAL, "panel-main-menu"): ("Open the apps menu", "Jump around"),
    (GLOBAL, "panel-run-dialog"): ("Run a command", "Jump around"),
    (GLOBAL, "switch-panels"): ("Jump to the panels", "Jump around"),
    (GLOBAL, "switch-panels-backward"): ("Jump to the panels, backwards", "Jump around"),
    (WIN, "activate-window-menu"): ("Open the window menu", "Jump around"),
    (GLOBAL, "switch-windows"): ("Switch windows", "Windows"),
    (GLOBAL, "switch-windows-backward"): ("Switch windows, backwards", "Windows"),
    (GLOBAL, "switch-group"): ("Switch windows of the same app", "Windows"),
    (GLOBAL, "cycle-windows"): ("Cycle windows directly", "Windows"),
    (GLOBAL, "show-desktop"): ("Show desktop", "Windows"),
    (WIN, "close"): ("Close window", "Windows"),
    (WIN, "minimize"): ("Minimize window", "Windows"),
    (WIN, "maximize"): ("Maximize window", "Windows"),
    (WIN, "unmaximize"): ("Restore window size", "Windows"),
    (WIN, "toggle-maximized"): ("Maximize or restore window", "Windows"),
    (WIN, "toggle-fullscreen"): ("Full screen", "Windows"),
    (WIN, "begin-move"): ("Move window with arrow keys", "Windows"),
    (WIN, "begin-resize"): ("Resize window with arrow keys", "Windows"),
    (WIN, "tile-to-side-w"): ("Snap window to the left half", "Windows"),
    (WIN, "tile-to-side-e"): ("Snap window to the right half", "Windows"),
    (WIN, "move-to-monitor-w"): ("Move window to the left monitor", "Windows"),
    (WIN, "move-to-monitor-e"): ("Move window to the right monitor", "Windows"),
    (GLOBAL, "switch-to-workspace-left"): ("Previous desktop", "Desktops"),
    (GLOBAL, "switch-to-workspace-right"): ("Next desktop", "Desktops"),
    (WIN, "move-to-workspace-left"): ("Move window to previous desktop", "Desktops"),
    (WIN, "move-to-workspace-right"): ("Move window to next desktop", "Desktops"),
    (GLOBAL, "run-command-screenshot"): ("Screenshot of the whole screen", "Screenshots"),
    (GLOBAL, "run-command-window-screenshot"): ("Screenshot of the current window", "Screenshots"),
    (GLOBAL, "run-command-terminal"): ("Open a terminal", "System"),
    (MEDIA, "screensaver"): ("Lock the screen", "System"),
    (MEDIA, "logout"): ("Log out", "System"),
    (MEDIA, "power"): ("Power off menu", "System"),
    (MEDIA, "home"): ("Open your home folder", "System"),
    (MEDIA, "calculator"): ("Open the calculator", "System"),
    (MEDIA, "www"): ("Open the browser", "System"),
    (MEDIA, "search"): ("Search", "System"),
    (MEDIA, "volume-up"): ("Volume up", "Sound and media"),
    (MEDIA, "volume-down"): ("Volume down", "Sound and media"),
    (MEDIA, "volume-mute"): ("Mute", "Sound and media"),
    (MEDIA, "mic-mute"): ("Mute the microphone", "Sound and media"),
    (MEDIA, "play"): ("Play or pause", "Sound and media"),
    (MEDIA, "next"): ("Next track", "Sound and media"),
    (MEDIA, "previous"): ("Previous track", "Sound and media"),
    (MEDIA, "magnifier"): ("Magnifier on/off", "Accessibility"),
    (MEDIA, "screenreader"): ("Screen reader on/off", "Accessibility"),
    (MEDIA, "on-screen-keyboard"): ("On-screen keyboard on/off", "Accessibility"),
}
SECTION_ORDER = ["Nova OS shortcuts", "Jump around", "Windows", "Desktops", "Screenshots",
                 "Sound and media", "System", "Accessibility", "More"]

# Keys that are not shortcuts.
SKIP = re.compile(r"(^custom-keybindings$|^help$)")


def schema_source() -> Gio.SettingsSchemaSource:
    return Gio.SettingsSchemaSource.get_default()


def humanize(key: str) -> str:
    return key.replace("-", " ").capitalize()


def accel_label(accel: str) -> str:
    if not accel or accel == "disabled":
        return ""
    key, mods = Gtk.accelerator_parse(accel)
    if key == 0 and mods == 0:
        return accel
    label = Gtk.accelerator_get_label(key, mods)
    return (label.replace("Super", "Win").replace("Primary", "Ctrl").replace("Mod4", "Win")
            .replace("Page_Up", "Page Up").replace("Page_Down", "Page Down"))


class Entry:
    """One shortcut: a MATE GSettings string key ("disabled" when unset)."""

    def __init__(self, title: str, section: str, settings: Gio.Settings, key: str,
                 *, custom_path: str = "") -> None:
        self.title, self.section, self.settings, self.key = title, section, settings, key
        self.custom_path = custom_path

    def accels(self) -> list[str]:
        value = self.settings.get_value(self.key).unpack()
        if isinstance(value, str):
            return [value] if value and value != "disabled" else []
        return [v for v in value if v and v != "disabled"]

    def set_accels(self, accels: list[str]) -> None:
        empty = "" if self.custom_path else "disabled"
        if self.settings.get_value(self.key).get_type_string() == "as":
            self.settings.set_strv(self.key, accels)
        else:
            self.settings.set_string(self.key, accels[0] if accels else empty)

    def reset(self) -> None:
        self.settings.reset(self.key)

    def label(self) -> str:
        labels = [accel_label(a) for a in self.accels()]
        return ", ".join(l for l in labels if l) or "Not set"


def custom_paths() -> list[str]:
    """MATE custom keybindings: the folders under /org/mate/desktop/keybindings/."""
    try:
        out = subprocess.run(["dconf", "list", CUSTOM_DIR], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [CUSTOM_DIR + line for line in out.split() if line.endswith("/")]


def collect() -> list[Entry]:
    src = schema_source()
    entries: list[Entry] = []

    if src.lookup(CUSTOM_SCHEMA, True):
        for path in custom_paths():
            s = Gio.Settings.new_with_path(CUSTOM_SCHEMA, path)
            name = s.get_string("name") or path.rstrip("/").rsplit("/", 1)[-1]
            entries.append(Entry(name, "Nova OS shortcuts", s, "binding", custom_path=path))

    for schema_id in (GLOBAL, WIN, MEDIA):
        schema = src.lookup(schema_id, True)
        if schema is None:
            continue
        settings = Gio.Settings.new(schema_id)
        for key in sorted(schema.list_keys()):
            if SKIP.search(key):
                continue
            vtype = schema.get_key(key).get_value_type().dup_string()
            if vtype not in ("s", "as"):
                continue
            if (schema_id, key) in NAMED:
                title, section = NAMED[(schema_id, key)]
            else:
                title, section = humanize(key), "More"
            entries.append(Entry(title, section, settings, key))
    order = {name: i for i, name in enumerate(SECTION_ORDER)}
    named_order = {v[0]: i for i, v in enumerate(NAMED.values())}
    entries.sort(key=lambda e: (order.get(e.section, 99), named_order.get(e.title, 999), e.title))
    return entries


class CaptureDialog(Gtk.Dialog):
    """Waits for one key combination. Esc cancels, Backspace clears."""

    def __init__(self, parent: Gtk.Window, title: str) -> None:
        super().__init__(title="Rebind shortcut", transient_for=parent, modal=True)
        self.set_default_size(460, 160)
        self.result: str | None = None  # None = cancelled, "" = cleared
        box = self.get_content_area()
        box.set_border_width(18)
        box.set_spacing(10)
        head = Gtk.Label(xalign=0)
        head.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        head.set_line_wrap(True)
        hint = Gtk.Label(label="Press the new shortcut now.\nEscape cancels. Backspace removes the shortcut.",
                         xalign=0)
        box.add(head)
        box.add(hint)
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.connect("key-press-event", self.on_key)
        self.connect("map-event", self.on_map)
        self.get_accessible().set_name(f"Press the new shortcut for {title}")
        self._seat = None

    def on_map(self, *_a) -> bool:
        # Grab the keyboard so every key comes here (inhibits system shortcuts).
        try:
            seat = self.get_display().get_default_seat()
            if seat.grab(self.get_window(), Gdk.SeatCapabilities.KEYBOARD, False,
                         None, None, None) == Gdk.GrabStatus.SUCCESS:
                self._seat = seat
        except Exception:
            pass
        return False

    def release(self) -> None:
        if self._seat is not None:
            self._seat.ungrab()
            self._seat = None

    def on_key(self, _w, event: Gdk.EventKey) -> bool:
        keyval = Gdk.keyval_to_lower(event.keyval)
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        name = Gdk.keyval_name(keyval) or ""
        if name in {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
                    "Super_L", "Super_R", "Meta_L", "Meta_R", "ISO_Level3_Shift", "Caps_Lock"}:
            return True
        if mods == 0 and keyval == Gdk.KEY_Escape:
            self.response(Gtk.ResponseType.CANCEL)
            return True
        if mods == 0 and keyval == Gdk.KEY_BackSpace:
            self.result = ""
            self.response(Gtk.ResponseType.OK)
            return True
        # Wayland reports Win as both Super and Mod4: keep only Super.
        if mods & Gdk.ModifierType.SUPER_MASK:
            mods &= ~Gdk.ModifierType.MOD4_MASK
        if mods & Gdk.ModifierType.MOD1_MASK:
            mods &= ~Gdk.ModifierType.META_MASK
        accel = Gtk.accelerator_name(keyval, mods)
        accel = accel.replace("<Mod4>", "<Super>")
        self.result = accel
        self.response(Gtk.ResponseType.OK)
        return True


class ShortcutsWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="Keyboard Shortcuts")
        self.set_default_size(820, 680)
        self.set_icon_name("preferences-desktop-keyboard-shortcuts")
        self.entries = collect()

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.set_border_width(12)
        self.add(outer)
        intro = Gtk.Label(xalign=0)
        intro.set_line_wrap(True)
        intro.set_markup("Every desktop shortcut. Choose <b>Rebind</b> and press the new keys. "
                         "Linda's own keys (Caps Lock or Insert plus a key, NVDA's commands) are listed by "
                         "Linda itself: Linda key + 1 turns on input help, Linda key + Alt + G lists the Nova OS ones.")
        outer.pack_start(intro, False, False, 0)
        self.search = Gtk.SearchEntry(placeholder_text="Search shortcuts")
        self.search.get_accessible().set_name("Search shortcuts")
        self.search.connect("search-changed", lambda *_: self.listbox.invalidate_filter())
        outer.pack_start(self.search, False, False, 0)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        outer.pack_start(scroller, True, True, 0)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.set_filter_func(self._filter)
        self.listbox.set_header_func(self._header)
        scroller.add(self.listbox)
        self.rows: dict[Gtk.ListBoxRow, Entry] = {}
        self.labels: dict[Entry, Gtk.Label] = {}
        self._rebind_buttons: dict[Entry, Gtk.Button] = {}
        for entry in self.entries:
            self.listbox.add(self._row(entry))

    # ---------------------------------------------------------------- rows
    def _row(self, entry: Entry) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow(activatable=False)
        box = Gtk.Box(spacing=10)
        box.set_border_width(6)
        title = Gtk.Label(label=entry.title, xalign=0)
        title.set_line_wrap(True)
        keys = Gtk.Label(label=entry.label(), xalign=1)
        keys.get_style_context().add_class("dim-label")
        rebind = Gtk.Button(label="Rebind")
        rebind.get_accessible().set_name(f"Rebind {entry.title}, now {entry.label()}")
        rebind.connect("clicked", lambda *_: self.rebind(entry))
        reset = Gtk.Button(label="Clear" if entry.single else "Reset")
        reset.get_accessible().set_name(
            f"{'Clear' if entry.single else 'Reset'} {entry.title}")
        reset.connect("clicked", lambda *_: self.reset(entry))
        box.pack_start(title, True, True, 0)
        box.pack_start(keys, False, False, 0)
        box.pack_start(rebind, False, False, 0)
        box.pack_start(reset, False, False, 0)
        row.add(box)
        self.rows[row] = entry
        self.labels[entry] = keys
        self._rebind_buttons[entry] = rebind
        return row

    def _refresh(self, entry: Entry) -> None:
        self.labels[entry].set_text(entry.label())
        self._rebind_buttons[entry].get_accessible().set_name(
            f"Rebind {entry.title}, now {entry.label()}")

    def _filter(self, row: Gtk.ListBoxRow) -> bool:
        q = self.search.get_text().strip().lower()
        if not q:
            return True
        e = self.rows[row]
        return q in e.title.lower() or q in e.label().lower() or q in e.section.lower()

    def _header(self, row: Gtk.ListBoxRow, before: Gtk.ListBoxRow | None) -> None:
        section = self.rows[row].section
        if before is not None and self.rows[before].section == section:
            row.set_header(None)
            return
        label = Gtk.Label(xalign=0)
        label.set_markup(f"<b>{GLib.markup_escape_text(section)}</b>")
        label.set_margin_top(12)
        label.set_margin_start(6)
        row.set_header(label)

    # ---------------------------------------------------------------- actions
    def rebind(self, entry: Entry) -> None:
        dialog = CaptureDialog(self, entry.title)
        dialog.show_all()
        response = dialog.run()
        accel = dialog.result
        dialog.release()
        dialog.destroy()
        if response != Gtk.ResponseType.OK or accel is None:
            return
        if accel == "":
            entry.set_accels([])
            self._refresh(entry)
            return
        clash = [e for e in self.entries if e is not entry and accel in e.accels()]
        if clash:
            names = "\n".join(f"• {e.title}" for e in clash)
            ask = Gtk.MessageDialog(transient_for=self, modal=True,
                                    message_type=Gtk.MessageType.QUESTION,
                                    buttons=Gtk.ButtonsType.YES_NO,
                                    text=f"{accel_label(accel)} is already used")
            ask.format_secondary_text(f"{names}\n\nUse it for “{entry.title}” instead?")
            ok = ask.run() == Gtk.ResponseType.YES
            ask.destroy()
            if not ok:
                return
            for e in clash:
                e.set_accels([a for a in e.accels() if a != accel])
                self._refresh(e)
        entry.set_accels([accel])
        self._refresh(entry)

    def reset(self, entry: Entry) -> None:
        if entry.single:
            entry.set_accels([])
        else:
            entry.reset()
        self._refresh(entry)


class App(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="os.gooner.Shortcuts")

    def do_activate(self) -> None:
        win = self.get_active_window() or ShortcutsWindow(self)
        win.show_all()
        win.present()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))

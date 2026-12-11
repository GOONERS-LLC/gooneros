#!/usr/bin/env python3
"""Nova Launchpad: every app as a big icon on a dark full-screen grid, like macOS Launchpad.

Double-tap Super to open it (one tap is Nova Search). Typing filters the apps at once; the arrow
keys move through the grid, Enter opens the selected app, Escape
closes it, as does clicking another window. Linda reads each icon by its app name, and "3 apps" after each search.
"""
import subprocess

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

APP_ID = "org.novaos.Launchpad"
ICON = 72
CSS = b"""
.launchpad { background-color: rgba(0, 0, 0, 0.88); }
.launchpad entry { font-size: 18px; padding: 8px 14px; border-radius: 20px; min-width: 420px; }
.launchpad flowboxchild { padding: 14px; border-radius: 16px; }
.launchpad flowboxchild:selected, .launchpad flowboxchild:focus { background-color: rgba(255, 255, 255, 0.18); }
.launchpad .name { color: #ffffff; font-size: 13px; }
"""


def say(text):
    try:
        subprocess.Popen(["linda-speak", "--", text], start_new_session=True)
    except OSError:
        pass


class Launchpad(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Launchpad")
        self.get_style_context().add_class("launchpad")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)
        self.set_app_paintable(True)
        self.fullscreen()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        box.set_border_width(48)
        self.add(box)

        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text("Search apps")
        self.entry.get_accessible().set_name("Search apps")
        self.entry.set_halign(Gtk.Align.CENTER)
        self.entry.connect("search-changed", self.on_search)
        self.entry.connect("activate", lambda _e: self.open_first())
        self.entry.connect("key-press-event", self.on_entry_key)
        box.pack_start(self.entry, False, False, 0)

        self.grid = Gtk.FlowBox()
        self.grid.set_valign(Gtk.Align.START)
        self.grid.set_homogeneous(True)
        self.grid.set_max_children_per_line(8)
        self.grid.set_min_children_per_line(4)
        self.grid.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.grid.set_activate_on_single_click(True)
        self.grid.get_accessible().set_name("Apps")
        self.grid.connect("child-activated", lambda _g, child: self.launch(child))
        self.grid.set_filter_func(self.visible)
        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.grid)
        box.pack_start(scroller, True, True, 0)

        apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show()),
                      key=lambda a: a.get_display_name().lower())
        for info in apps:
            self.grid.add(self.tile(info))

        self.connect("key-press-event", self.on_key)
        self.connect("focus-out-event", lambda *_a: GLib.timeout_add(200, self.close_if_unfocused))

    def tile(self, info):
        child = Gtk.FlowBoxChild()
        child.info = info
        child.words = " ".join([info.get_display_name(), info.get_description() or "",
                                " ".join(getattr(info, "get_keywords", lambda: [])() or [])]).lower()
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        icon = info.get_icon()
        image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DIALOG) if icon else Gtk.Image.new_from_icon_name(
            "application-x-executable", Gtk.IconSize.DIALOG)
        image.set_pixel_size(ICON)
        inner.pack_start(image, False, False, 0)
        label = Gtk.Label(label=info.get_display_name())
        label.set_ellipsize(3)
        label.set_max_width_chars(14)
        label.get_style_context().add_class("name")
        inner.pack_start(label, False, False, 0)
        child.add(inner)
        child.get_accessible().set_name(info.get_display_name())
        return child

    def visible(self, child):
        query = self.entry.get_text().strip().lower()
        return not query or all(word in child.words for word in query.split())

    def shown(self):
        return [c for c in self.grid.get_children() if c.get_child_visible() and self.visible(c)]

    def on_search(self, _entry):
        self.grid.invalidate_filter()
        shown = self.shown()
        if shown:
            self.grid.select_child(shown[0])
        if self.entry.get_text().strip():
            GLib.timeout_add(450, self.say_count, self.entry.get_text())

    def say_count(self, text):
        if text == self.entry.get_text():
            shown = self.shown()
            say(f"{len(shown)} apps" + (f", first {shown[0].info.get_display_name()}" if shown else ""))
        return False

    def open_first(self):
        selected = self.grid.get_selected_children() or self.shown()
        if selected:
            self.launch(selected[0])

    def launch(self, child):
        try:
            child.info.launch([], None)
        except GLib.Error as err:
            print(f"nova-launchpad: {err}", flush=True)
            return
        self.get_application().quit()

    def on_entry_key(self, _entry, event):
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
            shown = self.shown()
            if shown:
                self.grid.select_child(shown[0])
                shown[0].grab_focus()
            return True
        return False

    def on_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape:
            self.get_application().quit()
            return True
        # Typing anywhere goes to the search box.
        if not self.entry.has_focus() and event.string and event.string.isprintable() \
                and not event.state & Gdk.ModifierType.CONTROL_MASK and event.keyval != Gdk.KEY_space:
            self.entry.grab_focus_without_selecting()
            self.entry.set_position(-1)
            return self.entry.event(event)
        return False

    def close_if_unfocused(self):
        if not self.is_active():
            self.get_application().quit()
        return False


class LaunchpadApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        if self.window is not None:
            self.quit()      # opening it again closes it
            return
        self.window = Launchpad(self)
        self.window.show_all()
        self.window.present_with_time(Gtk.get_current_event_time() or 0)
        self.window.entry.grab_focus()
        say("Launchpad")


if __name__ == "__main__":
    raise SystemExit(LaunchpadApp().run(None))

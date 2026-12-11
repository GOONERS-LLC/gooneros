#!/usr/bin/env python3
"""Nova Search: Spotlight's look with Windows search's results.

Tap Super (or press Super+S) and type. A wide search bar sits in the upper third of the screen.
Results open under it: a list on the left with icons and a preview of the selected one on the right.
Groups come Best match first, as in Windows search: apps, settings, Nova OS actions, files in your home folder,
a calculator answer and a Google search, which opens in Google Chrome.
The best match is selected as you type and Linda reads it, so Enter opens it at once.
Up and Down move through the rest, Escape closes the window. Apps you open often rank higher.

Built for Linda: the search box and every result are plain GTK widgets with spoken names
("Firefox, app"), and Down moves from the box into the results.
"""
import ast
import difflib
import json
import time
import operator
import os
import subprocess
import threading
import urllib.parse

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

try:  # GLib 2.86 moved DesktopAppInfo to GioUnix.
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix  # noqa: E402
    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ValueError, ImportError):
    DesktopAppInfo = Gio.DesktopAppInfo

APP_ID = "org.novaos.Search"
MAX_PER_GROUP = {"Best match": 1, "Applications": 6, "Settings": 4, "Actions": 4, "Files": 5, "Calculator": 1, "Web": 1}
FILE_INDEX_MAX = 20000
FILE_INDEX_DEPTH = 5
WIDTH = 760
LIST_WIDTH = 420
HISTORY = os.path.join(GLib.get_user_data_dir(), "nova-search", "history.json")
# Nova Settings, Nova apps, writes these. Every one is on unless turned off there.
SETTINGS = os.path.join(GLib.get_user_config_dir(), "nova-search", "settings.json")


def setting(key):
    try:
        with open(SETTINGS) as fh:
            return bool(json.load(fh).get(key, True))
    except (OSError, ValueError):
        return True
SPEAK_DELAY_MS = 450
DOUBLE_TAP = 0.5  # seconds: two Super taps this close open Launchpad  # Linda reads the best match once typing pauses this long.
BROWSER = "google-chrome.desktop"  # Nova OS's browser; the default browser is used if it is missing.

# Nova OS actions: (name, keywords, command, icon name). Commands are on PATH in Nova OS.
ACTIONS = [
    ("Turn screen reader off or on", "linda screen reader narrator", ["screen-reader-toggle"], "preferences-desktop-accessibility"),
    ("Power saver", "battery low power mode", ["low-power-mode"], "battery"),
    ("Game mode", "gaming performance", ["game-mode"], "applications-games"),
    ("Lock the computer", "lock screen", ["mate-screensaver-command", "--lock"], "system-lock-screen"),
    ("Log out", "sign out logout", ["mate-session-save", "--logout-dialog"], "system-log-out"),
    ("Shut down", "power off turn off", ["mate-session-save", "--shutdown-dialog"], "system-shutdown"),
    ("Restart", "reboot", ["mate-session-save", "--shutdown-dialog"], "system-reboot"),
    ("About this device", "system info hardware", ["about-your-device"], "computer"),
    ("Error report", "problem bug report", ["novaos-report"], "dialog-warning"),
]

CSS = b"""
window.gooner-search { background-color: transparent; }
.panel {
  background-color: rgba(30, 30, 36, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 18px;
}
.bar { padding: 10px 18px; }
.bar image { color: rgba(255, 255, 255, 0.6); }
entry.query {
  font-size: 28px;
  font-weight: 300;
  min-height: 52px;
  padding: 0;
  color: #ffffff;
  background: none;
  border: none;
  box-shadow: none;
}
.divider { background-color: rgba(255, 255, 255, 0.12); min-height: 1px; }
list, list row { background-color: transparent; color: #ffffff; }
list { padding: 6px; }
list row { padding: 5px 10px; border-radius: 8px; }
list row:selected, list row:focus { background-color: #DA291C; }
list row:selected .subtitle, list row:focus .subtitle { color: rgba(255, 255, 255, 0.85); }
.group { font-size: 11px; font-weight: bold; color: rgba(255, 255, 255, 0.5); padding: 8px 10px 2px 10px; }
.title { font-size: 15px; }
.subtitle { font-size: 11px; color: rgba(255, 255, 255, 0.55); }
.preview { padding: 28px 20px; border-left: 1px solid rgba(255, 255, 255, 0.12); }
.preview-title { font-size: 20px; font-weight: bold; color: #ffffff; }
.preview-answer { font-size: 40px; font-weight: 300; color: #ffffff; }
.preview-sub { font-size: 12px; color: rgba(255, 255, 255, 0.6); }
.preview-kind { font-size: 11px; font-weight: bold; color: rgba(255, 255, 255, 0.45); }
"""

# --- calculator (Spotlight: type a sum, see the answer) --------------------------------------
_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def calculate(text):
    """The value of a plain arithmetic expression, or None. Only numbers and + - * / % ** ( )."""
    expr = text.replace("x", "*").replace("×", "*").replace("÷", "/").replace("^", "**").strip()
    if not expr or not any(c.isdigit() for c in expr) or not any(c in "+-*/%" for c in expr):
        return None

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            if isinstance(node.op, ast.Pow) and abs(ev(node.right)) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("not arithmetic")

    try:
        value = ev(ast.parse(expr, mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value:.10g}" if isinstance(value, float) else str(value)


# --- matching ---------------------------------------------------------------------------------
def score(query, name, keywords="", typos=True):
    """Higher is better; 0 means no match.

    Whole name 100, name start 80, word start 60, initials ("vsc" for Visual Studio Code) 55,
    every typed word starting a word of the name 50, anywhere in the name 40, keywords 20,
    one typo in a word of 4 or more letters ("spotfy") 15.
    """
    q, n = query.lower().strip(), name.lower()
    if not q:
        return 0
    if n == q:
        return 100
    if n.startswith(q):
        return 80
    words = n.replace("-", " ").replace("_", " ").split()
    if any(word.startswith(q) for word in words):
        return 60
    if len(q) >= 2 and len(words) >= 2 and "".join(w[0] for w in words).startswith(q):
        return 55
    parts = q.split()
    if len(parts) > 1 and all(any(w.startswith(p) for w in words) for p in parts):
        return 50
    if q in n:
        return 40
    if q in keywords.lower():
        return 20
    if typos and len(q) >= 4 and any(difflib.SequenceMatcher(None, q, w[: len(q) + 1]).ratio() >= 0.8 for w in words):
        return 15
    return 0


class History:
    """What was opened for which search, so Nova Search learns: Windows search does the same."""

    def __init__(self):
        try:
            with open(HISTORY) as fh:
                self.data = json.load(fh)
        except (OSError, ValueError):
            self.data = {}

    def boost(self, title):
        entry = self.data.get(title)
        if not entry:
            return 0
        days = (time.time() - entry.get("last", 0)) / 86400
        # Up to 30 points: 3 for each open, less when it has not been opened for weeks.
        return min(30, 3 * entry.get("count", 0)) * (1.0 if days < 14 else 0.5)

    def record(self, title):
        entry = self.data.setdefault(title, {"count": 0})
        entry["count"] = entry.get("count", 0) + 1
        entry["last"] = time.time()
        try:
            os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
            with open(HISTORY, "w") as fh:
                json.dump(self.data, fh)
        except OSError:
            pass


def file_icon(path):
    if os.path.isdir(path):
        return Gio.ThemedIcon.new("folder")
    content_type, _uncertain = Gio.content_type_guess(path, None)
    return Gio.content_type_get_icon(content_type)


def browser_app():
    """Google Chrome if it is installed, else the default web browser."""
    try:
        app = DesktopAppInfo.new(BROWSER)
    except TypeError:
        app = None
    return app or Gio.AppInfo.get_default_for_uri_scheme("https")


def browser_icon():
    app = browser_app()
    return (app.get_icon() if app else None) or Gio.ThemedIcon.new("web-browser")


def open_in_browser(url):
    app = browser_app()
    if app is not None:
        app.launch_uris([url], None)
    else:
        Gio.AppInfo.launch_default_for_uri(url, None)


class Result:
    def __init__(self, group, title, subtitle, kind, activate, rank, icon=None):
        self.group, self.title, self.subtitle, self.kind = group, title, subtitle, kind
        self.activate, self.rank, self.icon = activate, rank, icon


class Searcher:
    """Apps, actions, files, calculator and web: everything the box searches. No window needed."""

    def __init__(self, copy):
        self.copy = copy
        self.history = History()
        self.apps = []
        self.files = []
        self.load_apps()

    def load_apps(self):
        self.apps = []
        for info in Gio.AppInfo.get_all():
            if not info.should_show():
                continue
            desktop = hasattr(info, "get_categories")
            categories = (info.get_categories() or "") if desktop else ""
            keywords = " ".join(info.get_keywords() or []) if desktop else ""
            if desktop and info.get_generic_name():
                keywords += " " + info.get_generic_name()  # "File Manager" finds Caja
            is_setting = "Settings" in categories.split(";")
            self.apps.append((info, keywords + " " + (info.get_description() or ""), is_setting))

    def index_files(self, done=None):
        home = os.path.expanduser("~")
        found = []
        base_depth = home.rstrip("/").count("/")
        for root, dirs, files in os.walk(home):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
            if root.count("/") - base_depth >= FILE_INDEX_DEPTH:
                dirs[:] = []
            for name in dirs + files:
                if not name.startswith("."):
                    found.append(os.path.join(root, name))
            if len(found) >= FILE_INDEX_MAX:
                break
        self.files = found
        if done is not None:
            GLib.idle_add(done)

    # --- searching (Searcher) --------------------------------------------------------------------------
    def search(self, query):
        out = []
        typos, learn = setting("typos"), setting("learn")
        score_ = lambda q, n, k="": score(q, n, k, typos)  # noqa: E731
        for info, keywords, is_setting in self.apps:
            rank = score_(query, info.get_display_name(), keywords)
            if rank:
                group = "Settings" if is_setting else "Applications"
                kind = "setting" if is_setting else "app"
                out.append(Result(group, info.get_display_name(), info.get_description() or "", kind,
                                  lambda i=info: i.launch([], None), rank, info.get_icon()))
        for name, keywords, command, icon in ACTIONS:
            rank = score_(query, name, keywords)
            if rank:
                out.append(Result("Actions", name, "Nova OS", "action",
                                  lambda c=command: subprocess.Popen(c, start_new_session=True), rank,
                                  Gio.ThemedIcon.new(icon)))
        if len(query) >= 2 and setting("files"):
            for path in self.files:
                # Files rank at half weight: an app or setting with the same name wins Best match.
                rank = score_(query, os.path.basename(path)) // 2
                if rank:
                    folder = os.path.dirname(path).replace(os.path.expanduser("~"), "Home", 1)
                    kind = "folder" if os.path.isdir(path) else "file"
                    out.append(Result("Files", os.path.basename(path), folder, kind,
                                      lambda p=path: Gio.AppInfo.launch_default_for_uri(
                                          GLib.filename_to_uri(p, None), None), rank, file_icon(path)))
        answer = calculate(query) if setting("calculator") else None
        if answer is not None:
            out.append(Result("Calculator", answer, f"{query} = {answer}. Enter copies it", "answer",
                              lambda a=answer: self.copy(a), 90, Gio.ThemedIcon.new("accessories-calculator")))
        if setting("web"):
            out.append(Result("Web", f"Search Google for {query}", "Opens in Google Chrome", "web",
                          lambda q=query: open_in_browser("https://www.google.com/search?q=" + urllib.parse.quote(q)),
                          1, browser_icon()))

        # Best match first (Windows search; Spotlight calls it Top Hit), then each group in a fixed order, best first inside it.
        order = ["Calculator", "Applications", "Settings", "Actions", "Files", "Web"]
        for r in out:
            if r.group in ("Applications", "Settings", "Actions", "Files"):
                r.rank += self.history.boost(r.title) if learn else 0
        out.sort(key=lambda r: (-r.rank, r.title.lower()))
        best = next((r for r in out if r.group != "Web"), None)
        grouped = []
        if best:
            grouped.append(Result("Best match", best.title, best.subtitle, best.kind, best.activate, best.rank, best.icon))
        for group in order:
            members = [r for r in out if r.group == group and r is not best]
            grouped.extend(members[: MAX_PER_GROUP[group]])
        return grouped



class SearchWindow(Gtk.ApplicationWindow):
    """Spotlight layout: a wide bar in the upper third, then a result list and a preview pane."""

    def __init__(self, app):
        super().__init__(application=app, title="Nova Search")
        self.get_style_context().add_class("gooner-search")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_resizable(False)
        self.set_default_size(WIDTH, -1)
        self.set_app_paintable(True)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None and self.get_screen().is_composited():
            self.set_visual(visual)  # rounded, see-through corners when Marco composites

        self.searcher = Searcher(self.copy)
        self._speak_id = 0
        self._spoken = ""
        threading.Thread(target=self.searcher.index_files, args=(self.refresh,), daemon=True).start()

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        panel.get_style_context().add_class("panel")
        self.add(panel)

        bar = Gtk.Box(spacing=12)
        bar.get_style_context().add_class("bar")
        bar.pack_start(Gtk.Image.new_from_icon_name("edit-find-symbolic", Gtk.IconSize.DND), False, False, 0)
        self.entry = Gtk.Entry()
        self.entry.get_style_context().add_class("query")
        self.entry.set_placeholder_text("Nova Search")
        self.entry.set_has_frame(False)
        self.entry.get_accessible().set_name("Search")
        self.entry.connect("changed", self.on_changed)
        self.entry.connect("activate", self.on_entry_activate)
        self.entry.connect("key-press-event", self.on_entry_key)
        bar.pack_start(self.entry, True, True, 0)
        panel.pack_start(bar, False, False, 0)

        # Everything below the bar is hidden until there are results, as in Spotlight.
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.body.set_no_show_all(True)
        divider = Gtk.Box()
        divider.get_style_context().add_class("divider")
        self.body.pack_start(divider, False, False, 0)
        split = Gtk.Box()
        self.body.pack_start(split, True, True, 0)
        panel.pack_start(self.body, True, True, 0)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_size_request(LIST_WIDTH, -1)
        self.scroller.set_min_content_height(360)
        self.scroller.set_max_content_height(420)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.listbox.get_accessible().set_name("Results")
        self.listbox.connect("row-activated", lambda _lb, row: self.launch(row))
        self.listbox.connect("row-selected", self.on_row_selected)
        self.listbox.connect("key-press-event", self.on_list_key)
        self.scroller.add(self.listbox)
        split.pack_start(self.scroller, False, False, 0)

        # Preview of the selected result (Spotlight's right-hand pane). Linda reads the list rows.
        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        preview.get_style_context().add_class("preview")
        preview.set_valign(Gtk.Align.FILL)
        self.preview_icon = Gtk.Image()
        self.preview_icon.set_pixel_size(96)
        self.preview_title = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=22)
        self.preview_sub = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=30)
        self.preview_kind = Gtk.Label()
        self.preview_sub.get_style_context().add_class("preview-sub")
        self.preview_kind.get_style_context().add_class("preview-kind")
        for widget in (self.preview_icon, self.preview_title, self.preview_sub, self.preview_kind):
            preview.pack_start(widget, False, False, 0)
        split.pack_start(preview, True, True, 0)

        self.connect("key-press-event", self.on_window_key)
        self.connect("focus-out-event", self.on_focus_out)
        self.results = []

    def copy(self, text):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).store()

    # --- showing ----------------------------------------------------------------------------
    def refresh(self):
        self.on_changed(self.entry)
        return False

    def on_changed(self, entry):
        query = entry.get_text().strip()
        for child in self.listbox.get_children():
            self.listbox.remove(child)
        self.results = self.searcher.search(query) if query else []
        last_group = None
        for result in self.results:
            if result.group != last_group:
                header = Gtk.Label(label=result.group, xalign=0)
                header.get_style_context().add_class("group")
                row = Gtk.ListBoxRow(selectable=False, activatable=False)
                row.set_can_focus(False)
                row.add(header)
                self.listbox.add(row)
                last_group = result.group
            self.listbox.add(self.make_row(result))
        if self.results:
            self.body.set_no_show_all(False)
            self.body.show_all()
            self.listbox.select_row(self.selected_rows()[0])
        else:
            self.body.hide()
        self.queue_speak()
        self.resize(WIDTH, 1)

    def queue_speak(self):
        # Focus stays in the box while typing, so Linda would not hear the selection move.
        # Once typing pauses, say the best match, as Narrator does in Windows search.
        if self._speak_id:
            GLib.source_remove(self._speak_id)
        self._speak_id = GLib.timeout_add(SPEAK_DELAY_MS, self.speak_best)

    def speak_best(self):
        self._speak_id = 0
        if not self.entry.has_focus() or not setting("speak_best"):
            return False
        best = self.results[0] if self.results else None
        text = f"Best match: {best.title}, {best.kind}" if best else ""
        if not self.entry.get_text().strip():
            text = ""
        elif not best:
            text = "No results"
        if text and text != self._spoken:
            self._spoken = text
            try:
                subprocess.Popen(["linda-speak", "--", text], start_new_session=True)
            except OSError:
                pass
        return False

    def make_row(self, result):
        row = Gtk.ListBoxRow()
        row.result = result
        line = Gtk.Box(spacing=10)
        icon = Gtk.Image.new_from_gicon(result.icon, Gtk.IconSize.DND) if result.icon else Gtk.Image()
        icon.set_pixel_size(32)
        line.pack_start(icon, False, False, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label=result.title, xalign=0)
        title.set_ellipsize(3)  # Pango.EllipsizeMode.END
        title.get_style_context().add_class("title")
        box.pack_start(title, False, False, 0)
        if result.subtitle:
            sub = Gtk.Label(label=result.subtitle, xalign=0)
            sub.set_ellipsize(3)
            sub.get_style_context().add_class("subtitle")
            box.pack_start(sub, False, False, 0)
        line.pack_start(box, True, True, 0)
        row.add(line)
        # What Linda says on this row: "Firefox, app" or "Best match: Firefox, app".
        prefix = "Best match: " if result.group == "Best match" else ""
        row.get_accessible().set_name(f"{prefix}{result.title}, {result.kind}")
        return row

    def on_row_selected(self, _listbox, row):
        result = getattr(row, "result", None)
        if result is None:
            return
        if result.icon:
            self.preview_icon.set_from_gicon(result.icon, Gtk.IconSize.DIALOG)
        else:
            self.preview_icon.clear()
        self.preview_icon.set_pixel_size(96)
        style = self.preview_title.get_style_context()
        answer = result.kind == "answer"
        style.remove_class("preview-answer" if not answer else "preview-title")
        style.add_class("preview-answer" if answer else "preview-title")
        self.preview_title.set_text(result.title)
        self.preview_sub.set_text(result.subtitle)
        self.preview_kind.set_text(result.kind.upper())

    def place(self):
        # Spotlight sits centred, a fifth of the way down the screen, and grows downwards only.
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_geometry()
        self.move(area.x + (area.width - WIDTH) // 2, area.y + area.height // 5)

    # --- keys -------------------------------------------------------------------------------
    def selected_rows(self):
        return [r for r in self.listbox.get_children() if r.get_selectable()]

    def on_entry_activate(self, _entry):
        row = self.listbox.get_selected_row()
        if row is not None:
            self.launch(row)

    def on_entry_key(self, _entry, event):
        if event.keyval == Gdk.KEY_Down and self.results:
            rows = self.selected_rows()
            if rows:
                self.listbox.select_row(rows[0])
                rows[0].grab_focus()
            return True
        return False

    def on_list_key(self, _listbox, event):
        rows = self.selected_rows()
        if event.keyval == Gdk.KEY_Up and rows and self.listbox.get_selected_row() is rows[0]:
            self.entry.grab_focus_without_selecting()
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            row = self.listbox.get_selected_row()
            if row is not None:
                self.launch(row)
            return True
        # Typing in the list goes back to the search box, as in Windows search.
        if event.string and event.string.isprintable() and not event.state & Gdk.ModifierType.CONTROL_MASK:
            self.entry.grab_focus_without_selecting()
            self.entry.set_position(-1)
            return self.entry.event(event)
        return False

    def on_window_key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close_search()
            return True
        return False

    def on_focus_out(self, *_args):
        # Spotlight closes when you click elsewhere.
        GLib.timeout_add(150, self.close_if_unfocused)
        return False

    def close_if_unfocused(self):
        if not self.is_active():
            self.close_search()
        return False

    def launch(self, row):
        result = getattr(row, "result", None)
        if result is None:
            return
        try:
            result.activate()
        except (GLib.Error, OSError) as err:
            print(f"gooner-search: could not open {result.title}: {err}", flush=True)
            return
        if result.kind in ("app", "setting", "action", "file", "folder") and setting("learn"):
            self.searcher.history.record(result.title)
        self.close_search()

    def close_search(self):
        self.get_application().quit()

    def show_search(self):
        self.entry.set_text("")
        self.place()
        self.show_all()
        self.body.hide()
        self.present_with_time(Gtk.get_current_event_time() or 0)
        self.entry.grab_focus()


class SearchApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.window = None
        self.opened_at = 0.0

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        # A second Super tap within half a second is a double tap: Launchpad, the full-screen
        # app grid. A later second tap closes the search (Spotlight and Windows both do).
        if self.window is not None and self.window.get_visible():
            if time.monotonic() - self.opened_at < DOUBLE_TAP:
                try:
                    subprocess.Popen(["nova-launchpad"], start_new_session=True)
                except OSError:
                    pass
            self.quit()
            return
        self.window = SearchWindow(self)
        self.opened_at = time.monotonic()
        self.window.show_search()


def main():
    if os.environ.get("GOONER_SEARCH_TEST"):
        # Test hook: print the results for one query and exit, no window.
        searcher = Searcher(copy=lambda _text: None)
        searcher.index_files()
        for r in searcher.search(os.environ["GOONER_SEARCH_TEST"]):
            print(f"{r.group}\t{r.title}\t{r.kind}")
        return 0
    return SearchApp().run(None)


if __name__ == "__main__":
    raise SystemExit(main())

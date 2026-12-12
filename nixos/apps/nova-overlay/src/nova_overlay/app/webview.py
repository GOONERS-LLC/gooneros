"""Website reader window, the Linux counterpart of the WebView2 host.

Hosts a WebKitGTK view (the same engine class as WebView2's Chromium —
WebKit exposes its DOM through AT-SPI when the accessibility bus is up,
exactly like Chromium's UIA tree on Windows). The page's AT-SPI tree is
captured with the same pipeline as desktop apps.

Everything is optional: when WebKitGTK bindings are unavailable the rest of
the overlay still works, and `web_supported()` reports False.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from gi.repository import GLib

from ..diag import log
from ..model import ReadableDocument
from ..settings import AppSettings

try:  # pragma: no cover - environment dependent
    import gi  # type: ignore

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import WebKit2
except Exception:
    WebKit2 = None  # type: ignore[assignment]


def web_supported() -> bool:
    return WebKit2 is not None


class WebViewWindow:
    """Loads a URL and hands the normalized page document to a callback."""

    def __init__(
        self,
        settings: AppSettings,
        on_document: Callable[[ReadableDocument], None],
        on_status: Callable[[str], None],
    ) -> None:
        self._settings = settings
        self._on_document = on_document
        self._on_status = on_status
        self._current_url = ""

        import gi  # type: ignore

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        self.window = Gtk.Window(title="Nova Overlay — Website")
        self.window.set_default_size(900, 640)
        self.window.set_keep_above(True)
        self.window.set_position(Gtk.WindowPosition.CENTER)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.window.add(vbox)

        bar = Gtk.Box(spacing=6)
        bar.set_margin_start(8)
        bar.set_margin_end(8)
        bar.set_margin_top(8)
        self._url_entry = Gtk.Entry()
        self._url_entry.set_placeholder_text("Enter a URL and press Return")
        self._url_entry.connect("activate", self._navigate_entered)
        self._read_button = Gtk.Button(label="Read as text")
        self._read_button.connect("clicked", lambda _b: self._read_page())
        self._go_button = Gtk.Button(label="Go")
        self._go_button.connect("clicked", lambda _b: self._navigate_entered())
        bar.pack_start(self._url_entry, True, True, 0)
        bar.pack_start(self._go_button, False, False, 0)
        bar.pack_start(self._read_button, False, False, 0)
        vbox.pack_start(bar, False, False, 0)

        if WebKit2 is None:
            message = Gtk.Label(label="WebKitGTK is not installed; desktop app overlay still works.")
            message.set_margin_top(40)
            vbox.pack_start(message, True, True, 0)
            self._webview = None
        else:
            self._webview = WebKit2.WebView.new()
            scroller = Gtk.ScrolledWindow()
            scroller.add(self._webview)
            vbox.pack_start(scroller, True, True, 0)
            self._webview.connect("load-changed", self._on_load_changed)

        self.window.connect("key-press-event", self._on_key_press)

    def _on_key_press(self, _widget, event) -> bool:
        import gi  # type: ignore

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk

        key = Gdk.keyval_name(event.keyval)
        if key == "F5":
            self._read_page()
            return True
        return False

    def _navigate_entered(self, *_args) -> None:
        url = self._url_entry.get_text().strip()
        if not url:
            return
        if "://" not in url:
            url = "https://" + url
        self.navigate(url)

    def navigate(self, url: str) -> None:
        if self._webview is None:
            self._on_status("WebKitGTK is not installed.")
            return
        self._current_url = url
        self._on_status(f"Loading {url}…")
        log(f"web navigate {url}")
        self._webview.load_uri(url)
        self.window.present()

    def _on_load_changed(self, _view, event) -> None:
        if event == WebKit2.LoadEvent.FINISHED:
            self._on_status("Page loaded — extracting readable view…")
            # Let the page finish building its accessibility tree first.
            threading.Timer(1.5, self._read_page).start()

    def _read_page(self) -> None:
        if self._webview is None:
            return
        self._read_page_inner(self._current_url)

    def _read_page_inner(self, url: str) -> None:
        from ..capture import atspi
        from ..normalize import normalize

        try:
            doc = atspi.capture_webview_document(
                own_app_names={"nova-overlay", "nova-overlay.py", "webkitwebprocess", "webkitnetworkprocess"},
                timeout=6.0,
            )
        except Exception as ex:
            log(f"web capture failed: {ex}")
            self._on_status(f"Extraction failed: {ex}")
            return
        if doc is None:
            self._on_status("Extracted no readable text — the page may block automation. Try waiting longer.")
            return
        readable = normalize(doc, title=url, source="Website")
        self._on_document(readable)
        self._on_status(f"Readable view of {url} ready.")

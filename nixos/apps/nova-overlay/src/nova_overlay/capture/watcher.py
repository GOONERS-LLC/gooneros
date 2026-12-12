"""Foreground watcher, ported from AccessOverlay.Core.AppCapture.ForegroundWatcher.

Polls the active X11 window (like SetWinEventHook + debounce) so the overlay
can follow the app the user is actually working in. Runs inside the GTK main
loop via a GLib timeout; changes are coalesced and debounced.
"""

from __future__ import annotations

from typing import Callable, Optional

from ..diag import log

_DEBOUNCE_MS = 350


def _gi():
    import gi  # type: ignore

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gdk

    return GLib, Gdk


class ForegroundWatcher:
    def __init__(self, on_changed: Callable[[object], None], interval_ms: int = _DEBOUNCE_MS) -> None:
        self._on_changed = on_changed
        self._interval_ms = interval_ms
        self._source_id: Optional[int] = None
        self._last_window: Optional[object] = None
        self._last_change = 0.0
        self._pending: Optional[object] = None
        self._timer_active = False

    def start(self) -> None:
        if self._source_id is not None:
            return
        GLib, _Gdk = _gi()
        self._source_id = GLib.timeout_add(self._interval_ms, self._poll)
        log("foreground watcher started")

    def stop(self) -> None:
        if self._source_id is not None:
            GLib, _Gdk = _gi()
            GLib.source_remove(self._source_id)
            self._source_id = None
        self._timer_active = False
        log("foreground watcher stopped")

    def _poll(self) -> bool:
        try:
            _GLib, Gdk = _gi()
            screen = Gdk.Screen.get_default()
            if screen is None:
                return True
            window = screen.get_active_window()
        except Exception:
            return True

        if window is not None and window != self._last_window:
            self._last_window = window
            self._pending = window
            if not self._timer_active:
                self._timer_active = True
                _GLib.timeout_add(_DEBOUNCE_MS, self._flush)
        return True

    def _flush(self) -> bool:
        self._timer_active = False
        if self._pending is not None:
            window = self._pending
            self._pending = None
            log("foreground changed")
            try:
                self._on_changed(window)
            except Exception as ex:
                log(f"foreground handler failed: {ex}")
        return False

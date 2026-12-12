"""Hidden host that keeps the overlay alive and answers external triggers.

Ported from AccessOverlay.App (the hidden WPF host). The overlay watches the
focused application and re-reads it as the user moves between apps and pages
— nobody has to reach for a hotkey, but Ctrl+Alt+A (or the GNOME shortcut)
still toggles it manually. External launchers talk to the running host over
a FIFO in $XDG_RUNTIME_DIR.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import gi  # type: ignore
gi.require_version("Gtk", "3.0")

from gi.repository import GLib, Gtk

from ..capture import atspi
from ..capture import ocr as ocr_capture
from ..capture.watcher import ForegroundWatcher
from ..diag import log
from ..model import ControlBlock, ReadableDocument
from ..normalize import normalize
from ..settings import AppSettings, SettingsStore
from ..speech import SpeechRouter
from .overlay import OverlayWindow

OWN_APP_NAMES = {"nova-overlay", "nova-overlay.py", "nova-overlay-hotkey"}

_GAME_AUTO_READ_MS = 2500


def fifo_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return Path(runtime) / "nova-overlay-fifo"


class OverlayHost:
    def __init__(self) -> None:
        self.settings = AppSettings()
        self.store = SettingsStore()
        self.settings = self.store.load()
        self.speech = SpeechRouter()
        self.speech.refresh_status()
        self._overlay: Optional[OverlayWindow] = None
        self._game_overlay: OverlayWindow | None = None
        self._webview_window = None
        self._watcher: Optional[ForegroundWatcher] = None
        self._last_doc: Optional[ReadableDocument] = None
        self._last_game_doc: ReadableDocument | None = None
        self._last_game_text = ""
        self._capture_in_flight = False
        self._game_in_flight = False
        self._last_auto_capture = 0.0
        self._own_windows: set[int] = set()
        self._game_auto_read_id: int | None = None

        self._hidden = Gtk.Window(type=Gtk.WindowType.POPUP)
        self._hidden.set_default_size(1, 1)
        self._hidden.set_skip_taskbar_hint(True)

        self._icon = Gtk.StatusIcon.new_from_icon_name("nova-overlay")
        self._icon.set_tooltip_text("Nova Overlay")
        self._build_tray_menu()
        self._icon.connect("activate", lambda _i: self.toggle_capture())
        self._icon.connect("popup-menu", self._on_icon_menu)

        if self.settings.auto_follow:
            self._start_watcher()

        self._ensure_fifo()
        threading.Thread(target=self._fifo_listener, daemon=True).start()

    # ── Tray menu ────────────────────────────────────────────────────────

    def _build_tray_menu(self) -> None:
        menu = Gtk.Menu()
        for label, callback in (
            ("Capture focused app", self.toggle_capture),
            ("Read website…", self._ask_website),
            ("Game scan (OCR)", self.game_scan),
            ("Speak test", self._test_speech),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _w, cb=callback: cb())
            menu.append(item)
        self._auto_read_item = Gtk.CheckMenuItem(label="Game auto-read (2.5 s)")
        self._auto_read_item.connect("toggled", self._on_auto_read_toggled)
        menu.append(self._auto_read_item)
        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda _w: self.quit())
        menu.append(quit_item)
        menu.show_all()
        self._tray_menu = menu

    def _on_icon_menu(self, _icon, button: int, activate_time: int) -> None:
        self._tray_menu.popup(None, None, None, None, button, activate_time)

    # ── Foreground watching (auto-follow) ────────────────────────────────

    def _start_watcher(self) -> None:
        if self._watcher is not None:
            return
        self._watcher = ForegroundWatcher(self._on_foreground_changed)
        self._watcher.start()

    def _stop_watcher(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None

    def _on_foreground_changed(self, _window) -> None:
        if time.time() - self._last_auto_capture < 0.9:
            return
        self._last_auto_capture = time.time()
        self.capture_focused(auto=True)

    # ── Capture ──────────────────────────────────────────────────────────

    def capture_focused(self, auto: bool = False) -> bool:
        if self._capture_in_flight:
            return False
        self._capture_in_flight = True
        try:
            raw = atspi.capture_focused_window(own_app_names=OWN_APP_NAMES)
            title = raw.name
            doc = normalize(raw, title=title, source="Foreground app")
            self._last_doc = doc
            self._show_doc(doc, auto=auto)
            self._announce(doc, auto=auto)
            return True
        except Exception as ex:
            log(f"capture failed: {ex}")
            if self._overlay is not None:
                self._overlay._status_label.set_text(f"Capture failed: {ex}")  # noqa: SLF001
            return False
        finally:
            self._capture_in_flight = False

    def _show_doc(self, doc: ReadableDocument, auto: bool) -> None:
        if self._overlay is not None and self._overlay.get_visible():
            self._overlay.update_document(doc)
        elif auto:
            overlay = self._ensure_overlay()
            overlay.update_document(doc)
            overlay.show_overlay_no_activate()
        else:
            overlay = self._ensure_overlay()
            overlay.update_document(doc)
            overlay.show_and_focus_first()

    def _announce(self, doc: ReadableDocument, auto: bool) -> None:
        if not self.settings.speak_on_capture:
            return
        if auto:
            count = sum(1 for b in doc.blocks if isinstance(b, ControlBlock))
            line = (
                "Access overlay is following this window."
                if not doc.title
                else f"Now showing {doc.title}. {count} buttons and links available."
            )
            self.speech.speak(line)
        elif doc.plain_text.strip():
            self.speech.speak(f"{doc.title}. {doc.plain_text}")

    def toggle_capture(self) -> None:
        if self._overlay is not None and self._overlay.get_visible():
            self._overlay.hide()
            log("overlay hidden by hotkey")
            return
        self.capture_focused(auto=False)

    # ── Website mode ─────────────────────────────────────────────────────

    def _ask_website(self) -> None:
        from .webview import WebViewWindow

        self._webview_window = WebViewWindow(
            settings=self.settings,
            on_document=self._on_web_document,
            on_status=self._on_web_status,
        )
        self._webview_window.window.show_all()

    def _on_web_document(self, doc: ReadableDocument) -> None:
        self._last_doc = doc
        overlay = self._ensure_overlay()
        overlay.update_document(doc)
        overlay.show_and_focus_first()
        if self.settings.speak_on_capture and doc.plain_text.strip():
            self.speech.speak(f"{doc.title}. {doc.plain_text}")

    def _on_web_status(self, message: str) -> None:
        log(f"web status: {message}")

    # ── Game OCR mode ────────────────────────────────────────────────────

    def game_scan(self, silent: bool = False) -> None:
        """OCR-scan the focused game into its own overlay window.

        Manual scans show and focus the game window; silent auto-read polls
        only update it and speak the new text when the screen changed
        (mirrors MainWindow.GameScanAsync).
        """
        if self._game_in_flight:
            return
        self._game_in_flight = True
        try:
            proc_name = ocr_capture.active_window_proc_name()
            is_frostbite = ocr_capture.is_frostbite_proc(proc_name)
            doc = ocr_capture.capture_game_window(
                min_confidence=ocr_capture.game_scan_confidence(proc_name)
            )

            block_count = len(doc.blocks)
            engine_tag = " [Frostbite]" if is_frostbite else ""
            log(f"game scan: {block_count} text elements{engine_tag}")

            if block_count == 0:
                if not silent:
                    self.speech.speak(
                        "No text found on screen. Try again when a menu is open."
                    )
                return

            # Diff against the last game scan; only speak new content during auto-poll.
            prev_text = self._last_game_text
            new_text = doc.plain_text
            changed = not prev_text.strip() or prev_text.strip().lower() != new_text.strip().lower()

            self._last_game_doc = doc
            self._last_doc = doc
            self._last_game_text = new_text

            overlay = self._ensure_game_overlay()
            overlay.update_document(doc)
            if not silent:
                overlay.show_and_focus_first()
                self.speech.speak(
                    "Game scan complete. "
                    f"{block_count} menu item{'s' if block_count != 1 else ''} found."
                )
            elif changed and new_text.strip():
                self.speech.speak(new_text)
        except Exception as ex:
            log(f"game scan failed: {ex}")
        finally:
            self._game_in_flight = False

    def toggle_game(self) -> None:
        """Toggles the separate game overlay: hides it when visible, else scans."""
        if self._game_overlay is not None and self._game_overlay.get_visible():
            self._game_overlay.hide()
            log("game overlay hidden by hotkey")
            return
        self.game_scan()

    def _on_auto_read_toggled(self, item: Gtk.CheckMenuItem) -> None:
        self.set_game_auto_read(item.get_active())

    def set_game_auto_read(self, enabled: bool) -> None:
        """Enables/disables 2.5 s auto-read polling of the focused game."""
        if enabled and self._game_auto_read_id is None:
            self._game_auto_read_id = GLib.timeout_add(
                _GAME_AUTO_READ_MS, self._game_auto_read_tick
            )
            log("game auto-read enabled")
        elif not enabled and self._game_auto_read_id is not None:
            GLib.source_remove(self._game_auto_read_id)
            self._game_auto_read_id = None
            log("game auto-read disabled")

    def _game_auto_read_tick(self) -> bool:
        try:
            self.game_scan(silent=True)
        except Exception as ex:
            log(f"game auto-read failed: {ex}")
        return True

    def _game_refresh(self) -> None:
        """Control activated / refresh requested from the game overlay: re-scan silently."""

        def _refresh() -> None:
            time.sleep(0.35)
            self.game_scan(silent=True)

        threading.Thread(target=_refresh, daemon=True).start()

    # ── Overlay window ───────────────────────────────────────────────────

    def _ensure_overlay(self) -> OverlayWindow:
        if self._overlay is None:
            self._overlay = OverlayWindow(self._last_doc or ReadableDocument(), self.speech, self.settings, self.store)
            self._overlay.control_activated = self._on_control_activated
            self._overlay.refresh_requested = self._on_refresh_requested
            self._overlay.connect("destroy", lambda _w: setattr(self, "_overlay", None))
        return self._overlay

    def _ensure_game_overlay(self) -> OverlayWindow:
        if self._game_overlay is None:
            self._game_overlay = OverlayWindow(
                self._last_game_doc or ReadableDocument(),
                self.speech,
                self.settings,
                self.store,
                title="Nova Overlay — Game",
            )
            self._game_overlay.control_activated = self._game_refresh
            self._game_overlay.refresh_requested = self._game_refresh
            self._game_overlay.connect("destroy", lambda _w: setattr(self, "_game_overlay", None))
        return self._game_overlay

    def _on_control_activated(self) -> None:
        log("control activated, refreshing source")

        def _refresh() -> None:
            time.sleep(0.35)
            self.capture_focused(auto=True)

        threading.Thread(target=_refresh, daemon=True).start()

    def _on_refresh_requested(self) -> None:
        log("refresh requested")
        self.capture_focused(auto=True)

    def _test_speech(self) -> None:
        self.speech.speak("Nova overlay connected. This text is being read through the fixed, readable pipeline.")

    # ── FIFO IPC for launcher scripts / GNOME shortcuts ─────────────────

    def _ensure_fifo(self) -> None:
        try:
            path = fifo_path()
            if path.exists():
                path.unlink()
            os.mkfifo(str(path), 0o600)
            log(f"fifo at {path}")
        except Exception as ex:
            log(f"fifo setup failed: {ex}")

    def _fifo_listener(self) -> None:
        path = fifo_path()
        while True:
            try:
                with path.open("r", encoding="utf-8") as fh:
                    command = fh.read().strip()
            except Exception:
                time.sleep(0.5)
                continue
            if command:
                GLib.idle_add(self._dispatch_command, command)

    def _dispatch_command(self, command: str) -> None:
        try:
            log(f"fifo command: {command}")
            if command == "capture":
                self.toggle_capture()
            elif command == "game":
                self.toggle_game()
            elif command == "game-autoread":
                self.set_game_auto_read(not (self._game_auto_read_id is not None))
            elif command == "web":
                self._ask_website()
            elif command.startswith("web "):
                url = command[4:].strip()
                self._ask_website()
                if self._webview_window is not None:
                    self._webview_window.navigate(url)
            elif command == "quit":
                self.quit()
        except Exception as ex:
            log(f"command dispatch failed: {ex}")

    def quit(self) -> None:
        log("quitting")
        self.set_game_auto_read(False)
        try:
            self.store.save(self.settings)
        except Exception:
            pass
        try:
            path = fifo_path()
            if path.exists():
                path.unlink()
        except Exception:
            pass
        Gtk.main_quit()

    def capture_at_startup(self) -> None:
        """Mirrors ShowReaderAtStartup: capture the focused app and show the
        reader without stealing focus. Never fatal — headless sessions simply
        stay quiet."""
        try:
            self.capture_focused(auto=True)
        except Exception as ex:
            log(f"startup capture failed: {ex}")

    # ── Main loop ────────────────────────────────────────────────────────

    def run(self) -> None:
        Gtk.main()

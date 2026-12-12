"""The always-on-top reader window, ported from AccessOverlay.App.Overlay.OverlayWindow.

Shows the normalized, reflowed, genuinely-readable version of whatever the
user is working in. Browse-mode navigation: H jumps between headings,
B/L between buttons, Enter reads/activates the current item, and controls
(buttons, links, check boxes, inputs) can be activated straight from here.
"""

from __future__ import annotations

from typing import Callable, Optional

import gi  # type: ignore
gi.require_version("Gtk", "3.0")

from gi.repository import Gdk, Gtk, Pango

from .. import beeps
from ..capture import atspi
from ..capture import ocr as ocr_capture
from ..diag import log
from ..model import (
    ContentBlock,
    ControlBlock,
    HeadingBlock,
    ListItemBlock,
    OcrElementTarget,
    ParagraphBlock,
    ReadableDocument,
)
from ..settings import AppSettings, SettingsStore
from ..speech import SpeechRouter

THEMES = ("Light", "Dark", "HighContrast")

_THEME_CSS = {
    "Light": """
      window { background-color: #f5f5f5; color: #111111; }
      label { color: #111111; }
      listbox { background-color: #f5f5f5; }
      listbox row { background-color: #f5f5f5; }
      listbox row:selected { background-color: #1a5fb4; }
      listbox row:selected label { color: #ffffff; }
      entry, searchbar entry { background-color: #ffffff; color: #111111; }
    """,
    "Dark": """
      window { background-color: #1e1e1e; color: #e0e0e0; }
      label { color: #e0e0e0; }
      listbox { background-color: #1e1e1e; }
      listbox row { background-color: #1e1e1e; }
      listbox row:selected { background-color: #3584e4; }
      listbox row:selected label { color: #ffffff; }
      entry, searchbar entry { background-color: #2a2a2a; color: #e0e0e0; }
    """,
    "HighContrast": """
      window { background-color: #000000; color: #ffffff; }
      label { color: #ffffff; }
      listbox { background-color: #000000; }
      listbox row { background-color: #000000; }
      listbox row:selected { background-color: #ffff00; }
      listbox row:selected label { color: #000000; }
      entry, searchbar entry { background-color: #000000; color: #ffff00; }
    """,
}


class OverlayWindow(Gtk.Window):
    """The always-on-top reader window, ported from AccessOverlay.App.Overlay.OverlayWindow.

    A second instance is used for game OCR scans, so control/refresh callbacks
    are per-instance (the game overlay re-scans, the reader re-captures).
    """

    def __init__(
        self,
        doc: ReadableDocument,
        speech: SpeechRouter,
        settings: AppSettings,
        store: SettingsStore,
        title: str = "Nova Overlay",
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.control_activated: Callable[[], None] | None = None
        self.refresh_requested: Callable[[], None] | None = None
        self._speech = speech
        self._settings = settings
        self._store = store
        self._doc = doc
        self._theme_index = max(0, THEMES.index(settings.theme) if settings.theme in THEMES else 0)
        self._search_results: list[int] = []
        self._search_result_index = -1

        self.set_title(title)
        self.set_default_size(settings.window_width, settings.window_height)
        self.set_keep_above(True)
        self.set_opacity(settings.opacity)
        self.set_position(Gtk.WindowPosition.MOUSE)
        self._provider = Gtk.CssProvider()
        self._apply_theme(settings.theme)

        self._vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(self._vbox)

        # ── Header: title + status ────────────────────────────────────────
        self._title_label = Gtk.Label(label="Untitled", xalign=0.0)
        self._title_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._title_label.set_margin_top(6)
        self._title_label.set_margin_bottom(2)
        self._title_label.set_margin_start(10)
        self._title_label.set_margin_end(10)
        self._vbox.pack_start(self._title_label, False, False, 0)

        self._status_label = Gtk.Label(label="", xalign=0.0)
        self._status_label.set_margin_start(10)
        self._status_label.set_margin_end(10)
        self._status_label.set_margin_bottom(4)
        self._status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._vbox.pack_start(self._status_label, False, False, 0)

        # ── Search bar ────────────────────────────────────────────────────
        self._search_box = Gtk.Box(spacing=6)
        self._search_box.set_margin_start(10)
        self._search_box.set_margin_end(10)
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Search reader…")
        self._search_entry.connect("search-changed", self._on_search_changed)
        self._search_entry.connect("activate", lambda _w: self._jump_to_search_match(+1))
        self._match_label = Gtk.Label(label="0 matches")
        self._search_box.pack_start(self._search_entry, True, True, 0)
        self._search_box.pack_start(self._match_label, False, False, 0)
        self._search_box.set_no_show_all(True)
        self._search_box.hide()
        self._vbox.pack_start(self._search_box, False, False, 4)

        # ── The readable blocks ───────────────────────────────────────────
        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._listbox.connect("row-activated", self._on_row_activated)
        self._listbox.connect("key-press-event", self._on_key_press)
        self._listbox.set_activate_on_single_click(False)
        self._listbox.set_margin_top(4)
        self._scroller = Gtk.ScrolledWindow()
        self._scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self._scroller.add(self._listbox)
        self._vbox.pack_start(self._scroller, True, True, 0)

        self._update_document(doc)
        self._speech.output_changed.append(self._on_output_changed)
        self._on_output_changed(self._speech.current_output)

    # ── Theme / styling ──────────────────────────────────────────────────

    def _apply_theme(self, name: str) -> None:
        css = _THEME_CSS.get(name, _THEME_CSS["HighContrast"])
        css += f"\nlistbox row label {{ font-size: {self._settings.font_size}pt; }}"
        self._provider.load_from_data(css.encode())
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self._provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _cycle_theme(self) -> None:
        self._theme_index = (self._theme_index + 1) % len(THEMES)
        self._settings.theme = THEMES[self._theme_index]
        self._apply_theme(self._settings.theme)
        self._store.save(self._settings)

    def _change_font_size(self, delta: int) -> None:
        self._settings.font_size = max(12, min(48, self._settings.font_size + delta))
        self._apply_theme(self._settings.theme)
        self._store.save(self._settings)

    # ── Document management ──────────────────────────────────────────────

    def _update_document(self, doc: ReadableDocument) -> None:
        previously_selected = self._selected_text()
        self._doc = doc
        self._title_label.set_text(doc.title or "Untitled")
        while True:
            row = self._listbox.get_row_at_index(0)
            if row is None:
                break
            self._listbox.remove(row)
        for block in doc.blocks:
            self._listbox.add(self._row_for(block))

        # Preserve location by text rather than stale handles.
        restored = -1
        if previously_selected:
            for i, block in enumerate(doc.blocks):
                if block.text == previously_selected:
                    restored = i
                    break
        self._listbox.show_all()
        self._search_entry.set_text("")
        if restored >= 0:
            self._select_index(restored)
        elif doc.blocks:
            self._select_index(0)

    def update_document(self, doc: ReadableDocument) -> None:
        self._update_document(doc)

    def _row_for(self, block: ContentBlock) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label=block.text, xalign=0.0)
        label.set_line_wrap(True)
        label.set_margin_top(3)
        label.set_margin_bottom(3)
        indent = min(block.depth, 6) * 14
        label.set_margin_start(10 + indent)
        label.set_margin_end(10)
        hbox.pack_start(label, True, True, 0)
        if isinstance(block, ControlBlock):
            tag = Gtk.Label(label=f"[{block.role}]")
            tag.set_margin_end(10)
            tag.set_opacity(0.65)
            hbox.pack_start(tag, False, False, 0)
        row.add(hbox)
        row.block = block
        return row

    def _selected_block(self) -> Optional[ContentBlock]:
        row = self._listbox.get_selected_row()
        if row is None:
            return None
        return getattr(row, "block", None)

    def _selected_text(self) -> str:
        block = self._selected_block()
        return block.text if block else ""

    def _select_index(self, index: int) -> None:
        row = self._listbox.get_row_at_index(index)
        if row is None:
            return
        self._listbox.select_row(row)
        self._scroll_row_visible(row)

    def _scroll_row_visible(self, row) -> None:
        try:
            adjustment = self._scroller.get_vadjustment()
            if adjustment is None:
                return
            allocation = row.get_allocation()
            page = adjustment.get_page_size()
            value = adjustment.get_value()
            if allocation.y < value or allocation.y + allocation.height > value + page:
                adjustment.set_value(max(0, allocation.y))
        except Exception:
            pass

    # ── Visibility helpers (mirror ShowOverlayNoActivate / ShowAndFocusFirst) ──

    def show_overlay_no_activate(self) -> None:
        if self.get_visible():
            return
        self.show_all()
        # Do not call present(): the overlay must never steal focus from the page behind it.
        self._listbox.grab_focus()

    def show_and_focus_first(self) -> None:
        self.present()
        self._listbox.grab_focus()
        if self._doc.blocks:
            self._select_index(0)

    # ── Search ───────────────────────────────────────────────────────────

    def _toggle_search(self) -> None:
        if self._search_box.get_visible():
            self._close_search()
        else:
            self._search_box.show()
            self._search_entry.grab_focus()
            self._perform_search(self._search_entry.get_text())

    def _close_search(self) -> None:
        self._search_box.hide()
        self._search_results.clear()
        self._search_result_index = -1
        self._match_label.set_text("0 matches")
        self._listbox.grab_focus()

    def _on_search_changed(self, _entry: Gtk.SearchEntry) -> None:
        self._perform_search(self._search_entry.get_text())

    def _perform_search(self, query: str) -> None:
        self._search_results.clear()
        self._search_result_index = -1
        if not query.strip() or not self._doc.blocks:
            self._match_label.set_text("0 matches")
            return
        for i, block in enumerate(self._doc.blocks):
            if query.lower() in block.text.lower():
                self._search_results.append(i)
        self._match_label.set_text(f"{len(self._search_results)} match" + ("es" if len(self._search_results) != 1 else ""))
        if self._search_results:
            self._search_result_index = 0
            self._jump_to_search_match(0)

    def _jump_to_search_match(self, direction: int) -> None:
        if not self._search_results:
            return
        if direction != 0:
            self._search_result_index = (
                self._search_result_index + direction + len(self._search_results)
            ) % len(self._search_results)
        index = self._search_results[self._search_result_index]
        self._match_label.set_text(f"{self._search_result_index + 1} of {len(self._search_results)} matches")
        self._select_index(index)
        self._speak_selected()

    # ── Keyboard navigation (port of Blocks_PreviewKeyDown) ─────────────

    def _on_key_press(self, _widget, event: Gdk.EventKey) -> bool:
        key = Gdk.keyval_name(event.keyval)
        if key is None:
            return False
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        key_lower = key.lower()

        if ctrl and key_lower == "f":
            self._toggle_search()
            return True
        if key == "F3":
            self._jump_to_search_match(-1 if shift else +1)
            return True
        if ctrl and shift and key in ("Up", "Down"):
            self._speech.rate = self._speech.rate + (1 if key == "Up" else -1)
            self._status_label.set_text(f"Speech rate: {self._speech.rate}")
            return True
        if key == "h":
            self._jump_to_heading(-1 if shift else +1)
            return True
        if key in ("b", "l") and not ctrl:
            self._jump_to_control(-1 if shift else +1)
            return True
        if key == "Return" or key == "KP_Enter":
            if not self._activate_selected():
                self._speak_selected()
            return True
        if key == "F5":
            if self.refresh_requested:
                self.refresh_requested()
            self._status_label.set_text("Refreshing reader…")
            return True
        if key == "e" and not ctrl:
            self._edit_selected()
            return True
        if key == "s":
            self._speak_all()
            return True
        if key == "Escape":
            if self._search_box.get_visible():
                self._close_search()
            else:
                self.hide()
            return True
        if ctrl and key_lower in ("plus", "equal"):
            self._change_font_size(+2)
            return True
        if ctrl and key_lower in ("minus", "underscore"):
            self._change_font_size(-2)
            return True
        if ctrl and key_lower == "c":
            self._copy_all()
            return True
        if key == "t" and not ctrl:
            self._cycle_theme()
            return True
        return False

    def _jump_to_heading(self, direction: int) -> None:
        start = max(0, self._listbox.get_selected_row().get_index() if self._listbox.get_selected_row() else 0)
        count = len(self._doc.blocks)
        for i in range(count):
            idx = (start + direction + i * direction + count) % count
            if idx == start and i > 0:
                break
            if isinstance(self._doc.blocks[idx], HeadingBlock):
                self._select_index(idx)
                self._speak_selected()
                return

    def _jump_to_control(self, direction: int) -> None:
        start = max(0, self._listbox.get_selected_row().get_index() if self._listbox.get_selected_row() else 0)
        count = len(self._doc.blocks)
        for i in range(count):
            idx = (start + direction + i * direction + count) % count
            if idx == start and i > 0:
                break
            if isinstance(self._doc.blocks[idx], ControlBlock):
                self._select_index(idx)
                self._speak_selected()
                return

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        if not self._activate_selected():
            self._speak_selected()

    # ── Actions ──────────────────────────────────────────────────────────

    def _activate_selected(self) -> bool:
        block = self._selected_block()
        if block is None or not block.text.strip():
            return False

        if isinstance(block.runtime_target, OcrElementTarget):
            target = block.runtime_target
            self._status_label.set_text(f"Clicking “{target.text}” in game…")

            def _click() -> None:
                import threading
                import time

                time.sleep(0.2)
                ocr_capture.click_screen(target.screen_x, target.screen_y)
                self._after_activated()

            threading.Thread(target=_click, daemon=True).start()
            return True

        if block.runtime_target is not None:
            if atspi.activate_target(block.runtime_target):
                self._after_activated()
                return True
            if _is_editable(block.runtime_target):
                self._edit_selected()
                return True
            self._status_label.set_text("Could not activate that control.")
            return False
        return False

    def _edit_selected(self) -> None:
        block = self._selected_block()
        if block is None or block.runtime_target is None:
            self._status_label.set_text("Select an editable field first.")
            return
        new_value = _prompt_for_value(self, block.text)
        if new_value is None:
            return
        if atspi.set_editable_text(block.runtime_target, new_value):
            self._after_activated()
        else:
            self._status_label.set_text("The selected item cannot be edited.")

    def _after_activated(self) -> None:
        if self.control_activated:
            self.control_activated()
        self._status_label.set_text("Sent to the page/app…")

    def _copy_all(self) -> None:
        try:
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(self._doc.plain_text, -1)
            self._status_label.set_text("Copied to clipboard.")
        except Exception:
            self._status_label.set_text("Clipboard busy, try again.")

    def _speak_selected(self) -> None:
        block = self._selected_block()
        if block is None or not block.text.strip():
            return

        def _beep() -> None:
            try:
                if isinstance(block, HeadingBlock):
                    beeps.play_heading_beep()
                elif isinstance(block, ControlBlock):
                    beeps.play_button_beep()
                else:
                    beeps.play_field_beep()
            except Exception:
                pass

        import threading

        threading.Thread(target=_beep, daemon=True).start()
        self._speech.speak(block.text)
        self._status_label.set_text(f"Reading via {self._speech.current_output}")

    def _speak_all(self) -> None:
        if not self._doc.plain_text.strip():
            return
        self._speech.speak(self._doc.plain_text)
        self._status_label.set_text(f"Reading via {self._speech.current_output}")

    def _on_output_changed(self, name: str) -> None:
        self._status_label.set_text(f"Reading via {name}")

    def destroy(self) -> None:
        if self._speech.current_output and self._speech.output_changed:
            try:
                self._speech.output_changed.remove(self._on_output_changed)
            except ValueError:
                pass
        super().destroy()


def _is_editable(target) -> bool:
    try:
        target.getEditableText()
        return True
    except Exception:
        return False


def _prompt_for_value(parent: Gtk.Window, label: str) -> str | None:
    """Small prompt dialog; returns the new value, or None when cancelled."""
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.OK_CANCEL,
        text=label,
    )
    entry = Gtk.Entry()
    entry.set_margin_top(8)
    try:
        box = dialog.get_content_area()
        box.pack_start(entry, True, True, 0)
        box.show_all()
        entry.set_activates_default(True)
        result = dialog.run()
        return entry.get_text() if result == Gtk.ResponseType.OK else None
    finally:
        dialog.destroy()

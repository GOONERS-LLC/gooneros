"""Command-line entry point for goon-overlay.

Modes:
  goon-overlay                    start the hidden host (default)
  goon-overlay --startup          same, used by autostart
  goon-overlay --capture          one-shot: capture focused app, print readable doc
  goon-overlay --web <url>        one-shot: load <url> in WebKitGTK, print readable doc
  goon-overlay --game             one-shot: OCR the focused window, print doc
  goon-overlay --speak <text>     speak a line through the speech router
  goon-overlay --self-test        end-to-end sanity checks, exit code tells the story
"""

from __future__ import annotations

import argparse
import sys

from .diag import log


def _print_doc(doc) -> None:
    print(f"TITLE: {doc.title}")
    print(f"SOURCE: {doc.source}")
    for i, block in enumerate(doc.blocks):
        tag = type(block).__name__.replace("Block", "").lower()
        indent = "  " * min(block.depth, 6)
        print(f"[{i}] {tag} {indent}{block.text}")


def _one_shot_capture() -> int:
    from .capture import atspi
    from .normalize import normalize

    if not atspi.wait_for_desktop(timeout=8.0):
        print("ERROR: AT-SPI desktop unavailable")
        return 2
    try:
        raw = atspi.capture_focused_window(
            own_app_names={"goon-overlay", "goon-overlay.py", "goon-overlay-hotkey"}
        )
    except Exception as ex:
        print(f"ERROR: {ex}")
        return 2
    doc = normalize(raw, title=raw.name, source="Foreground app")
    _print_doc(doc)
    if not doc.blocks:
        return 3
    return 0


def _one_shot_web(url: str, press_index: int | None = None) -> int:
    if not url:
        print("ERROR: --web requires a URL")
        return 2
    if "://" not in url:
        url = "file://" + url if url.startswith("/") else "https://" + url
    from .app.webview import web_supported

    if not web_supported():
        print("ERROR: WebKitGTK bindings unavailable")
        return 2

    import gi  # type: ignore

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    from .app.webview import WebViewWindow
    from .settings import AppSettings

    result: dict = {"doc": None, "status": ""}

    def on_document(doc) -> None:
        result["doc"] = doc
        GLib.timeout_add(50, lambda: Gtk.main_quit())

    def on_status(message: str) -> None:
        result["status"] = message

    wv = WebViewWindow(AppSettings(), on_document=on_document, on_status=on_status)
    wv.window.show_all()
    wv.navigate(url)
    GLib.timeout_add_seconds(30, lambda: Gtk.main_quit())
    Gtk.main()

    doc = result["doc"]
    if doc is None:
        print(f"ERROR: no document captured ({result['status'] or 'timeout'})")
        return 3
    _print_doc(doc)
    if press_index is not None:
        return _press_block(doc, press_index)
    return 0 if doc.blocks else 3


def _press_block(doc, index: int) -> int:
    """Automation hook mirroring OverlayWindow.SelectAndActivate: selects a row
    and activates it, exactly like Enter would."""
    if not doc.blocks:
        print("ERROR: --press requires a document with blocks")
        return 3
    if index < 0 or index >= len(doc.blocks):
        print(f"ERROR: --press index {index} out of range (0..{len(doc.blocks) - 1})")
        return 3
    block = doc.blocks[index]
    target = getattr(block, "runtime_target", None)
    if target is None:
        print(f"ERROR: block {index} is not interactive")
        return 3
    from .capture import atspi
    from .capture import ocr as ocr_capture
    from .model import OcrElementTarget

    if isinstance(target, OcrElementTarget):
        ok = ocr_capture.click_screen(target.screen_x, target.screen_y)
    else:
        ok = atspi.activate_target(target)
    print(f"PRESS: block {index} {'activated' if ok else 'failed'}")
    return 0 if ok else 3


def _one_shot_game() -> int:
    from .capture.ocr import capture_game_window

    doc = capture_game_window()
    _print_doc(doc)
    return 0 if doc.blocks else 3


def _speak(text: str) -> int:
    from .speech import SpeechRouter

    router = SpeechRouter()
    router.refresh_status()
    router.speak(text)
    return 0


def _self_test() -> int:
    """Fast environment checks; useful from the VM test harness."""
    from .capture import atspi

    failures = []
    ok = atspi.wait_for_desktop(timeout=8.0)
    print(f"atspi_desktop: {'ok' if ok else 'FAIL'}")
    if not ok:
        failures.append("atspi")
    try:
        import pyatspi  # noqa: F401

        print("pyatspi: ok")
    except ImportError:
        failures.append("pyatspi")
    import shutil

    for tool in ("linda-speak", "spd-say", "espeak-ng"):
        print(f"{tool}: {'ok' if shutil.which(tool) else 'missing'}")
    from .app.webview import web_supported

    print(f"webkit: {'ok' if web_supported() else 'missing'}")
    print(f"tesseract: {'ok' if shutil.which('tesseract') else 'missing'}")
    if failures:
        print("SELF-TEST FAILED:", ",".join(failures))
        return 1
    print("SELF-TEST OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goon-overlay", description="Nova OS accessibility overlay")
    parser.add_argument("--startup", action="store_true", help="start the hidden host (autostart mode)")
    parser.add_argument("--capture", action="store_true", help="one-shot: capture the focused app and print its readable view")
    parser.add_argument("--web", metavar="URL", help="one-shot: load a website and print its readable view")
    parser.add_argument("--press", metavar="INDEX", help="automation: activate block INDEX after --web load")
    parser.add_argument("--game", action="store_true", help="one-shot: OCR the focused window and print the result")
    parser.add_argument("--speak", metavar="TEXT", help="speak a line and exit")
    parser.add_argument("--self-test", action="store_true", help="run environment checks")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.capture:
        return _one_shot_capture()
    if args.web is not None:
        return _one_shot_web(args.web, args.press)
    if args.game:
        return _one_shot_game()
    if args.speak is not None:
        return _speak(args.speak)

    # Default: run the hidden host.
    try:
        import gi  # type: ignore

        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib

        # Wayland app id -> goon-overlay.desktop, so the dock and overview show
        # the overlay's own icon instead of a generic gear.
        GLib.set_prgname("goon-overlay")
        GLib.set_application_name("Nova Overlay")

        from .app.host import OverlayHost

        host = OverlayHost()
        host.speech.speak("Goon overlay is ready. Press Control, Alt, A to read the focused app.")
        log("host started")
        # Mirror App.OnStartup: capture the focused app and show the reader
        # without stealing focus, once the main loop is alive.
        GLib.idle_add(host.capture_at_startup)
        host.run()
        return 0
    except Exception as ex:
        log(f"host failed to start: {ex}")
        print(f"goon-overlay: host failed to start: {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

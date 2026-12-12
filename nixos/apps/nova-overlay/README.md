# Nova Overlay

The Nova OS accessibility overlay — a Linux port of the Windows "Accessable App Website Overlay" project (`AccessOverlay.Core` / `AccessOverlay.App`).

## What it does

Watches the application you're working in, captures its accessibility tree
(AT-SPI on Linux, UIA on Windows), normalizes the broken tree into a
genuinely-readable linear document, and shows it in an always-on-top
browse-mode reader. Every normalized block can be spoken, searched, and —
for buttons, links, check boxes, and edit fields — **activated on the real
app underneath**.

Three capture modes:

| Mode | Trigger | Source |
|------|---------|--------|
| App overlay | `Ctrl+Alt+A` / auto-follow | AT-SPI tree of the focused window |
| Website | menu "Read website…" | WebKitGTK document tree (same AT-SPI pipeline as Chromium's UIA on Windows) |
| Game scan | tray menu "Game scan" | tesseract OCR of the focused window; menu lines become clickable |

## Keyboard (browse mode)

| Key | Action |
|-----|--------|
| `H` / `Shift+H` | next / previous heading |
| `B` or `L` / with `Shift` | next / previous button or link |
| `Enter` | activate the selected control (or speak it) |
| `E` | edit the selected field |
| `F5` | re-capture the source |
| `S` | speak the whole document |
| `Ctrl+F` / `F3` / `Shift+F3` | search / next / previous match |
| `Ctrl+Shift+Up` / `Down` | speech rate |
| `Ctrl+Plus` / `Ctrl+Minus` | font size |
| `T` | cycle theme (Light / Dark / HighContrast) |
| `Ctrl+C` | copy the readable text |
| `Escape` | close search, then hide |

## Architecture

```
src/nova_overlay/
  model.py              RawNode + readable document blocks (UIA-free)
  normalize.py          1:1 port of DocumentNormalizer
  settings.py           JSON settings (~/.config/nova-overlay/settings.json)
  speech.py             SpeechRouter: spd-say, falls back to espeak-ng
  beeps.py              spatial audio cues (pure-stdlib WAV via paplay)
  diag.py               diagnostics log (/run/user/*/nova-overlay.log)
  capture/
    atspi.py            AT-SPI tree capture + activation (UiaCaptureService port)
    ocr.py              tesseract OCR game reader (OcrCaptureService port)
    watcher.py          foreground-window watcher (ForegroundWatcher port)
  app/
    overlay.py          the browse-mode reader window (OverlayWindow port)
    webview.py          WebKitGTK website reader (WebView2 host port)
    host.py             hidden host + FIFO IPC (MainWindow port)
  cli.py                entry points incl. one-shot automation modes
```

The `normalize` unit tests are a direct port of the Windows test suite
(`DocumentNormalizerTests`), so the Linux port provably produces the same
output as the validated Windows version.

## CLI (also used by the VM test harness)

```
nova-overlay                    # start the hidden host
nova-overlay --startup          # same, autostart mode (captures the focused app)
nova-overlay --capture          # one-shot: print normalized view of focused app
nova-overlay --web <url>        # one-shot: print normalized view of a website
nova-overlay --web <url> --press <index>   # automation: activate block <index>
nova-overlay --game             # one-shot: OCR the focused window
nova-overlay --speak <text>     # speak a line
nova-overlay --self-test        # environment checks (exit code)
```

While the host runs, FIFO commands (each on one line, e.g. via
`echo game > "$XDG_RUNTIME_DIR/nova-overlay-fifo"`):

```
capture          toggle the focused-app reader overlay
game             toggle the separate game OCR overlay
game-autoread    toggle 2.5 s game auto-read polling (speaks screen changes)
web [url]        open/refresh the website reader
quit             stop the host
```

## Integration

- Dev tree: this directory; the ISO build copies it to `/opt/nova-overlay`.
- Autostart: `nixos/modules/nova-overlay.nix` (autostart desktop entry).
- Hotkey: `nixos/modules/keybindings.nix` → FIFO in
  `$XDG_RUNTIME_DIR` → GNOME custom shortcut `Ctrl+Alt+A`.
- Dependencies (apt): `python3-gi`, `python3-pyatspi`, `gir1.2-webkit2-4.1`,
  `tesseract-ocr`, `xdotool`, `paplay` (pulseaudio-utils).

## Tests

```
python3 -m pytest tests
```

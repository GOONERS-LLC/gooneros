"""OCR game reader, ported from AccessOverlay.Core.AppCapture.OcrCaptureService.

Captures the active window, runs tesseract over it, and produces a readable
document where menu-like lines become clickable ControlBlocks (clicked by
xdotool at their screen coordinates).
"""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from ..diag import log
from ..model import ControlBlock, OcrElementTarget, ParagraphBlock, ReadableDocument

_MIN_CONFIDENCE = 0.70
_FROSTBITE_CONFIDENCE = 0.55

# Frostbite-engine games (EA/DICE): bf2042, battlefield*, fifa*, nhl*, nba*,
# starwars*, masseffect, dragonage, anthem. They render via DirectX with no
# accessibility tree, so OCR is the only way in and the confidence bar is
# lowered for their sparser, aliased layouts.
_FROSTBITE_EXACT = {"bf2042", "bf1", "bfv", "bfm", "masseffect", "dragonage", "anthem"}
_FROSTBITE_PREFIXES = ("battlefield", "fifa", "nhl", "nba", "starwars")


def is_frostbite_proc(proc_name: str) -> bool:
    """True when the process name belongs to a Frostbite-engine game."""
    name = (proc_name or "").strip().lower()
    if not name:
        return False
    return name in _FROSTBITE_EXACT or name.startswith(_FROSTBITE_PREFIXES)


def game_scan_confidence(proc_name: str) -> float:
    """OCR minimum confidence for the focused process (0.55 Frostbite, else 0.70)."""
    return _FROSTBITE_CONFIDENCE if is_frostbite_proc(proc_name) else _MIN_CONFIDENCE


def active_window_proc_name() -> str:
    """Process name of the focused window via xdotool + /proc; '' when unavailable."""
    if not shutil.which("xdotool"):
        return ""
    try:
        result = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowpid"],
            capture_output=True, text=True, timeout=3.0,
        )
        pid = result.stdout.strip()
        if not pid.isdigit():
            return ""
        return Path("/proc", pid, "comm").read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
        return ""


def _window_title() -> str:
    if shutil.which("xdotool"):
        try:
            title = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowname"],
                capture_output=True, text=True, timeout=3.0,
            ).stdout.strip()
            if title:
                return title
        except Exception:
            pass
    return "Game Menu"


def capture_game_window(min_confidence: float = _MIN_CONFIDENCE, title: Optional[str] = None) -> ReadableDocument:
    title = title or _window_title()
    try:
        png_path = _capture_active_window()
        if png_path is None:
            return _error_doc(title, "No screenshot tool available (maim and xdotool).")
        blocks = _ocr_tsv(png_path, min_confidence, title)
        if not blocks:
            blocks = [ParagraphBlock(text="No game text or menu items detected on screen.", depth=0)]
        return ReadableDocument(title=title, source="Game Reader", blocks=blocks)
    except Exception as ex:
        log(f"OCR capture failed: {ex}")
        return _error_doc(title, f"OCR scan failed: {ex}")


def _error_doc(title: str, message: str) -> ReadableDocument:
    return ReadableDocument(title=title, source="Game Reader Error", blocks=[ParagraphBlock(text=message, depth=0)])


def _capture_active_window() -> Optional[str]:
    """Screenshots the active window to a temp PNG; returns its path."""
    if not (shutil.which("maim") and shutil.which("xdotool")):
        return None
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    try:
        win = subprocess.run(
            ["xdotool", "getactivewindow"], capture_output=True, text=True, timeout=3.0,
        ).stdout.strip()
        if not win:
            return None
        result = subprocess.run(
            ["maim", "-i", win, tmp.name],
            capture_output=True, timeout=10.0,
        )
        if result.returncode != 0:
            return None
        return tmp.name
    except Exception:
        return None


def _ocr_tsv(png_path: str, min_confidence: float, title: str):
    if not shutil.which("tesseract"):
        return None
    log(f"OCR capture started for '{title}' minConfidence={min_confidence}")
    try:
        result = subprocess.run(
            ["tesseract", png_path, "stdout", "--psm", "6", "tsv"],
            capture_output=True, text=True, timeout=30.0,
        )
    except Exception as ex:
        log(f"tesseract failed: {ex}")
        return None

    rows = list(csv.DictReader(io.StringIO(result.stdout), delimiter="\t"))
    lines: dict[tuple, dict] = {}
    for row in rows:
        try:
            conf = float(row.get("conf", "-1"))
            word = (row.get("text") or "").strip()
            if not word:
                continue
            if conf < min_confidence * 100:
                continue
            left, top, width, height = (int(row[k]) for k in ("left", "top", "width", "height"))
        except (ValueError, KeyError):
            continue
        key = (row.get("block_num"), row.get("par_num"), row.get("line_num"))
        entry = lines.setdefault(key, {"words": [], "min_x": None, "min_y": None, "max_x": None, "max_y": None})
        entry["words"].append(word)
        entry["min_x"] = left if entry["min_x"] is None else min(entry["min_x"], left)
        entry["min_y"] = top if entry["min_y"] is None else min(entry["min_y"], top)
        entry["max_x"] = (left + width) if entry["max_x"] is None else max(entry["max_x"], left + width)
        entry["max_y"] = (top + height) if entry["max_y"] is None else max(entry["max_y"], top + height)

    blocks = []
    for entry in lines.values():
        line_text = " ".join(entry["words"]).strip()
        letter_count = sum(1 for c in line_text if c.isalnum())
        if letter_count < 2 or letter_count < len(line_text) / 3:
            log(f"Skipping OCR line: '{line_text}' (letterCount={letter_count})")
            continue
        total_width = (entry["max_x"] - entry["min_x"]) or 0
        total_height = (entry["max_y"] - entry["min_y"]) or 0
        center_x = entry["min_x"] + total_width / 2.0
        center_y = entry["min_y"] + total_height / 2.0
        target = OcrElementTarget(
            screen_x=round(center_x),
            screen_y=round(center_y),
            text=line_text,
            width=total_width,
            height=total_height,
        )
        if _looks_like_game_menu_option(line_text, True):
            blocks.append(ControlBlock(
                text=line_text,
                role="Game Menu Option",
                state="Clickable",
                depth=0,
                runtime_target=target,
            ))
        else:
            blocks.append(ParagraphBlock(text=line_text, depth=0, runtime_target=target))
    return blocks


def _looks_like_game_menu_option(text: str, game_mode: bool) -> bool:
    if len(text) > 45:
        return False
    if text.endswith((".", "?", "!")):
        return False
    words = text.split(" ")
    if len(words) > 6:
        return False
    if any(c.isdigit() for c in text):
        return True
    if text.lower().startswith(("Play ", "Start ", "Continue ", "Resume ", "Exit ", "Back ")):
        return True
    if game_mode:
        if text.upper() == text and any(c.isalpha() for c in text):
            return True
        if len(words) <= 4 and len(text) >= 3:
            return True
    return len(words) <= 4


def click_screen(x: int, y: int) -> bool:
    """Sends a real mouse click to screen coordinates (game OCR activation)."""
    if not shutil.which("xdotool"):
        return False
    try:
        subprocess.run(["xdotool", "mousemove", str(int(x)), str(int(y)), "click", "1"], timeout=3.0)
        return True
    except Exception:
        return False

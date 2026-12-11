"""Diagnostics logging, ported from AccessOverlay.Core.Diagnostics."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path


def log_dir() -> Path:
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return Path(xdg)
    return Path("/tmp")


LOG_PATH: Path = log_dir() / "goon-overlay.log"


def log(message: str) -> None:
    try:
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().strftime('%H:%M:%S.%f')[:-3]} {message}\n")
    except Exception:
        pass

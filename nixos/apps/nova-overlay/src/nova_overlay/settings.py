"""JSON settings, ported from AccessOverlay.Core.Settings."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional


def default_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".config"


@dataclass
class AppSettings:
    font_size: int = 20
    theme: str = "HighContrast"
    opacity: float = 0.92
    auto_follow: bool = False
    speak_on_capture: bool = True
    hotkey: str = "Ctrl+Alt+A"
    window_width: int = 760
    window_height: int = 640


class SettingsStore:
    """JSON settings persisted under ~/.config/nova-overlay/settings.json."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = path or (default_config_dir() / "nova-overlay" / "settings.json")

    def load(self) -> AppSettings:
        try:
            if not self._path.exists():
                return AppSettings()
            with self._path.open("r", encoding="utf-8") as fh:
                raw = json.load(fh)
            known = {f.name for f in fields(AppSettings)}
            return AppSettings(**{k: v for k, v in raw.items() if k in known})
        except Exception:
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(asdict(settings), indent=2), encoding="utf-8"
            )
        except Exception:
            # Settings persistence must never crash the app.
            pass

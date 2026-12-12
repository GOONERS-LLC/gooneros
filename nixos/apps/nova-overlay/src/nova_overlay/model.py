"""Neutral accessibility-tree model, ported from AccessOverlay.Core.Model.

Filled by the AT-SPI capture service, consumed by the normalizer. Kept
AT-SPI-free so the normalizer is unit-testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class RawNode:
    """A lightweight, neutral accessibility-tree node."""

    name: str = ""
    value: str = ""
    help_text: str = ""
    automation_id: str = ""

    # AT-SPI role programmatic name, e.g. "push button", "document frame", "text".
    role: str = ""

    # Localized role name, e.g. "push button", "document frame".
    localized_role: str = ""

    # 1-9 for headings, 0 for not a heading.
    heading_level: int = 0

    is_offscreen: bool = False
    is_enabled: bool = True
    is_keyboard_focusable: bool = False

    # "On" / "Off" / "Indeterminate" for toggles, empty otherwise.
    toggle_state: str = ""

    is_selected: bool = False
    is_read_only: bool = False

    # True when the underlying control contains a protected password value.
    is_password: bool = False

    # Opaque handle to the underlying platform element (e.g. a pyatspi
    # Accessible). Not touched by the normalizer; carried through so controls
    # can be activated later.
    runtime_target: Optional[object] = None

    children: list["RawNode"] = field(default_factory=list)

    @property
    def own_text(self) -> str:
        """Best available readable text for this node itself."""
        return " ".join(
            t.strip() for t in (self.name, self.value, self.help_text) if t and t.strip()
        )


@dataclass
class ReadableDocument:
    """The normalized, genuinely-readable document produced from a raw tree."""

    title: str = ""
    source: str = ""
    blocks: list["ContentBlock"] = field(default_factory=list)

    @property
    def plain_text(self) -> str:
        return "\n".join(b.text for b in self.blocks)

    @property
    def is_empty(self) -> bool:
        return len(self.blocks) == 0


@dataclass
class ContentBlock:
    text: str
    depth: int = 0
    runtime_target: Optional[object] = None

    def __str__(self) -> str:
        return self.text


@dataclass
class HeadingBlock(ContentBlock):
    level: int = 1


@dataclass
class ParagraphBlock(ContentBlock):
    pass


@dataclass
class ListItemBlock(ContentBlock):
    pass


@dataclass
class ControlBlock(ContentBlock):
    role: str = ""
    state: str = ""


@dataclass
class SeparatorBlock(ContentBlock):
    pass


@dataclass
class OcrElementTarget:
    """Screen-coordinate target for OCR game menu items."""

    screen_x: int
    screen_y: int
    text: str
    width: float
    height: float

"""Turns a raw accessibility tree into a linear, semantically-flagged readable document.

Faithful port of AccessOverlay.Core.Normalization.DocumentNormalizer.
Handles the classic ways AT-SPI/UIA trees are broken: duplicated text, empty
wrappers, offscreen junk, unnamed controls, and text splattered across many
tiny nodes.
"""

from __future__ import annotations

from typing import Optional

from .model import (
    ContentBlock,
    ControlBlock,
    HeadingBlock,
    ListItemBlock,
    ParagraphBlock,
    RawNode,
    ReadableDocument,
)

MAX_DEPTH = 6
MAX_CONTROL_VALUE_CHARS = 240
MAX_PARAGRAPH_CHARS = 400

_CONTROL_TYPES = {
    "Button", "SplitButton", "Link", "Edit", "ComboBox", "CheckBox", "RadioButton",
    "Slider", "Spinner", "TabItem", "MenuItem", "TreeItem", "Hyperlink",
    "Calendar", "ProgressBar", "ScrollBar", "Thumb", "DataItem", "Header", "HeaderItem",
    "StatusBar", "ToolTip",
}

_CONTAINER_TYPES = {
    "Group", "Pane", "Window", "Tab", "Custom", "List", "Tree", "Table", "DataGrid",
    "MenuBar", "Menu", "ToolBar", "TitleBar", "Panel", "SplitContainer", "Selection",
}

_ROLE_NAMES = {
    "Button": "button",
    "SplitButton": "split button",
    "Link": "link",
    "Hyperlink": "link",
    "Edit": "edit field",
    "ComboBox": "combo box",
    "CheckBox": "check box",
    "RadioButton": "radio button",
    "Slider": "slider",
    "Spinner": "spin box",
    "TabItem": "tab",
    "MenuItem": "menu item",
    "TreeItem": "tree item",
    "ProgressBar": "progress bar",
    "Calendar": "calendar",
    "StatusBar": "status bar",
    "HeaderItem": "column header",
    "DataItem": "item",
    "ToolTip": "tooltip",
}

_SENTENCE_ENDERS = ".!?:;”\""


def normalize(root: RawNode, title: Optional[str] = None, source: Optional[str] = None) -> ReadableDocument:
    blocks: list[ContentBlock] = []
    _walk(root, parent_text="", depth=0, blocks=blocks)

    title_text = _clean(title)
    if not title_text:
        title_text = _clean(root.name)
    if not title_text:
        title_text = "Untitled"

    return ReadableDocument(
        title=title_text,
        source=_clean(source) or "Unknown source",
        blocks=blocks,
    )


def _walk(node: RawNode, parent_text: str, depth: int, blocks: list[ContentBlock]) -> None:
    if node.is_offscreen:
        return

    text = _clean(node.own_text) or ""

    if node.role == "ListItem":
        item_text = text
        if not item_text:
            for child in node.children:
                candidate = _clean(child.own_text)
                if candidate:
                    item_text = candidate
                    break
        if item_text and not _is_duplicate_of_parent(item_text, parent_text):
            _push(blocks, ListItemBlock(
                text=item_text,
                depth=min(depth, MAX_DEPTH),
                runtime_target=node.runtime_target,
            ))
        return

    if node.role in _CONTROL_TYPES:
        _emit_control(node, text, depth, blocks)
        return

    if 1 <= node.heading_level <= 9:
        if text and not _is_duplicate_of_parent(text, parent_text):
            _push(blocks, HeadingBlock(
                text=text,
                level=node.heading_level,
                depth=min(depth, MAX_DEPTH),
            ))
            parent_text = text
        # fall through: some headings wrap real content below them

    child_depth = depth + 1 if node.role in _CONTAINER_TYPES else depth
    child_depth = min(child_depth, MAX_DEPTH)

    emitted_any = False
    for child in node.children:
        # Suppress the classic "parent and child both announce the same text" duplication.
        if child.own_text and _contains_text(parent_text, child.own_text) and not _is_control(child):
            continue
        before = len(blocks)
        _walk(child, parent_text, child_depth, blocks)
        if len(blocks) > before:
            emitted_any = True

    if not emitted_any and node.role not in _CONTAINER_TYPES and not _is_duplicate_of_parent(text, parent_text):
        _emit_paragraphs(node.own_text, depth, blocks)


def _emit_paragraphs(raw_text: str, depth: int, blocks: list[ContentBlock]) -> None:
    """Emits free text as paragraphs. A line that ends with sentence punctuation
    (or a blank line) starts a new paragraph; hard-wrapped lines are merged back."""
    clamped_depth = min(depth, MAX_DEPTH)
    piece: list[str] = []

    def flush() -> None:
        if piece:
            _emit_paragraph(" ".join(piece), clamped_depth, blocks)
            piece.clear()

    for line in raw_text.split("\n"):
        line = line.rstrip("\r")
        clean = _clean(line)
        if clean is None or clean == "":
            flush()
            continue
        piece.append(clean)
        if _ends_sentence(clean):
            flush()
    flush()


def _ends_sentence(text: str) -> bool:
    return text[-1] in _SENTENCE_ENDERS


def _emit_paragraph(text: str, depth: int, blocks: list[ContentBlock]) -> None:
    if len(text) <= MAX_PARAGRAPH_CHARS:
        _push(blocks, ParagraphBlock(text=text, depth=depth))
        return

    # Oversized single paragraphs (minified pages, log dumps) get split at sentence boundaries.
    piece: list[str] = []
    for sentence in _split_sentences(text):
        if piece and len("".join(piece)) + len(sentence) > MAX_PARAGRAPH_CHARS:
            _push(blocks, ParagraphBlock(text="".join(piece), depth=depth))
            piece.clear()
        piece.append(sentence)
    if piece:
        _push(blocks, ParagraphBlock(text="".join(piece), depth=depth))


def _split_sentences(text: str):
    start = 0
    for i in range(len(text) - 1):
        if text[i] in ".!?" and text[i + 1].isspace():
            yield text[start:i + 1]
            start = i + 1
    if start < len(text):
        yield text[start:]


def _emit_control(node: RawNode, text: str, depth: int, blocks: list[ContentBlock]) -> None:
    name = _clean(node.name) or ""
    if not name:
        name = _clean(node.automation_id) or ""
    if not name:
        name = _clean(node.localized_role) or "unnamed control"

    role = _ROLE_NAMES.get(node.role, _clean(node.localized_role) or node.role)

    value = "" if node.is_password else (_clean(node.value) or "")
    if node.is_password:
        name += " (protected)"
    if value and value != name and value not in name:
        if len(value) > MAX_CONTROL_VALUE_CHARS:
            value = value[:MAX_CONTROL_VALUE_CHARS] + "…"
        name += ": " + value

    state = ""
    if node.role == "CheckBox" or node.toggle_state:
        state = {
            "on": ", checked",
            "off": ", not checked",
            "indeterminate": ", partially checked",
        }.get(node.toggle_state.lower(), "")
    elif node.is_selected:
        state = ", selected"
    elif node.role == "RadioButton":
        state = ", not selected"

    if not node.is_enabled:
        state += ", unavailable"

    line = f"{name} {role}{state}"
    _push(blocks, ControlBlock(
        text=line.strip(),
        role=role,
        state=state.strip(", "),
        depth=min(depth, MAX_DEPTH),
        runtime_target=node.runtime_target,
    ))


def _push(blocks: list[ContentBlock], block: ContentBlock) -> None:
    if not block.text:
        return
    last = blocks[-1] if blocks else None
    if (
        last is not None
        and not isinstance(last, HeadingBlock)
        and not isinstance(block, HeadingBlock)
        and last.text == block.text
    ):
        return
    blocks.append(block)


def _is_control(node: RawNode) -> bool:
    return node.role in _CONTROL_TYPES


def _is_duplicate_of_parent(text: str, parent_text: str) -> bool:
    if not parent_text:
        return False
    if text == parent_text:
        return True
    if len(text) > 3 and text in parent_text:
        return True
    return False


def _contains_text(container: str, candidate: str) -> bool:
    if len(candidate) <= 3:
        return False
    return candidate in container


def _clean(s: Optional[str]) -> Optional[str]:
    if s is None:
        return None
    out: list[str] = []
    space = False
    for c in s:
        if c.isspace():
            space = bool(out)
            continue
        if space:
            out.append(" ")
        out.append(c)
        space = False
    return "".join(out) if out else None

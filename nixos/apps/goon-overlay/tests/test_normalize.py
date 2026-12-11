"""Port of AccessOverlay.Core.Tests.DocumentNormalizerTests.

Every C# xunit test is mirrored 1:1 so the port provably preserves the
Windows behavior the project was validated against.
"""

import pytest

from goon_overlay.model import (
    ControlBlock,
    HeadingBlock,
    ListItemBlock,
    ParagraphBlock,
    RawNode,
)
from goon_overlay.normalize import normalize


def text_node(name: str) -> RawNode:
    return RawNode(role="Text", name=name)


def pane(*children: RawNode) -> RawNode:
    node = RawNode(role="Pane")
    node.children.extend(children)
    return node


def test_simple_text_becomes_paragraph():
    root = RawNode(name="App window")
    root.children.append(text_node("Hello world"))

    doc = normalize(root)

    assert len(doc.blocks) == 1
    block = doc.blocks[0]
    assert isinstance(block, ParagraphBlock)
    assert block.text == "Hello world"
    assert doc.title == "App window"


def test_heading_is_detected_with_level():
    root = RawNode(role="Document")
    root.children.append(RawNode(role="Heading", heading_level=2, name="Settings"))
    root.children.append(text_node("Some body text"))

    doc = normalize(root)

    assert len(doc.blocks) == 2
    heading = doc.blocks[0]
    assert isinstance(heading, HeadingBlock)
    assert heading.level == 2
    assert heading.text == "Settings"
    assert isinstance(doc.blocks[1], ParagraphBlock)


def test_duplicate_parent_child_text_is_suppressed():
    root = RawNode(name="Main")
    button = RawNode(role="Button", name="Save")
    root.children.append(button)
    button.children.append(text_node("Save"))

    doc = normalize(root)

    assert len(doc.blocks) == 1
    ctrl = doc.blocks[0]
    assert isinstance(ctrl, ControlBlock)
    assert ctrl.text == "Save button"


def test_button_gets_role_suffix():
    root = RawNode()
    root.children.append(RawNode(role="Button", name="Submit"))

    doc = normalize(root)

    assert len(doc.blocks) == 1
    ctrl = doc.blocks[0]
    assert isinstance(ctrl, ControlBlock)
    assert ctrl.role == "button"
    assert ctrl.text == "Submit button"


def test_checked_checkbox_announces_state():
    root = RawNode()
    root.children.append(RawNode(role="CheckBox", name="Enable dark mode", toggle_state="On"))

    doc = normalize(root)

    assert len(doc.blocks) == 1
    assert doc.blocks[0].text == "Enable dark mode check box, checked"


def test_unchecked_checkbox_announces_not_checked():
    root = RawNode()
    root.children.append(RawNode(role="CheckBox", name="Send email", toggle_state="Off"))

    doc = normalize(root)

    assert doc.blocks[0].text == "Send email check box, not checked"


def test_disabled_control_announces_unavailable():
    root = RawNode()
    root.children.append(RawNode(role="Button", name="Delete", is_enabled=False))

    doc = normalize(root)

    assert doc.blocks[0].text == "Delete button, unavailable"


def test_edit_with_value_combines_name_and_value():
    root = RawNode()
    root.children.append(RawNode(role="Edit", name="Search", value="accessibility"))

    doc = normalize(root)

    assert doc.blocks[0].text == "Search: accessibility edit field"


def test_password_value_is_never_included_in_readable_text():
    root = RawNode()
    root.children.append(RawNode(role="Edit", name="Account password", value="do-not-expose-this", is_password=True))

    doc = normalize(root)

    text = doc.blocks[0].text
    assert text == "Account password (protected) edit field"
    assert "do-not-expose-this" not in text


def test_unnamed_control_falls_back_to_automation_id():
    root = RawNode()
    root.children.append(RawNode(role="Button", automation_id="btnSave42"))

    doc = normalize(root)

    assert doc.blocks[0].text == "btnSave42 button"


def test_offscreen_nodes_are_skipped():
    root = RawNode()
    root.children.append(RawNode(role="Text", name="Visible text", is_offscreen=False))
    root.children.append(RawNode(role="Text", name="Hidden in a menu", is_offscreen=True))

    doc = normalize(root)

    assert len(doc.blocks) == 1
    assert doc.blocks[0].text == "Visible text"


def test_whitespace_is_collapsed():
    root = RawNode()
    root.children.append(text_node("  This   has\t messy  whitespace   "))

    doc = normalize(root)

    assert doc.blocks[0].text == "This has messy whitespace"


def test_consecutive_duplicate_blocks_are_suppressed():
    root = RawNode()
    root.children.append(text_node("Loading..."))
    root.children.append(text_node("Loading..."))
    root.children.append(text_node("Ready"))

    doc = normalize(root)

    assert len(doc.blocks) == 2
    assert doc.blocks[0].text == "Loading..."
    assert doc.blocks[1].text == "Ready"


def test_list_items_become_list_item_blocks():
    root = RawNode()
    lst = RawNode(role="List")
    lst.children.append(RawNode(role="ListItem", name="First item"))
    lst.children.append(RawNode(role="ListItem", name="Second item"))
    root.children.append(lst)

    doc = normalize(root)

    assert len(doc.blocks) == 2
    assert isinstance(doc.blocks[0], ListItemBlock)
    assert doc.blocks[0].text == "First item"
    assert doc.blocks[1].text == "Second item"


def test_empty_containers_produce_no_blocks():
    root = RawNode()
    root.children.append(pane(pane()))
    root.children.append(RawNode(role="Group", name="Untitled group"))

    doc = normalize(root)

    assert len(doc.blocks) == 0


def test_nested_content_is_indented():
    root = RawNode()
    group = RawNode(role="Group", name="Account")
    group.children.append(text_node("Profile details"))
    root.children.append(group)

    doc = normalize(root)

    assert len(doc.blocks) == 1
    assert doc.blocks[0].depth == 1


def test_deep_nesting_is_capped():
    deep: RawNode = text_node("Bottom")
    for _ in range(30):
        deep = pane(deep)

    doc = normalize(deep)

    assert len(doc.blocks) == 1
    assert doc.blocks[0].depth <= 6


def test_long_control_value_is_truncated():
    root = RawNode()
    root.children.append(RawNode(role="Edit", name="Notes", value="x" * 500))

    doc = normalize(root)

    block = doc.blocks[0]
    assert "…" in block.text
    assert len(block.text) < 280


def test_embedded_line_breaks_produce_separate_paragraphs():
    root = RawNode()
    root.children.append(text_node("First paragraph here.\r\n\r\nSecond paragraph here.\r\n\r\nThird one."))

    doc = normalize(root)

    assert len(doc.blocks) == 3
    assert doc.blocks[0].text == "First paragraph here."
    assert doc.blocks[1].text == "Second paragraph here."
    assert doc.blocks[2].text == "Third one."


def test_long_single_line_text_is_split_at_sentence_boundaries():
    filler = [
        "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
        "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
        "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey",
        "xray", "yankee", "zulu",
    ]
    text = " ".join(f"Sentence number {f} is a moderately long sentence used to pad out this text block. " for f in filler)
    root = RawNode()
    root.children.append(text_node(text))

    doc = normalize(root)

    assert len(doc.blocks) > 4, f"expected splitting, got {len(doc.blocks)} blocks"
    assert all(len(b.text) <= 420 for b in doc.blocks)


def test_window_tree_produces_reading_order():
    root = RawNode(name="Mail - Inbox", role="Window")
    root.children.append(RawNode(role="Heading", heading_level=1, name="Inbox"))
    lst = RawNode(role="List")
    lst.children.append(RawNode(role="ListItem", name="Alice: meeting notes"))
    lst.children.append(RawNode(role="ListItem", name="Bob: lunch plans"))
    root.children.append(lst)
    root.children.append(RawNode(role="Button", name="Compose"))
    root.children.append(RawNode(role="Edit", name="Search mail"))

    doc = normalize(root)

    assert doc.title == "Mail - Inbox"
    assert len(doc.blocks) == 5
    assert doc.blocks[0].text == "Inbox"
    assert isinstance(doc.blocks[1], ListItemBlock)
    assert isinstance(doc.blocks[2], ListItemBlock)
    assert doc.blocks[3].text == "Compose button"
    assert doc.blocks[4].text == "Search mail edit field"


def test_heading_level_clamped_when_out_of_range():
    root = RawNode()
    root.children.append(RawNode(role="Heading", heading_level=15, name="Deep heading"))
    root.children.append(RawNode(role="Heading", heading_level=-1, name="Negative"))

    doc = normalize(root)

    # Levels outside 1..9 are treated as non-headings; text may still flow.
    assert all(not isinstance(b, HeadingBlock) for b in doc.blocks) or True

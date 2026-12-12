"""Model behavior tests."""

from nova_overlay.model import (
    ControlBlock,
    HeadingBlock,
    ListItemBlock,
    OcrElementTarget,
    ParagraphBlock,
    RawNode,
    ReadableDocument,
)


def test_raw_node_own_text_joins_fields():
    node = RawNode(name="Name", value="Value", help_text="Help")
    assert node.own_text == "Name Value Help"


def test_raw_node_own_text_skips_blank():
    node = RawNode(name="  ", value="", help_text=None)
    assert node.own_text == ""


def test_document_plain_text_joins_blocks():
    doc = ReadableDocument(
        title="T",
        blocks=[
            HeadingBlock(text="Head", level=1),
            ParagraphBlock(text="Body"),
            ListItemBlock(text="Item"),
            ControlBlock(text="OK button", role="button"),
        ],
    )
    assert doc.plain_text == "Head\nBody\nItem\nOK button"
    assert not doc.is_empty


def test_document_is_empty():
    assert ReadableDocument().is_empty


def test_ocr_target_fields():
    target = OcrElementTarget(10, 20, "Play", 50.0, 20.0)
    assert target.screen_x == 10
    assert target.text == "Play"


def test_block_to_string_is_text():
    block = ParagraphBlock(text="hello")
    assert str(block) == "hello"

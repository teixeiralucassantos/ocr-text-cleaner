import pytest

from ocr_cleaner import TextBox, detect_table, group_into_paragraphs, reconstruct
from ocr_cleaner.boxes import group_into_lines


def line_boxes(text, top, left=0, *, height=12, char_width=8):
    """One full-width line of text at a given vertical offset."""
    return TextBox(text, left, top, left + len(text) * char_width, top + height)


class TestParagraphs:
    def test_wrapped_lines_merge_into_one_paragraph(self):
        boxes = [
            line_boxes("The quarterly report shows a steady increase in", 0),
            line_boxes("revenue across every region we operate in today", 14),
            line_boxes("and the trend is expected to continue onwards.", 28),
        ]
        paragraphs = group_into_paragraphs(group_into_lines(boxes))
        assert len(paragraphs) == 1
        assert paragraphs[0].text.startswith("The quarterly report")

    def test_large_vertical_gap_starts_a_new_paragraph(self):
        boxes = [
            line_boxes("First paragraph line one of the body text", 0),
            line_boxes("First paragraph line two of the body text", 14),
            line_boxes("Second paragraph begins after a wide gap", 90),
            line_boxes("and continues on the following line here", 104),
        ]
        paragraphs = group_into_paragraphs(group_into_lines(boxes))
        assert len(paragraphs) == 2

    def test_bullet_starts_a_new_paragraph(self):
        boxes = [
            line_boxes("Introduction to the list that follows below", 0),
            line_boxes("- first item in the list", 14),
            line_boxes("- second item in the list", 28),
        ]
        paragraphs = group_into_paragraphs(group_into_lines(boxes))
        assert len(paragraphs) == 3
        assert paragraphs[1].is_list_item

    def test_numbered_item_is_detected_as_a_list(self):
        boxes = [line_boxes("1. first numbered item in the document", 0)]
        paragraphs = group_into_paragraphs(group_into_lines(boxes))
        assert paragraphs[0].is_list_item

    def test_short_sentence_end_breaks_the_paragraph(self):
        # A line that both ends a sentence and stops well short of the margin
        # is a deliberate break, not a wrap.
        boxes = [
            line_boxes("A long line of running text reaching the margin here", 0),
            line_boxes("Short end.", 14),
            line_boxes("A new paragraph starts on the following line now", 28),
        ]
        paragraphs = group_into_paragraphs(group_into_lines(boxes))
        assert len(paragraphs) >= 2

    def test_empty_input(self):
        assert group_into_paragraphs([]) == []

    def test_paragraph_confidence_averages_its_lines(self):
        boxes = [
            TextBox("low", 0, 0, 100, 12, confidence=0.5),
            TextBox("high", 0, 14, 100, 26, confidence=0.9),
        ]
        paragraphs = group_into_paragraphs(group_into_lines(boxes))
        assert 0.5 <= paragraphs[0].confidence <= 0.9


class TestTableDetection:
    def build_table(self):
        rows = [
            ("Item", "Qty", "Price"),
            ("Blue widget", "2", "19.90"),
            ("Red widget", "1", "149.00"),
            ("Green widget", "5", "9.50"),
        ]
        boxes = []
        for index, (a, b, c) in enumerate(rows):
            top = index * 20
            boxes.append(TextBox(a, 0, top, 120, top + 12))
            boxes.append(TextBox(b, 200, top, 240, top + 12))
            boxes.append(TextBox(c, 320, top, 400, top + 12))
        return boxes

    def test_finds_three_columns(self):
        table = detect_table(group_into_lines(self.build_table()))
        assert table is not None
        assert table.column_count == 3

    def test_rows_are_recovered_in_order(self):
        table = detect_table(group_into_lines(self.build_table()))
        assert table.rows[0] == ["Item", "Qty", "Price"]
        assert table.rows[1] == ["Blue widget", "2", "19.90"]

    def test_renders_as_delimited_text(self):
        table = detect_table(group_into_lines(self.build_table()))
        assert "Item | Qty | Price" in table.to_text()

    def test_prose_is_not_mistaken_for_a_table(self):
        boxes = [line_boxes("Just an ordinary sentence of running prose", i * 20)
                 for i in range(4)]
        assert detect_table(group_into_lines(boxes)) is None

    def test_too_few_rows_returns_none(self):
        boxes = [TextBox("a", 0, 0, 50, 12), TextBox("b", 200, 0, 250, 12)]
        assert detect_table(group_into_lines(boxes), min_rows=3) is None

    def test_slightly_misaligned_columns_still_group(self):
        # OCR jitter of a few pixels must not fracture a column.
        boxes = []
        for index in range(4):
            top = index * 20
            boxes.append(TextBox("name", 0 + index, top, 120, top + 12))
            boxes.append(TextBox("value", 200 + index * 2, top, 260, top + 12))
        table = detect_table(group_into_lines(boxes))
        assert table is not None and table.column_count == 2


class TestReconstruct:
    def test_joins_fragments_on_a_line(self):
        boxes = [TextBox("Hello", 0, 0, 50, 10), TextBox("world", 55, 0, 100, 10)]
        assert reconstruct(boxes) == "Hello world"

    def test_separates_paragraphs(self):
        boxes = [
            line_boxes("First block of text that runs to the margin", 0),
            line_boxes("Second block after a clearly wider gap here", 90),
        ]
        assert "\n\n" in reconstruct(boxes)

    def test_two_column_page_is_not_interleaved(self):
        boxes = []
        for index in range(8):
            top = index * 20
            boxes.append(TextBox(f"L{index}", 0, top, 180, top + 12))
            boxes.append(TextBox(f"R{index}", 400, top, 580, top + 12))
        text = reconstruct(boxes, page_width=600)
        assert text.index("L7") < text.index("R0")

    def test_empty_input(self):
        assert reconstruct([]) == ""


def test_each_column_keeps_its_own_paragraph_baseline():
    """A second column must not read as a page of indented one-line blocks."""
    boxes = []
    for index, (left_text, right_text) in enumerate(
        [("Revenue grew in", "Costs fell over"),
         ("the quarter and", "the same period"),
         ("held its margin.", "through savings.")]
    ):
        top = index * 20
        boxes.append(TextBox(left_text, 0, top, 180, top + 12))
        boxes.append(TextBox(right_text, 400, top, 580, top + 12))

    text = reconstruct(boxes, page_width=600)
    assert text.count("\n\n") == 1          # exactly one break: between columns
    assert "Costs fell over the same period through savings." in text

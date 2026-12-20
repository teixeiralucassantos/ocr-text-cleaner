import pytest

from ocr_cleaner.boxes import TextBox, detect_columns, group_into_lines, median, reading_order


def box(text, left, top, right=None, bottom=None, **kwargs):
    return TextBox(
        text,
        left,
        top,
        right if right is not None else left + len(text) * 8,
        bottom if bottom is not None else top + 12,
        **kwargs,
    )


class TestTextBox:
    def test_dimensions(self):
        b = TextBox("x", 10, 20, 50, 40)
        assert b.width == 40 and b.height == 20
        assert b.center_x == 30 and b.center_y == 30

    def test_inverted_box_rejected(self):
        with pytest.raises(ValueError, match="left of"):
            TextBox("x", 50, 0, 10, 10)
        with pytest.raises(ValueError, match="above"):
            TextBox("x", 0, 50, 10, 10)

    def test_confidence_range_enforced(self):
        with pytest.raises(ValueError, match="confidence"):
            TextBox("x", 0, 0, 1, 1, confidence=1.5)

    def test_vertical_overlap_on_same_line(self):
        assert box("a", 0, 0).vertical_overlap(box("b", 100, 1)) > 0.8

    def test_no_overlap_across_lines(self):
        assert box("a", 0, 0).vertical_overlap(box("b", 0, 100)) == 0.0

    def test_horizontal_gap(self):
        assert TextBox("a", 0, 0, 10, 10).horizontal_gap(TextBox("b", 30, 0, 40, 10)) == 20

    def test_overlapping_boxes_report_negative_gap(self):
        assert TextBox("a", 0, 0, 20, 10).horizontal_gap(TextBox("b", 10, 0, 30, 10)) < 0


class TestMedian:
    def test_odd_and_even(self):
        assert median([3, 1, 2]) == 2
        assert median([1, 2, 3, 4]) == 2.5

    def test_empty(self):
        assert median([]) == 0.0

    def test_resists_an_outlier(self):
        # A logo-sized box must not drag the typical height upward.
        assert median([10, 11, 12, 1000]) < 20


class TestGrouping:
    def test_fragments_on_one_line_merge(self):
        lines = group_into_lines([box("Hello", 0, 0), box("world", 50, 1)])
        assert len(lines) == 1
        assert lines[0].text == "Hello world"

    def test_separate_lines_stay_separate(self):
        lines = group_into_lines([box("first", 0, 0), box("second", 0, 40)])
        assert len(lines) == 2

    def test_fragments_sort_left_to_right(self):
        lines = group_into_lines([box("world", 50, 0), box("Hello", 0, 0)])
        assert lines[0].text == "Hello world"

    def test_pages_never_merge(self):
        lines = group_into_lines([box("a", 0, 0, page=1), box("b", 50, 0, page=2)])
        assert len(lines) == 2

    def test_empty_input(self):
        assert group_into_lines([]) == []

    def test_line_confidence_is_the_mean(self):
        lines = group_into_lines([box("a", 0, 0, confidence=0.6), box("b", 50, 0, confidence=1.0)])
        assert lines[0].confidence == pytest.approx(0.8)


class TestColumns:
    def test_single_column_page_is_not_split(self):
        boxes = [box("line of running text here", 0, i * 20) for i in range(8)]
        assert len(detect_columns(boxes)) == 1

    def test_two_column_page_splits(self):
        boxes = []
        for i in range(8):
            boxes.append(box("left text", 0, i * 20, 180, i * 20 + 12))
            boxes.append(box("right text", 400, i * 20, 580, i * 20 + 12))
        assert len(detect_columns(boxes, page_width=600)) == 2

    def test_indentation_alone_does_not_split(self):
        boxes = [box("indented paragraph start", 20 if i == 0 else 0, i * 20) for i in range(8)]
        assert len(detect_columns(boxes)) == 1

    def test_too_few_lines_returns_one_group(self):
        assert len(detect_columns([box("a", 0, 0)])) == 1


class TestReadingOrder:
    def test_columns_are_read_one_after_the_other(self):
        boxes = []
        for i in range(8):
            boxes.append(box(f"L{i}", 0, i * 20, 180, i * 20 + 12))
            boxes.append(box(f"R{i}", 400, i * 20, 580, i * 20 + 12))
        text = [line.text for line in reading_order(boxes, page_width=600)]
        # The whole left column must precede the right one.
        assert text.index("L7") < text.index("R0")

    def test_pages_in_order(self):
        boxes = [box("second page", 0, 0, page=2), box("first page", 0, 0, page=1)]
        assert reading_order(boxes)[0].text == "first page"

    def test_empty_input(self):
        assert reading_order([]) == []

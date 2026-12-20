"""Geometry primitives for OCR output.

OCR engines return text fragments with bounding boxes, not paragraphs. Putting
those fragments back into readable order is a geometry problem, so the geometry
lives here, separate from the text handling.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class TextBox:
    """One recognised fragment and where it sits on the page.

    Coordinates are in pixels with the origin at the top left, matching what
    OCR engines emit. ``confidence`` is the engine's own score, if available.
    """

    text: str
    left: float
    top: float
    right: float
    bottom: float
    confidence: float = 1.0
    page: int = 1

    def __post_init__(self) -> None:
        if self.right < self.left:
            raise ValueError(f"right {self.right} is left of left {self.left}")
        if self.bottom < self.top:
            raise ValueError(f"bottom {self.bottom} is above top {self.top}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence out of range: {self.confidence}")

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2

    def vertical_overlap(self, other: "TextBox") -> float:
        """Shared vertical extent as a fraction of the shorter box's height.

        This, rather than comparing baselines, is what decides whether two
        fragments belong to the same line: it tolerates the few-pixel jitter
        every OCR engine produces.
        """
        overlap = min(self.bottom, other.bottom) - max(self.top, other.top)
        if overlap <= 0:
            return 0.0
        shorter = min(self.height, other.height)
        return overlap / shorter if shorter else 0.0

    def horizontal_gap(self, other: "TextBox") -> float:
        """Horizontal distance between the boxes; negative when they overlap."""
        if self.right <= other.left:
            return other.left - self.right
        if other.right <= self.left:
            return self.left - other.right
        return -min(self.right - other.left, other.right - self.left)


@dataclass
class Line:
    """A sequence of boxes recognised as one visual line."""

    boxes: list[TextBox]

    @property
    def text(self) -> str:
        return " ".join(box.text for box in self.boxes if box.text)

    @property
    def left(self) -> float:
        return min(box.left for box in self.boxes)

    @property
    def right(self) -> float:
        return max(box.right for box in self.boxes)

    @property
    def top(self) -> float:
        return min(box.top for box in self.boxes)

    @property
    def bottom(self) -> float:
        return max(box.bottom for box in self.boxes)

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def confidence(self) -> float:
        """Mean engine confidence across the line's fragments."""
        if not self.boxes:
            return 0.0
        return sum(box.confidence for box in self.boxes) / len(self.boxes)


def group_into_lines(boxes: Sequence[TextBox], *, overlap_threshold: float = 0.5) -> list[Line]:
    """Cluster boxes into lines by vertical overlap, left to right.

    Boxes are swept top to bottom; a box joins the open line when it overlaps
    it vertically by more than ``overlap_threshold``, otherwise a new line opens.
    """
    if not boxes:
        return []

    ordered = sorted(boxes, key=lambda b: (b.page, b.top, b.left))
    lines: list[Line] = []
    current: list[TextBox] = [ordered[0]]

    for box in ordered[1:]:
        reference = current[-1]
        same_page = box.page == reference.page
        if same_page and box.vertical_overlap(reference) >= overlap_threshold:
            current.append(box)
        else:
            lines.append(Line(sorted(current, key=lambda b: b.left)))
            current = [box]

    lines.append(Line(sorted(current, key=lambda b: b.left)))
    return lines


def median(values: Sequence[float]) -> float:
    """Median of ``values``; ``0.0`` for an empty sequence.

    Used instead of the mean throughout because a single oversized box — a
    logo or a misrecognised blob — would drag an average off usefully.
    """
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def detect_columns(items, *, page_width: float | None = None) -> list[list]:
    """Split items into vertical columns, or return one group if single-column.

    Accepts anything exposing ``left``, ``right`` and ``height`` — boxes or
    lines. Boxes are the useful input: once fragments have been merged into
    lines, a line already spans the gutter and no split is detectable.

    Finds the widest vertical gutter that no item crosses. A page is only
    treated as multi-column when that gutter is wide relative to the text, so
    ordinary indentation does not trigger a split.
    """
    lines = list(items)
    if len(lines) < 4:
        return [list(lines)]

    left_edge = min(line.left for line in lines)
    right_edge = max(line.right for line in lines)
    span = (page_width or right_edge) - left_edge
    if span <= 0:
        return [list(lines)]

    # Sample candidate split points and keep those no line straddles.
    samples = 50
    free: list[float] = []
    for i in range(1, samples):
        x = left_edge + span * i / samples
        if all(line.right <= x or line.left >= x for line in lines):
            free.append(x)

    if not free:
        return [list(lines)]

    # Group contiguous free positions into gutters and take the widest.
    gutters: list[list[float]] = [[free[0]]]
    step = span / samples
    for x in free[1:]:
        if x - gutters[-1][-1] <= step * 1.5:
            gutters[-1].append(x)
        else:
            gutters.append([x])

    widest = max(gutters, key=len)
    gutter_width = widest[-1] - widest[0]
    typical_height = median([line.height for line in lines])

    # A real gutter is wider than a couple of characters' worth of space.
    if gutter_width < typical_height * 1.5:
        return [list(lines)]

    split_at = (widest[0] + widest[-1]) / 2
    left_column = [line for line in lines if line.right <= split_at]
    right_column = [line for line in lines if line.left >= split_at]

    if not left_column or not right_column:
        return [list(lines)]
    return [left_column, right_column]


def reading_blocks(
    boxes: Sequence[TextBox], *, page_width: float | None = None
) -> list[list[Line]]:
    """Lines grouped into one block per column per page, in reading order.

    Callers that measure margins or indentation must work block by block: a
    statistic taken across two columns describes neither of them.
    """
    if not boxes:
        return []

    blocks: list[list[Line]] = []
    for page in sorted({box.page for box in boxes}):
        page_boxes = [box for box in boxes if box.page == page]
        # Columns first: grouping into lines would bridge the gutter and make
        # the split undetectable afterwards.
        for column in detect_columns(page_boxes, page_width=page_width):
            lines = group_into_lines(column)
            if lines:
                blocks.append(sorted(lines, key=lambda line: line.top))
    return blocks


def reading_order(boxes: Sequence[TextBox], *, page_width: float | None = None) -> list[Line]:
    """Return lines in the order a human would read them.

    Pages are handled in turn, each split into columns, and each column read
    top to bottom — so a two-column page does not interleave its columns.
    """
    return [line for block in reading_blocks(boxes, page_width=page_width) for line in block]

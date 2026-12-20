"""Paragraph reconstruction and table detection from laid-out lines."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .boxes import Line, TextBox, median, reading_blocks

_SENTENCE_END = re.compile(r"[.!?:;][\"')\]]?$")
_BULLET = re.compile(r"^\s*(?:[-*•·▪o]|\(?[a-z0-9]{1,3}[.)])\s+", re.IGNORECASE)


@dataclass
class Paragraph:
    """A run of lines recognised as one paragraph."""

    lines: list[Line] = field(default_factory=list)
    is_list_item: bool = False

    @property
    def text(self) -> str:
        return " ".join(line.text for line in self.lines).strip()

    @property
    def confidence(self) -> float:
        if not self.lines:
            return 0.0
        return sum(line.confidence for line in self.lines) / len(self.lines)


def group_into_paragraphs(
    lines: Sequence[Line],
    *,
    gap_multiplier: float = 1.6,
    indent_tolerance: float = 2.0,
) -> list[Paragraph]:
    """Merge lines into paragraphs using vertical gaps and indentation.

    A new paragraph starts when the gap to the previous line is unusually
    large, when the line is indented relative to the block, or when the
    previous line ended a sentence well short of the right margin — the signal
    that distinguishes a wrapped line from a deliberate break.
    """
    if not lines:
        return []

    heights = [line.height for line in lines if line.height > 0]
    typical_height = median(heights) or 1.0

    gaps = [
        lines[i + 1].top - lines[i].bottom
        for i in range(len(lines) - 1)
        if lines[i + 1].top >= lines[i].bottom
    ]
    # One or two gaps cannot establish a baseline: the median would be the gap
    # itself, which can never exceed its own multiple. Fall back to line height.
    typical_gap = median([g for g in gaps if g >= 0]) if len(gaps) >= 3 else 0.0

    block_left = median([line.left for line in lines])
    right_margin = max(line.right for line in lines)

    paragraphs: list[Paragraph] = []
    current = Paragraph(lines=[lines[0]], is_list_item=bool(_BULLET.match(lines[0].text)))

    for index in range(1, len(lines)):
        previous, line = lines[index - 1], lines[index]

        gap = line.top - previous.bottom
        large_gap = typical_gap > 0 and gap > typical_gap * gap_multiplier
        if typical_gap <= 0:
            large_gap = gap > typical_height * 0.8

        indented = line.left > block_left + typical_height * indent_tolerance / 2
        starts_list = bool(_BULLET.match(line.text))
        ends_sentence = bool(_SENTENCE_END.search(previous.text.strip()))
        short_line = previous.right < right_margin - typical_height * 2

        if large_gap or indented or starts_list or (ends_sentence and short_line):
            paragraphs.append(current)
            current = Paragraph(lines=[line], is_list_item=starts_list)
        else:
            current.lines.append(line)

    paragraphs.append(current)
    return paragraphs


@dataclass
class TableRegion:
    """Consecutive lines whose fragments align into columns."""

    rows: list[list[str]] = field(default_factory=list)
    column_positions: list[float] = field(default_factory=list)

    @property
    def column_count(self) -> int:
        return len(self.column_positions)

    def to_text(self, *, separator: str = " | ") -> str:
        return "\n".join(separator.join(row) for row in self.rows)


def detect_table(
    lines: Sequence[Line], *, min_rows: int = 2, min_columns: int = 2, tolerance: float = 15.0
) -> TableRegion | None:
    """Recover a table from lines whose fragments share x positions.

    Columns are found by clustering fragment left edges across lines: a real
    column is an x position that most candidate rows have a fragment at.
    """
    candidates = [line for line in lines if len(line.boxes) >= min_columns]
    if len(candidates) < min_rows:
        return None

    positions = sorted(box.left for line in candidates for box in line.boxes)
    if not positions:
        return None

    clusters: list[list[float]] = [[positions[0]]]
    for position in positions[1:]:
        if position - clusters[-1][-1] <= tolerance:
            clusters[-1].append(position)
        else:
            clusters.append([position])

    # Keep clusters present in most rows: that is what makes them columns
    # rather than coincidental alignment.
    required = max(min_rows, int(len(candidates) * 0.6))
    columns = sorted(median(cluster) for cluster in clusters if len(cluster) >= required)

    if len(columns) < min_columns:
        return None

    rows: list[list[str]] = []
    for line in candidates:
        cells = [""] * len(columns)
        for box in line.boxes:
            nearest = min(range(len(columns)), key=lambda i: abs(columns[i] - box.left))
            cells[nearest] = (cells[nearest] + " " + box.text).strip()
        rows.append(cells)

    return TableRegion(rows=rows, column_positions=columns)


def reconstruct(
    boxes: Sequence[TextBox],
    *,
    page_width: float | None = None,
    paragraph_separator: str = "\n\n",
) -> str:
    """Full pipeline: boxes in, readable text out.

    >>> boxes = [TextBox("Hello", 0, 0, 50, 10), TextBox("world", 55, 0, 100, 10)]
    >>> reconstruct(boxes)
    'Hello world'
    """
    paragraphs: list[Paragraph] = []
    # Per block: margin and indentation baselines are only meaningful inside
    # one column.
    for block in reading_blocks(boxes, page_width=page_width):
        paragraphs.extend(group_into_paragraphs(block))
    return paragraph_separator.join(p.text for p in paragraphs if p.text)

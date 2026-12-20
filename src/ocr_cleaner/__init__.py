"""ocr-text-cleaner: turn raw OCR fragments into readable, repaired text.

Reorders bounding boxes into reading order, rebuilds paragraphs and tables from
page geometry, and repairs the text-level damage OCR engines leave behind —
ligatures, hyphenated line breaks, letter/digit confusion, running headers.
"""

from .boxes import (
    Line,
    TextBox,
    detect_columns,
    group_into_lines,
    median,
    reading_blocks,
    reading_order,
)
from .cleanup import (
    clean_text,
    dehyphenate,
    find_repeated_margins,
    fix_spacing,
    is_noise_line,
    normalize_unicode,
    repair_digits,
    repair_letters,
    strip_repeated_margins,
)
from .layout import Paragraph, TableRegion, detect_table, group_into_paragraphs, reconstruct

__version__ = "0.1.0"

__all__ = [
    "Line",
    "Paragraph",
    "TableRegion",
    "TextBox",
    "clean_text",
    "dehyphenate",
    "detect_columns",
    "detect_table",
    "find_repeated_margins",
    "fix_spacing",
    "group_into_lines",
    "group_into_paragraphs",
    "is_noise_line",
    "median",
    "normalize_unicode",
    "reading_blocks",
    "reading_order",
    "reconstruct",
    "repair_digits",
    "repair_letters",
    "strip_repeated_margins",
]

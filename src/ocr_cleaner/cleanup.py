"""Text-level repair of OCR output."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

# Ligatures and typographic substitutes that OCR emits but search engines,
# diffs and downstream parsers do not expect.
_SUBSTITUTIONS = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00ad": "",
    "\u00a0": " ", "\u200b": "", "\ufeff": "",
}

_MULTISPACE = re.compile(r"[ \t]{2,}")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?)\]}])")
_SPACE_AFTER_OPEN = re.compile(r"([(\[{])\s+")
_MISSING_SPACE_AFTER_PUNCT = re.compile(r"([,;:])(?=[A-Za-zÀ-ÿ])")
_BLANK_RUN = re.compile(r"\n{3,}")
_PAGE_MARKER = re.compile(
    r"^\s*(?:page|pagina|página|pág|pg)\.?\s*\d+(?:\s*(?:of|de|/)\s*\d+)?\s*$",
    re.IGNORECASE,
)
_BARE_NUMBER = re.compile(r"^\s*[-–—]*\s*\d{1,4}\s*[-–—]*\s*$")
_RULER = re.compile(r"^[\s\-_=*.·•|~]{3,}$")

# A hyphen at end of line followed by a lowercase continuation is a word split
# by line wrapping. A capitalised continuation is usually a real compound.
_HYPHEN_BREAK = re.compile(r"(\w+)-\s*\n\s*([a-zà-ÿ]\w*)")

# Letter/digit confusions, applied only where the surrounding context says the
# token is numeric, so words are never damaged.
_TO_DIGIT = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5", "B": "8", "Z": "2"})
_TO_LETTER = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B"})
_TO_LETTER_LOWER = str.maketrans({"0": "o", "1": "l", "5": "s", "8": "b"})

_NUMERIC_RUN = re.compile(r"(?<![A-Za-zÀ-ÿ])[0-9OolISBZ]{2,}(?:[.,][0-9OolISBZ]+)*(?![A-Za-zÀ-ÿ])")
_WORDY_RUN = re.compile(r"\b[A-Za-zÀ-ÿ]*[0158][A-Za-zÀ-ÿ]{2,}\b")


def normalize_unicode(text: str) -> str:
    """Expand ligatures, straighten quotes and drop zero-width characters."""
    for source, replacement in _SUBSTITUTIONS.items():
        text = text.replace(source, replacement)
    return unicodedata.normalize("NFKC", text)


def repair_digits(text: str) -> str:
    """Fix letter-for-digit confusion inside runs that are already numeric."""

    def fix(match: re.Match[str]) -> str:
        run = match.group(0)
        if any(character.isdigit() for character in run):
            return run.translate(_TO_DIGIT)
        return run

    return _NUMERIC_RUN.sub(fix, text)


def repair_letters(text: str) -> str:
    """Fix digit-for-letter confusion inside otherwise alphabetic words.

    ``rep0rt`` becomes ``report``; ``A4`` and ``2024`` are left alone because
    they are not alphabetic words with a stray digit inside them.
    """

    def fix(match: re.Match[str]) -> str:
        word = match.group(0)
        letters = [c for c in word if c.isalpha()]
        if len(letters) <= sum(c.isdigit() for c in word):
            return word
        # Match the surrounding case, so "rep0rt" becomes "report" and not
        # "repOrt", while "REP0RT" stays uppercase.
        table = _TO_LETTER if any(c.isupper() for c in letters) else _TO_LETTER_LOWER
        return word.translate(table)

    return _WORDY_RUN.sub(fix, text)


def dehyphenate(text: str) -> str:
    """Rejoin words broken across a line by hyphenation."""
    return _HYPHEN_BREAK.sub(r"\1\2", text)


def fix_spacing(text: str) -> str:
    """Normalise whitespace around punctuation and collapse runs."""
    text = _MULTISPACE.sub(" ", text)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _SPACE_AFTER_OPEN.sub(r"\1", text)
    text = _MISSING_SPACE_AFTER_PUNCT.sub(r"\1 ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _BLANK_RUN.sub("\n\n", text)


def is_noise_line(line: str) -> bool:
    """Whether a line is a page marker, a ruler or a bare folio number."""
    stripped = line.strip()
    if not stripped:
        return False
    return bool(
        _PAGE_MARKER.match(stripped) or _RULER.match(stripped) or _BARE_NUMBER.match(stripped)
    )


def find_repeated_margins(
    pages: Sequence[Sequence[str]], *, scan: int = 3, min_ratio: float = 0.6
) -> set[str]:
    """Lines that recur at the top or bottom of most pages.

    Running headers and footers are identified by repetition across pages
    rather than by position alone, so a first-page title is not mistaken for
    one. Lines are compared with digits masked, so "Page 3" and "Page 7"
    collapse to the same pattern.
    """
    if len(pages) < 2:
        return set()

    counts: Counter[str] = Counter()
    for page in pages:
        margins = list(page[:scan]) + list(page[-scan:])
        for line in {m.strip() for m in margins if m.strip()}:
            counts[re.sub(r"\d+", "#", line)] += 1

    threshold = max(2, int(len(pages) * min_ratio))
    return {pattern for pattern, count in counts.items() if count >= threshold}


def strip_repeated_margins(pages: Sequence[Sequence[str]], **options) -> list[list[str]]:
    """Remove running headers and footers from every page."""
    repeated = find_repeated_margins(pages, **options)
    if not repeated:
        return [list(page) for page in pages]

    cleaned: list[list[str]] = []
    for page in pages:
        cleaned.append(
            [line for line in page if re.sub(r"\d+", "#", line.strip()) not in repeated]
        )
    return cleaned


def clean_text(
    text: str,
    *,
    unicode: bool = True,
    hyphenation: bool = True,
    digits: bool = True,
    letters: bool = False,
    spacing: bool = True,
    drop_noise: bool = True,
) -> str:
    """Run the text-level repairs in the order they depend on each other.

    Dehyphenation must precede whitespace collapsing, because it needs the line
    breaks that collapsing would remove.

    >>> clean_text("The  quarterly  re-\nport shows 1O0 units .")
    'The quarterly report shows 100 units.'
    """
    if not text:
        return ""

    if unicode:
        text = normalize_unicode(text)
    if hyphenation:
        text = dehyphenate(text)
    if digits:
        text = repair_digits(text)
    if letters:
        text = repair_letters(text)
    if drop_noise:
        text = "\n".join(line for line in text.split("\n") if not is_noise_line(line))
    if spacing:
        text = fix_spacing(text)
    return text.strip()

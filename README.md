# ocr-text-cleaner

Turn raw OCR output — text fragments with bounding boxes — back into readable
paragraphs, tables and repaired text.

## Problem

OCR engines return *fragments*, not documents. Each fragment carries a bounding
box and some recognised characters; reading order, paragraphs, columns and
tables are all gone. On top of that the text itself is damaged: ligatures,
words split by hyphenation, `1O0` where `100` was printed, and a running
header repeated on every single page.

Reassembling that is a geometry problem followed by a text problem, and it is
the same work regardless of which engine produced the fragments. This package
is exactly that work, with no dependency on any OCR engine.

## What it does

### Layout reconstruction (geometry)

- **Line grouping** by vertical overlap rather than baseline equality, which
  tolerates the few-pixel jitter every engine produces.
- **Column detection** from the widest vertical gutter no fragment crosses,
  with a width test so ordinary indentation does not trigger a split.
  Crucially this runs *before* lines are formed — once fragments are merged,
  a line already spans the gutter and the split is no longer detectable.
- **Reading order** that finishes one column before starting the next, per
  page, instead of interleaving them.
- **Paragraph reconstruction** from vertical gaps, indentation, bullet markers
  and the "sentence ended well short of the margin" signal that separates a
  wrapped line from a deliberate break. Baselines are computed per column,
  because a statistic taken across two columns describes neither.
- **Table recovery** by clustering fragment x-positions across rows: a real
  column is an x position most candidate rows have a fragment at.

### Text repair

- **Unicode normalisation** — ligatures expanded, curly quotes straightened,
  soft hyphens and zero-width characters removed.
- **Dehyphenation** that rejoins `re-\nport` into `report` but leaves
  `Anglo-\nSaxon` alone, since a capitalised continuation is a real compound.
- **Letter/digit repair in both directions**, each confined to contexts where
  it is safe: `1O0` → `100` only inside already-numeric runs, `rep0rt` →
  `report` only inside otherwise-alphabetic words, and case-aware so `REP0RT`
  stays uppercase. Letter repair is opt-in because it can damage product codes.
- **Running header and footer removal** by repetition across pages with digits
  masked, so `Page 3` and `Page 7` collapse to one pattern — and a first-page
  title is not mistaken for a header.
- **Noise lines** — rulers, page markers, bare folio numbers — dropped.

## Install

```bash
pip install -e ".[dev]"
```

Requires Python 3.10+. No runtime dependencies.

## Usage

Feed it whatever your engine produced:

```python
from ocr_cleaner import TextBox, reconstruct

boxes = [
    TextBox("Revenue grew in", left=0,   top=0,  right=180, bottom=12),
    TextBox("Costs fell over", left=400, top=0,  right=580, bottom=12),
    TextBox("the quarter and", left=0,   top=20, right=180, bottom=32),
    TextBox("the same period", left=400, top=20, right=580, bottom=32),
]

print(reconstruct(boxes, page_width=600))
```

```
Revenue grew in the quarter and

Costs fell over the same period
```

The two columns are read in turn and each becomes one paragraph — not four.

### Recovering a table

```python
from ocr_cleaner import detect_table
from ocr_cleaner.boxes import group_into_lines

table = detect_table(group_into_lines(boxes))
print(table.column_count)        # 3
print(table.to_text())
```

```
Item | Qty | Price
Blue widget | 2 | 19.90
Red widget | 1 | 149.00
```

### Repairing text you already have as a string

```python
from ocr_cleaner import clean_text

clean_text("The  quarterly  re-\nport shows 1O0 units .\nPage 2 of 9\n\n\n\nEnd")
# 'The quarterly report shows 100 units.\n\nEnd'

clean_text("rep0rt")                  # 'rep0rt'  - left alone by default
clean_text("rep0rt", letters=True)    # 'report'
```

### Stripping running headers across a document

```python
from ocr_cleaner import strip_repeated_margins

pages = [
    ["ACME Corporation", "body of page one", "Page 1"],
    ["ACME Corporation", "body of page two", "Page 2"],
]
strip_repeated_margins(pages)
# [['body of page one'], ['body of page two']]
```

### Confidence survives the pipeline

`Line` and `Paragraph` average the engine confidence of their fragments, so a
low-confidence region can be flagged for review rather than trusted silently:

```python
from ocr_cleaner import group_into_paragraphs
from ocr_cleaner.boxes import reading_order

for paragraph in group_into_paragraphs(reading_order(boxes)):
    if paragraph.confidence < 0.8:
        print("needs review:", paragraph.text)
```

## Architecture

| Module       | Responsibility                                                       |
| ------------ | -------------------------------------------------------------------- |
| `boxes.py`   | `TextBox` geometry, line grouping, column detection, reading order.     |
| `layout.py`  | Paragraph reconstruction, table recovery, the `reconstruct` pipeline.   |
| `cleanup.py` | Unicode, dehyphenation, letter/digit repair, header and noise removal.  |

```
src/ocr_cleaner/
    __init__.py   boxes.py   layout.py   cleanup.py
tests/
    test_boxes.py   test_layout.py   test_cleanup.py
```

## Tests

```bash
pytest
```

77 tests, several of which exist because they caught real bugs during
development: column detection running after line grouping (the gutter
disappears), paragraph baselines computed across both columns (every
right-column line reads as indented), the paragraph gap baseline being the
only gap when a block has two lines (it can never exceed its own multiple),
and case-insensitive letter repair turning `rep0rt` into `repOrt`.

## Known limitations

- **No OCR.** Building `TextBox` objects is your job; adapt the output of
  Tesseract, EasyOCR, PaddleOCR or a PDF text layer.
- **Two columns maximum.** The gutter search splits at the single widest
  gutter, so three-column layouts are not separated.
- **Horizontal left-to-right scripts only.** Reading order assumes top-to-bottom,
  left-to-right; vertical or right-to-left text needs different ordering.
- **Tables must be aligned by position.** Ruled tables whose cells are not
  x-aligned, and cells spanning multiple columns, are not recovered.
- **Rotated or skewed pages are not deskewed** — correct the geometry before
  passing boxes in, or line grouping will fracture.
- **Letter/digit repair is heuristic.** It is deliberately conservative, but on
  alphanumeric identifiers you should leave both repairs off.

## License

MIT — see [LICENSE](LICENSE).

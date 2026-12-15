"""Cut a contract into passages, two ways.

A search tool cannot return a whole contract, so each contract is first cut
into smaller pieces ("passages") and the search ranks those. How the cutting
is done changes what can be found, so two ways are compared:

- "fixed": a new passage every so many characters, wherever that lands, even
  in the middle of a word. Neighbouring passages share some text (the overlap)
  so that an answer sitting on a cut is still whole in one of them.
- "sentences": cuts are only allowed at the end of a sentence or a line. Whole
  sentences are packed together until the next one would not fit.

Both take the same size limit, so they can be compared like for like. Every
passage is a pair of character offsets [start, end) into the contract text.
"""

from __future__ import annotations

import re
from itertools import pairwise

Piece = tuple[int, int]

METHODS = ("fixed", "sentences")
SIZES = (250, 500, 1_000)

# Share of each fixed passage that is repeated at the start of the next one.
# One ordinary value, not tuned.
FIXED_OVERLAP = 0.2

# A place where a cut is allowed: after sentence punctuation and the white
# space that follows it, or after a line break.
_UNIT_END = re.compile(r"[.!?;]\s+|\s*\n\s*")


def _trim(text: str, start: int, end: int) -> Piece | None:
    """Drop white space from both ends of a passage; None if nothing is left."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if start < end else None


def _trimmed(text: str, pieces: list[Piece]) -> list[Piece]:
    kept = (_trim(text, start, end) for start, end in pieces)
    return [piece for piece in kept if piece is not None]


def fixed_windows(text: str, size: int, overlap: int) -> list[Piece]:
    """Passages of `size` characters, each starting `size - overlap` after the last."""
    if size <= 0:
        raise ValueError("size must be positive")
    if not 0 <= overlap < size:
        raise ValueError("overlap must be at least 0 and smaller than size")
    pieces: list[Piece] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        pieces.append((start, end))
        if end == len(text):
            break
        start += size - overlap
    return _trimmed(text, pieces)


def sentence_units(text: str) -> list[Piece]:
    """The smallest stretches the "sentences" method will not cut inside."""
    cuts = sorted({0, len(text), *(match.end() for match in _UNIT_END.finditer(text))})
    return [(start, end) for start, end in pairwise(cuts)]


def sentence_packs(text: str, size: int) -> list[Piece]:
    """Whole sentences packed together, each passage at most `size` characters.

    A single sentence longer than `size` cannot be kept whole, so it is cut
    every `size` characters.
    """
    if size <= 0:
        raise ValueError("size must be positive")
    pieces: list[Piece] = []
    open_start: int | None = None
    open_end = 0
    for unit_start, unit_end in sentence_units(text):
        too_long = unit_end - unit_start > size
        if open_start is not None and (too_long or unit_end - open_start > size):
            pieces.append((open_start, open_end))
            open_start = None
        if too_long:
            pieces.extend(
                (start, min(unit_end, start + size))
                for start in range(unit_start, unit_end, size)
            )
            continue
        if open_start is None:
            open_start = unit_start
        open_end = unit_end
    if open_start is not None:
        pieces.append((open_start, open_end))
    return _trimmed(text, pieces)


def cut(text: str, method: str, size: int) -> list[Piece]:
    """Cut one contract with the named method and size limit."""
    if method == "fixed":
        return fixed_windows(text, size, overlap=int(size * FIXED_OVERLAP))
    if method == "sentences":
        return sentence_packs(text, size)
    raise ValueError(f"unknown cutting method: {method!r}")

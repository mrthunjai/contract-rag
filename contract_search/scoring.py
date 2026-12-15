"""Score retrieved text against the passages the lawyers marked.

The match rule, in words (docs/match_rule.md has the reasons):

1. A retriever returns passages in ranked order. Each passage is a stretch of
   one contract file, written as a Span.
2. Walk down the ranking and keep text until `budget` characters are kept.
   Text that is already kept is not counted twice, and the passage that crosses
   the budget is cut to fit. Every method is therefore judged on the same
   amount of text.
3. Recall for a question = marked characters that were kept / marked characters.
4. A question is a hit when at least half its marked characters were kept.

All positions are character offsets, and every range is [start, end).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from contract_search.data import Question, Span

# The character limit on returned text. Chosen on 15 December 2026, before any
# real search method was measured (docs/match_rule.md has the reasons). The
# other two are shown next to it on tuning contracts, to see whether a result
# depends on the limit; they are never the headline.
BUDGET = 2_000
BUDGETS = (1_000, BUDGET, 5_000)

Interval = tuple[int, int]
Kept = dict[str, list[Interval]]


def _merge(intervals: Iterable[Interval]) -> list[Interval]:
    """Sort intervals and join any that touch or overlap."""
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _uncovered(piece: Interval, covered: list[Interval]) -> list[Interval]:
    """The parts of `piece` not already inside `covered` (sorted and merged)."""
    start, end = piece
    parts: list[Interval] = []
    for covered_start, covered_end in covered:
        if covered_end <= start:
            continue
        if covered_start >= end:
            break
        if covered_start > start:
            parts.append((start, covered_start))
        start = max(start, covered_end)
        if start >= end:
            break
    if start < end:
        parts.append((start, end))
    return parts


def _shared(first: list[Interval], second: list[Interval]) -> int:
    """How many characters lie in both lists of intervals."""
    total = 0
    for a_start, a_end in first:
        for b_start, b_end in second:
            total += max(0, min(a_end, b_end) - max(a_start, b_start))
    return total


def keep_within_budget(retrieved: Sequence[Span], budget: int) -> Kept:
    """Apply step 2 of the match rule: the text kept, per contract file."""
    if budget <= 0:
        raise ValueError("budget must be a positive number of characters")
    kept: Kept = {}
    remaining = budget
    for passage in retrieved:
        if remaining == 0:
            break
        if passage.start < 0 or passage.end <= passage.start:
            raise ValueError(f"not a real passage: {passage}")
        in_file = kept.get(passage.file_path, [])
        for start, end in _uncovered((passage.start, passage.end), in_file):
            if remaining == 0:
                break
            end = min(end, start + remaining)
            in_file = _merge([*in_file, (start, end)])
            remaining -= end - start
        kept[passage.file_path] = in_file
    return kept


@dataclass(frozen=True)
class QuestionScore:
    """The result for one question."""

    marked_chars: int
    found_chars: int
    kept_chars: int

    @property
    def recall(self) -> float:
        return self.found_chars / self.marked_chars

    @property
    def hit(self) -> bool:
        # Whole-number comparison, so exactly half always counts as a hit.
        return 2 * self.found_chars >= self.marked_chars


def score_question(
    question: Question, retrieved: Sequence[Span], budget: int
) -> QuestionScore:
    """Score one question's ranked passages at one character budget."""
    kept = keep_within_budget(retrieved, budget)

    marked: Kept = {}
    for span in question.spans:
        marked[span.file_path] = _merge(
            [*marked.get(span.file_path, []), (span.start, span.end)]
        )
    marked_chars = sum(end - start for spans in marked.values() for start, end in spans)
    if marked_chars == 0:
        raise ValueError(f"question has no marked text: {question.query[:80]!r}")

    found_chars = sum(
        _shared(kept.get(file_path, []), spans) for file_path, spans in marked.items()
    )
    kept_chars = sum(end - start for spans in kept.values() for start, end in spans)
    return QuestionScore(marked_chars, found_chars, kept_chars)


@dataclass(frozen=True)
class Summary:
    """The result for a set of questions."""

    questions: int
    recall: float
    hit_rate: float


def summarise(scores: Sequence[QuestionScore]) -> Summary:
    """Average recall and the share of hits, each question counting once."""
    if not scores:
        raise ValueError("no scores to summarise")
    return Summary(
        questions=len(scores),
        recall=sum(score.recall for score in scores) / len(scores),
        hit_rate=sum(score.hit for score in scores) / len(scores),
    )

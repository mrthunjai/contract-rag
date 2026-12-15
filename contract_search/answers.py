"""Grade a model's answer by the contract text it quotes.

The rule, in words (docs/answer_rule.md has the reasons):

1. The model replies with three things: whether the contract has what the
   question asks about (`found`), the exact contract text its answer rests on
   (`quotes`), and a short answer in its own words.
2. Each quote is looked up in the contract. Runs of white space are treated as
   one space; nothing else may differ. A quote shorter than MIN_QUOTE
   characters, or one that is not in the contract, earns nothing and is
   counted as not located.
3. If a quote appears in more than one place, the place sharing the most
   characters with the marked text is used; a tie goes to the earliest.
4. Recall = marked characters inside located quotes / marked characters.
   Precision = the same shared characters / characters in located quotes.
5. For a question that has an answer:
     correct        the model said found, and recall is at least a half
     wrong text     the model said found, and recall is under a half
     wrong refusal  the model said not found
6. For a question whose contract has no such clause:
     correct refusal  the model said not found
     made up          the model said found
7. A reply that cannot be read as the agreed JSON is "unreadable" and counts
   against the model in either case.

This module calls no model. Positions are character offsets into the contract
text as `data.read_contract` returns it, and every range is [start, end).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from contract_search.scoring import Interval, _merge, _shared

# A quote shorter than this could match almost anywhere ("the Agreement").
MIN_QUOTE = 20

CORRECT = "correct"
WRONG_TEXT = "wrong text"
WRONG_REFUSAL = "wrong refusal"
CORRECT_REFUSAL = "correct refusal"
MADE_UP = "made up"
UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Answer:
    """What the model replied, once read."""

    found: bool
    quotes: tuple[str, ...]
    text: str = ""


def parse_answer(raw: str) -> Answer | None:
    """Read the model's reply. None when it is not the agreed JSON.

    The agreed shape is {"found": true or false, "quotes": [text, ...],
    "answer": text}. "answer" may be missing; the other two may not.
    """
    try:
        reply = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(reply, dict):
        return None
    found, quotes, text = reply.get("found"), reply.get("quotes"), reply.get("answer", "")
    if not isinstance(found, bool) or not isinstance(quotes, list):
        return None
    if not all(isinstance(quote, str) for quote in quotes) or not isinstance(text, str):
        return None
    return Answer(found, tuple(quotes), text)


def _squeeze(text: str) -> tuple[str, list[int]]:
    """Text with each run of white space as one space, ends trimmed.

    Also returns, for each character of the result, its position in `text`.
    """
    characters: list[str] = []
    positions: list[int] = []
    gap = False
    for position, character in enumerate(text):
        if character.isspace():
            gap = bool(characters)
            continue
        if gap:
            characters.append(" ")
            positions.append(position - 1)
            gap = False
        characters.append(character)
        positions.append(position)
    return "".join(characters), positions


class ContractText:
    """One contract, prepared so that quotes can be looked up in it."""

    def __init__(self, text: str):
        self._squeezed, self._positions = _squeeze(text)

    def places(self, quote: str) -> list[Interval]:
        """Every place the quote appears, as ranges in the original text.

        Empty when the quote is too short or is not in the contract.
        """
        wanted, _ = _squeeze(quote)
        if len(wanted) < MIN_QUOTE:
            return []
        found: list[Interval] = []
        start = self._squeezed.find(wanted)
        while start != -1:
            end = start + len(wanted)
            found.append((self._positions[start], self._positions[end - 1] + 1))
            start = self._squeezed.find(wanted, start + 1)
        return found


@dataclass(frozen=True)
class AnswerScore:
    """The result for one question."""

    outcome: str
    marked_chars: int
    quoted_chars: int  # characters in located quotes, overlaps counted once
    shared_chars: int  # characters both quoted and marked
    quotes: int
    quotes_located: int

    @property
    def recall(self) -> float | None:
        """None for a question with no marked text."""
        return self.shared_chars / self.marked_chars if self.marked_chars else None

    @property
    def precision(self) -> float | None:
        """None when no quote was located."""
        return self.shared_chars / self.quoted_chars if self.quoted_chars else None

    @property
    def right_place(self) -> bool:
        """The model said found and quoted at least some of the marked text.

        A more lenient reading than `correct`: it asks whether the model pointed
        at the right place, not whether it quoted half of everything marked.
        Every correct answer is also in the right place.
        """
        return self.outcome in (CORRECT, WRONG_TEXT) and self.shared_chars > 0


def grade(
    answer: Answer | None, contract: ContractText, marked: Sequence[Interval]
) -> AnswerScore:
    """Grade one reply. `marked` is empty for a question with no answer."""
    wanted = _merge(marked)
    marked_chars = sum(end - start for start, end in wanted)
    if answer is None:
        return AnswerScore(UNREADABLE, marked_chars, 0, 0, 0, 0)

    located: list[Interval] = []
    for quote in answer.quotes:
        places = contract.places(quote)
        if places:
            # max() keeps the first of equals, so a tie goes to the earliest place.
            located.append(max(places, key=lambda place: _shared([place], wanted)))
    quoted = _merge(located)
    quoted_chars = sum(end - start for start, end in quoted)
    shared_chars = _shared(quoted, wanted)

    if not wanted:
        outcome = MADE_UP if answer.found else CORRECT_REFUSAL
    elif not answer.found:
        outcome = WRONG_REFUSAL
    elif 2 * shared_chars >= marked_chars:
        outcome = CORRECT
    else:
        outcome = WRONG_TEXT
    return AnswerScore(
        outcome, marked_chars, quoted_chars, shared_chars, len(answer.quotes), len(located)
    )


def rate(scores: Sequence[AnswerScore], outcome: str) -> float:
    """The share of these questions that ended in `outcome`."""
    if not scores:
        raise ValueError("no scores to summarise")
    return sum(score.outcome == outcome for score in scores) / len(scores)

"""Turn graded answers into rates with intervals, and apply the size-choice rule.

No model is called here. The rule is in docs/answer_rule.md: choose the
smallest amount of contract text whose correct rate is not below the largest
amount's by more than chance.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from contract_search.answers import CORRECT, MADE_UP, UNREADABLE, WRONG_REFUSAL
from contract_search.intervals import interval

Range = tuple[float, float, float]  # (rate, low end, high end)


@dataclass(frozen=True)
class Graded:
    """One graded answer, reduced to what the table needs."""

    contract: str
    has_answer: bool
    outcome: str
    right_place: bool


@dataclass(frozen=True)
class Rates:
    """The numbers reported for one arm. None where there were no such questions."""

    with_answer: int
    without_answer: int
    correct: Range | None
    right_place: Range | None
    wrong_refusal: Range | None
    made_up: Range | None
    unreadable: int


def _rate(flags: Sequence[bool], contracts: Sequence[str]) -> Range | None:
    return interval([float(flag) for flag in flags], contracts) if flags else None


def rates(graded: Sequence[Graded]) -> Rates:
    """Correct, right-place and wrong-refusal rates over questions with an answer;
    made-up rate over questions without one. Each with a 95% interval."""
    yes = [g for g in graded if g.has_answer]
    no = [g for g in graded if not g.has_answer]
    yes_contracts = [g.contract for g in yes]
    return Rates(
        with_answer=len(yes),
        without_answer=len(no),
        correct=_rate([g.outcome == CORRECT for g in yes], yes_contracts),
        right_place=_rate([g.right_place for g in yes], yes_contracts),
        wrong_refusal=_rate([g.outcome == WRONG_REFUSAL for g in yes], yes_contracts),
        made_up=_rate([g.outcome == MADE_UP for g in no], [g.contract for g in no]),
        unreadable=sum(g.outcome == UNREADABLE for g in graded),
    )


def gap(first: Sequence[Graded], second: Sequence[Graded]) -> dict[str, Range | None]:
    """First arm minus second arm on the same questions, for three of the rates.

    A positive number means the first arm has more of that outcome.
    """
    if [(g.contract, g.has_answer) for g in first] != [(g.contract, g.has_answer) for g in second]:
        raise ValueError("the two arms must cover the same questions in the same order")

    def difference(has_answer: bool, outcome: str) -> Range | None:
        pairs = [
            (float(a.outcome == outcome) - float(b.outcome == outcome), a.contract)
            for a, b in zip(first, second)
            if a.has_answer == has_answer
        ]
        if not pairs:
            return None
        return interval([value for value, _ in pairs], [contract for _, contract in pairs])

    return {
        "correct": difference(True, CORRECT),
        "wrong refusal": difference(True, WRONG_REFUSAL),
        "made up": difference(False, MADE_UP),
    }


def correct_flags(graded: Sequence[Graded]) -> tuple[list[float], list[str]]:
    """1.0 or 0.0 for each question with an answer, and its contract."""
    yes = [g for g in graded if g.has_answer]
    return [float(g.outcome == CORRECT) for g in yes], [g.contract for g in yes]


def differences(
    correct_by_size: Mapping[int, Sequence[float]], contracts: Sequence[str]
) -> dict[int, Range]:
    """Each smaller size's correct rate minus the largest size's, question by question."""
    largest = max(correct_by_size)
    return {
        size: interval(
            [a - b for a, b in zip(correct_by_size[size], correct_by_size[largest], strict=True)],
            contracts,
        )
        for size in sorted(correct_by_size)
        if size != largest
    }


def choose_size(correct_by_size: Mapping[int, Sequence[float]], contracts: Sequence[str]) -> int:
    """The smallest size not below the largest by more than chance.

    "Below by more than chance" means the whole 95% interval of (this size
    minus the largest) lies under zero.
    """
    for size, (_, _, high) in differences(correct_by_size, contracts).items():
        if high >= 0:
            return size
    return max(correct_by_size)

"""The two results tables, worked out again from the saved test results.

    python3 -m contract_search.tables

Both test runs happened once and saved every question's outcome
(results/test_run.json and results/answers_test.json). This reads those
outcomes, works every rate and interval out again, and prints the two tables
the README leads with. It also checks that what it works out is what the run
itself reported, so a table cannot drift from its data.

It calls no model, downloads nothing and needs no packages. It does not run
the search or ask the questions again: both scripts that did refuse a second
test run, because a test set scored twice is no longer a test.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from contract_search.answer_table import Graded, Rates, rates
from contract_search.final_run import difference, summary

SEARCH = Path("results/test_run.json")
ANSWERS = Path("results/answers_test.json")
# Figures are compared after rounding to this many places.
PLACES = 9


def _percent(rate: float, low: float, high: float) -> str:
    return f"{rate:.1%} [{100 * low:.1f}, {100 * high:.1f}]"


def _same(first: float, second: float) -> bool:
    return round(first, PLACES) == round(second, PLACES)


def search_table(saved: dict) -> tuple[list[str], list[str]]:
    """The search table as lines of text, and anything that differs from the saved summary."""
    contracts = saved["per_question"]["contracts"]
    rows = saved["per_question"]["found_and_marked"]
    names = list(saved["methods"])
    differs: list[str] = []
    lines = [
        "| Method | Marked text found | Questions with any of it found |",
        "|---|---|---|",
    ]
    for name in names:
        worked = summary(rows[name], contracts)
        was = saved["methods"][name]
        for key in ("recall", "hit_rate"):
            if not _same(worked[key], was[key]):
                differs.append(f"search, {name}, {key}: {worked[key]} now, {was[key]} saved")
        lines.append(
            f"| {name} | {_percent(worked['recall'], *worked['recall_interval'])} "
            f"| {_percent(worked['hit_rate'], *worked['hit_rate_interval'])} |"
        )
    steps = []
    for earlier, later in zip(names, names[1:]):
        worked = difference(rows[later], rows[earlier], contracts)
        was = saved["differences"][f"{later} minus {earlier}"]
        if not _same(worked["gap"], was["gap"]):
            differs.append(f"search, {later} minus {earlier}: {worked['gap']} now, {was['gap']} saved")
        low, high = worked["interval"]
        verdict = "a real difference" if worked["real"] else "no difference shown"
        steps.append(
            f"- {later} against {earlier}: {100 * worked['gap']:+.1f} points "
            f"[{100 * low:+.1f}, {100 * high:+.1f}], {verdict}."
        )
    return lines + [""] + steps, differs


def _setup(arm: dict) -> str:
    model = {"claude-sonnet-5-5": "Claude Sonnet 5.5", "claude-haiku-5-5": "Claude Haiku 5.5"}[arm["model"]]
    shown = "whole contract" if arm["size"] == "whole" else f"{arm['size']:,} characters of excerpts"
    return f"{model}, {shown}"


def answer_table(saved: dict) -> tuple[list[str], list[str]]:
    """The answer table as lines of text, and anything that differs from the saved summary."""
    differs: list[str] = []
    lines = [
        "| Model and what it is shown | Correct | Wrong refusal | Made up | Cost per question, each sent on its own |",
        "|---|---|---|---|---|",
    ]
    for arm in saved["arms"]:
        worked: Rates = rates(
            [
                Graded(q["contract"], q["has_answer"], q["outcome"], q["right_place"])
                for q in arm["questions"]
            ]
        )
        for key in ("correct", "wrong_refusal", "made_up"):
            if not _same(getattr(worked, key)[0], arm["rates"][key][0]):
                differs.append(f"answers, {arm['arm']}, {key}: differs from the saved figure")
        # The price of each question sent on its own, with nothing reused.
        each = arm["cost_with_no_cache"] / len(arm["questions"])
        lines.append(
            f"| {_setup(arm)} | {_percent(*worked.correct)} | {_percent(*worked.wrong_refusal)} "
            f"| {_percent(*worked.made_up)} | ${each:.4f} |"
        )
    return lines, differs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--search", type=Path, default=SEARCH)
    parser.add_argument("--answers", type=Path, default=ANSWERS)
    args = parser.parse_args()

    with open(args.search, encoding="utf-8") as handle:
        search = json.load(handle)
    with open(args.answers, encoding="utf-8") as handle:
        answers = json.load(handle)
    first, differs_first = search_table(search)
    second, differs_second = answer_table(answers)
    yes = sum(q["has_answer"] for q in answers["arms"][0]["questions"])
    no = len(answers["arms"][0]["questions"]) - yes

    print(
        f"Table 1. Search: {search['questions']:,} questions about {search['contracts']} test "
        f"contracts, searching all {search['contracts_searched']} contracts, "
        f"{search['budget']:,} characters returned."
    )
    print()
    print("\n".join(first))
    print()
    print(
        f"Table 2. Answers: the same {len(answers['contracts'])} test contracts, {yes:,} questions "
        f"with an answer and {no:,} whose contract has no such clause."
    )
    print()
    print("\n".join(second))
    print()
    print("Ranges in square brackets are 95% intervals, from redrawing whole contracts.")
    differs = differs_first + differs_second
    if differs:
        print()
        print("NOT the figures the runs reported:")
        for line in differs:
            print("  " + line)
        raise SystemExit(1)
    print("Every figure matches what the two runs reported.")


if __name__ == "__main__":
    main()

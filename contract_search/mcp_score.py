"""Stage 5: apply the success rule to recorded runs of the tasks.

    .venv/bin/python -m contract_search.mcp_score results/mcp_own.json results/mcp_claude_code.json

docs/mcp_tasks.md states the rule. In short, a run of a task succeeds when

1. every call the task requires happened, in the order listed (other calls may
   come before, between and after),
2. each of those calls passes its checks (right contract, right place, right
   quote, right found flag),
3. no tool the task forbids was called, and
4. the assistant finished within MAX_TURNS model turns.

This file asks no model anything. It reads what a run recorded: for each call,
the tool's name, the inputs the assistant gave, and what the tool returned.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from contract_search.mcp_tasks import TASKS

MAX_TURNS = 8

# The range check: the stretch must cover at least this share of the expected
# one, and be at most this many times as long.
COVER = 0.5
LONGEST = 3

GROUPS = ("search", "read", "cite", "tracked change", "no tool")


@dataclass(frozen=True)
class Call:
    """One tool call as a run recorded it."""

    tool: str
    input: dict
    result: dict | None  # what the tool returned as data; None after an error
    error: bool


@dataclass(frozen=True)
class Verdict:
    success: bool
    reason: str  # empty on success


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def _stretch(call: Call) -> tuple[int, int] | None:
    """The stretch of contract a call was about, as the server used it."""
    source = call.result if call.result and "start" in call.result else call.input
    start, end = source.get("start"), source.get("end")
    if isinstance(start, int) and isinstance(end, int) and end > start:
        return start, end
    return None


def failed_check(expected: dict, call: Call) -> str | None:
    """Why this call does not meet one required call; None when it does."""
    if call.tool != expected["tool"]:
        return f"is {call.tool}"
    if call.error or call.result is None:
        return "returned an error"
    # Search is the one tool that picks the contract, so its result is checked.
    used = call.result if call.tool == "search_contracts" else call.input
    if used.get("contract") != expected["contract"]:
        return f"wrong contract: {used.get('contract')!r}"
    if "quote" in expected and _squeeze(str(call.input.get("quote", ""))) != _squeeze(expected["quote"]):
        return "the quote is not the one given"
    if "found" in expected and call.result.get("found") is not expected["found"]:
        return f"found is {call.result.get('found')}"
    if "range" in expected:
        want_start, want_end = expected["range"]
        stretch = _stretch(call)
        if stretch is None:
            return "no place given"
        start, end = stretch
        shared = max(0, min(end, want_end) - max(start, want_start))
        if shared < COVER * (want_end - want_start):
            return f"{start} to {end} covers under half of {want_start} to {want_end}"
        if end - start > LONGEST * (want_end - want_start):
            return f"{start} to {end} is more than {LONGEST} times the expected length"
    return None


def judge(task: dict, calls: Sequence[Call], turns: int, finished: bool) -> Verdict:
    """The success rule for one run of one task."""
    for call in calls:
        if call.tool in task["forbidden"]:
            return Verdict(False, f"called {call.tool}, which this task forbids")
    position = 0
    for number, expected in enumerate(task["required"], start=1):
        last_reason = "never called"
        while position < len(calls):
            reason = failed_check(expected, calls[position])
            position += 1
            if reason is None:
                break
            if calls[position - 1].tool == expected["tool"]:
                last_reason = reason
        else:
            return Verdict(False, f"required call {number} ({expected['tool']}): {last_reason}")
    if not finished or turns > MAX_TURNS:
        return Verdict(False, f"did not finish within {MAX_TURNS} turns")
    return Verdict(True, "")


def clause_in_excerpts(task: dict, calls: Sequence[Call]) -> bool | None:
    """Beside the result, not part of it: did a search return the clause a later step needs?

    Only for tasks whose required calls are a search and then a call with a
    place. None for other tasks, and when no search reached the right contract.
    """
    required = task["required"]
    if len(required) != 2 or required[0]["tool"] != "search_contracts" or "range" not in required[1]:
        return None
    want_start, want_end = required[1]["range"]
    searched = False
    for call in calls:
        if failed_check(required[0], call) is None:
            searched = True
            shared = sum(
                max(0, min(excerpt["end"], want_end) - max(excerpt["start"], want_start))
                for excerpt in call.result.get("excerpts", [])
            )
            if shared >= COVER * (want_end - want_start):
                return True
    return False if searched else None


def read_run(path: Path) -> dict:
    """One saved run file: {"client": ..., "model": ..., "runs": [{"task": id, ...}]}."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def calls_of(run: dict) -> list[Call]:
    return [
        Call(call["tool"], call.get("input") or {}, call.get("result"), bool(call.get("error")))
        for call in run["calls"]
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("results", type=Path, nargs="+", help="one saved run file per client")
    args = parser.parse_args()

    with open(TASKS, encoding="utf-8") as handle:
        tasks = {task["id"]: task for task in json.load(handle)["tasks"]}

    for path in args.results:
        saved = read_run(path)
        passed, asked, held = Counter(), Counter(), Counter()
        failures: list[str] = []
        for run in saved["runs"]:
            task = tasks[run["task"]]
            calls = calls_of(run)
            verdict = judge(task, calls, run["turns"], run["finished"])
            asked[task["group"]] += 1
            passed[task["group"]] += verdict.success
            if not verdict.success:
                made = ", ".join(call.tool for call in calls) or "no calls"
                failures.append(f"  task {task['id']} ({task['group']}): {verdict.reason} [{made}]")
            in_excerpts = clause_in_excerpts(task, calls)
            if in_excerpts is not None:
                held["asked"] += 1
                held["held"] += in_excerpts
        print(f"{saved['client']} | {saved['model']} | {path}")
        for group in GROUPS:
            if asked[group]:
                print(f"  {group:<16}{passed[group]:>3} of {asked[group]}")
        print(f"  {'all':<16}{sum(passed.values()):>3} of {sum(asked.values())}")
        if held["asked"]:
            print(
                f"  Beside the result: in {held['held']} of {held['asked']} two-step tasks a "
                "search returned at least half of the clause the next step needed."
            )
        if failures:
            print("  Failed:")
            print("\n".join(failures))
        print()


if __name__ == "__main__":
    main()

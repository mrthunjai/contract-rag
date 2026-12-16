"""Stage 5: check the task list against the data, and print it as a table.

    python3 -m contract_search.mcp_tasks

tasks/mcp_tasks.json holds the tasks an assistant is given and, for each, the
tool calls expected. This script checks that every expectation is true of the
data (the contract exists and is a tuning contract, every range lies inside
it, every quote is or is not in it as the task says) and prints the table
shown in docs/mcp_tasks.md. It asks no model anything.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from contract_search.answers import ContractText
from contract_search.data import read_contract
from contract_search.split import load_test_contracts

TOOLS = ("search_contracts", "read_section", "get_citation", "clause_as_tracked_change")
TASKS = Path("tasks/mcp_tasks.json")


def problems(tasks: list[dict], texts: dict[str, str], test_contracts: set[str]) -> list[str]:
    """Everything in the task list that the data contradicts; empty when all is well."""
    found: list[str] = []
    if [task["id"] for task in tasks] != list(range(1, len(tasks) + 1)):
        found.append("task ids must run 1, 2, 3, ... with none missing")
    for task in tasks:
        where = f"task {task['id']}"
        for tool in task["forbidden"]:
            if tool not in TOOLS:
                found.append(f"{where}: unknown forbidden tool {tool!r}")
        for call in task["required"]:
            if call["tool"] not in TOOLS:
                found.append(f"{where}: unknown tool {call['tool']!r}")
            if call["tool"] in task["forbidden"]:
                found.append(f"{where}: {call['tool']} is both required and forbidden")
            contract = call["contract"]
            if contract in test_contracts:
                found.append(f"{where}: {contract} is a test contract")
            if contract not in texts:
                found.append(f"{where}: no such contract {contract!r}")
                continue
            text = texts[contract]
            if "range" in call:
                start, end = call["range"]
                if not 0 <= start < end <= len(text):
                    found.append(f"{where}: range {start} to {end} is outside the contract")
            if "quote" in call:
                places = ContractText(text).places(call["quote"])
                if bool(places) != call["found"]:
                    found.append(f"{where}: quote found is {bool(places)}, task says {call['found']}")
                if places and "range" in call and list(places[0]) != call["range"]:
                    found.append(f"{where}: quote is at {places[0]}, task says {call['range']}")
    return found


def expected(task: dict) -> str:
    """The expected calls of one task, in words."""
    if not task["required"]:
        return "no tool"
    parts = []
    for call in task["required"]:
        text = call["tool"]
        if "range" in call:
            text += f" at {call['range'][0]:,} to {call['range'][1]:,}"
        if "found" in call:
            text += " (found)" if call["found"] else " (not found)"
        parts.append(text)
    return ", then ".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    with open(TASKS, encoding="utf-8") as handle:
        tasks = json.load(handle)["tasks"]
    names = {call["contract"] for task in tasks for call in task["required"]}
    texts = {}
    for name in sorted(names):
        try:
            texts[name] = read_contract(args.data / "corpus", name)
        except FileNotFoundError:
            pass
    wrong = problems(tasks, texts, load_test_contracts())
    print("| # | Group | What the assistant is asked | Expected calls |")
    print("|---|---|---|---|")
    for task in tasks:
        prompt = task["prompt"].replace("|", "\\|")
        print(f"| {task['id']} | {task['group']} | {prompt} | {expected(task)} |")
    print()
    print(f"{len(tasks)} tasks, {len(names)} contracts, {len(wrong)} problems.")
    for line in wrong:
        print("  " + line)
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

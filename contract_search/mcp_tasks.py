"""Stage 5: check the task list against the data, and print it as a table.

    python3 -m contract_search.mcp_tasks

tasks/mcp_tasks.json holds the tasks an assistant is given and, for each, the
tool calls expected. This script checks that every expectation is true of the
data (the contract exists and is a tuning contract, every range lies inside
it, every quote is or is not in it as the task says) and prints the table
shown in docs/mcp_tasks.md. It asks no model anything.

It also checks that a request naming a contract in words can only mean one
contract. The collection holds some agreements more than once (an unsigned
form and the signed agreement, or the same agreement filed by both parties).
A request for "the content license agreement between X and Y" fits both, and
whichever the search returns, the assistant has done nothing wrong. Added on
17 December 2026, after two tasks failed for exactly this reason.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from contract_search.answers import ContractText
from contract_search.data import load_questions, read_contract
from contract_search.keyword import words
from contract_search.split import contracts_in, load_test_contracts

TOOLS = ("search_contracts", "read_section", "get_citation", "clause_as_tracked_change")
TASKS = Path("tasks/mcp_tasks.json")

# Two contracts count as copies of one agreement when more than this share of
# one's runs of RUN words in a row is also in the other. Measured on the 462
# contracts: every pair above three quarters is the same agreement between the
# same parties; pairs around a half are different parties on a shared template.
RUN = 8
COPY = 0.75


def runs(text: str) -> set[int]:
    """Every run of RUN words in a row in the text, as numbers that stand for them."""
    found = words(text)
    return {hash(tuple(found[n : n + RUN])) for n in range(len(found) - RUN + 1)}


def copies(contract: str, texts: dict[str, str]) -> list[str]:
    """The other contracts in `texts` that are copies of this one's agreement."""
    mine = runs(texts[contract])
    found = []
    for other, text in texts.items():
        if other == contract or not mine:
            continue
        theirs = runs(text)
        shared = len(mine & theirs)
        if theirs and max(shared / len(mine), shared / len(theirs)) > COPY:
            found.append(other)
    return sorted(found)


def named_twice(tasks: list[dict], texts: dict[str, str]) -> dict[int, str]:
    """Tasks whose request names, in words, an agreement the collection holds more than once.

    A request that gives the contract's id says which copy it means, so it is fine.
    """
    found: dict[int, str] = {}
    known: dict[str, list[str]] = {}
    for task in tasks:
        for call in task["required"]:
            contract = call["contract"]
            if contract in task["prompt"] or contract not in texts:
                continue
            if contract not in known:
                known[contract] = copies(contract, texts)
            if known[contract]:
                found[task["id"]] = (
                    f"task {task['id']}: the request fits {contract!r} and also "
                    + ", ".join(repr(other) for other in known[contract])
                )
    return found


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
    everything = {
        name: read_contract(args.data / "corpus", name)
        for name in contracts_in(load_questions(args.data / "benchmarks" / "cuad.json"))
    }
    twice = named_twice(tasks, everything)
    # A task already run is not rewritten; its flaw is written on it instead.
    declared = {task["id"] for task in tasks if task.get("flaw")}
    wrong += [line for number, line in twice.items() if number not in declared]
    wrong += [
        f"task {number}: a flaw is written on it, but its request fits one contract only"
        for number in sorted(declared - set(twice))
    ]
    print("| # | Group | What the assistant is asked | Expected calls |")
    print("|---|---|---|---|")
    for task in tasks:
        prompt = task["prompt"].replace("|", "\\|")
        print(f"| {task['id']} | {task['group']} | {prompt} | {expected(task)} |")
    print()
    print(f"{len(tasks)} tasks, {len(names)} contracts, {len(wrong)} problems.")
    for line in wrong:
        print("  " + line)
    kept = [twice[number] for number in sorted(declared & set(twice))]
    if kept:
        print(f"{len(kept)} tasks with a known flaw, kept as they were run:")
        for line in kept:
            print("  " + line)
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

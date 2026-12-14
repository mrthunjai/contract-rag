"""Choose the test contracts once, and keep the choice in a committed file.

    python3 -m contract_search.split

The first run writes splits/test_contracts.txt. Every later run only reads it
and prints the counts. The file, not the seed, is the source of truth: to
change the split you would have to delete the file by hand, and from then on
no earlier result could be compared with a later one.

Questions are split by contract, never one by one. Questions about the same
contract share its wording, so a contract split across both groups would let
tuning see text that the test is supposed to keep unseen.
"""

from __future__ import annotations

import argparse
import random
from collections.abc import Iterable, Sequence
from pathlib import Path

from contract_search.data import Question, load_questions

TEST_SHARE = 0.3
SEED = 0
SPLIT_FILE = Path("splits/test_contracts.txt")


def contracts_in(questions: Iterable[Question]) -> list[str]:
    """Every contract that has at least one question, sorted.

    The names come from the benchmark file rather than from listing the data
    folder, so the split does not depend on how a file system spells accented
    file names.
    """
    return sorted({contract for q in questions for contract in q.contracts})


def choose_test_contracts(
    contracts: Iterable[str], test_share: float = TEST_SHARE, seed: int = SEED
) -> list[str]:
    """Pick the test contracts: sort, shuffle with a fixed seed, take the first share."""
    ordered = sorted(contracts)
    random.Random(seed).shuffle(ordered)
    count = round(len(ordered) * test_share)
    return sorted(ordered[:count])


def save_test_contracts(path: Path, test_contracts: Sequence[str]) -> None:
    """Write the list, one contract per line. Never overwrites an existing list."""
    if path.exists():
        raise FileExistsError(f"{path} already exists; the split is fixed")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for contract in test_contracts:
            handle.write(contract + "\n")


def load_test_contracts(path: Path = SPLIT_FILE) -> frozenset[str]:
    """Read the committed list of test contracts."""
    with open(path, encoding="utf-8") as handle:
        return frozenset(line.rstrip("\n") for line in handle if line.strip())


def split_questions(
    questions: Iterable[Question], test_contracts: frozenset[str]
) -> tuple[list[Question], list[Question]]:
    """Return (tuning questions, test questions)."""
    tuning: list[Question] = []
    test: list[Question] = []
    for question in questions:
        in_test = [contract in test_contracts for contract in question.contracts]
        if all(in_test):
            test.append(question)
        elif not any(in_test):
            tuning.append(question)
        else:
            raise ValueError(
                f"question straddles both groups: {question.query[:80]!r}"
            )
    return tuning, test


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    args = parser.parse_args()

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    contracts = contracts_in(questions)

    if SPLIT_FILE.exists():
        print(f"{SPLIT_FILE} already exists; it was read, not changed.")
    else:
        save_test_contracts(SPLIT_FILE, choose_test_contracts(contracts))
        print(f"Wrote {SPLIT_FILE} (share {TEST_SHARE}, seed {SEED}).")

    test_contracts = load_test_contracts(SPLIT_FILE)
    unknown = sorted(test_contracts - set(contracts))
    if unknown:
        raise SystemExit(
            f"{len(unknown)} listed test contracts are not in the benchmark, "
            f"for example {unknown[0]!r}"
        )
    tuning, test = split_questions(questions, test_contracts)

    print()
    print(f"{'Group':<8}{'Contracts':>10}{'Questions':>11}")
    print(f"{'Tuning':<8}{len(contracts) - len(test_contracts):>10,}{len(tuning):>11,}")
    print(f"{'Test':<8}{len(test_contracts):>10,}{len(test):>11,}")
    print(f"{'All':<8}{len(contracts):>10,}{len(tuning) + len(test):>11,}")


if __name__ == "__main__":
    main()

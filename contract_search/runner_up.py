"""When step 1 picks the wrong contract, how near the top is the right one?

    python3 -m contract_search.runner_up

Step 1 of the chosen search takes the contract of the one best passage for the
whole question. This lists contracts in the order their best passages come,
and counts where the right contract stands, on the tuning contracts only. It
is the measurement behind `search_contracts` returning the next contracts too.
Keyword search only, so it needs nothing installed.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from contract_search import chosen
from contract_search.compare import Corpus
from contract_search.data import Span, load_questions
from contract_search.split import contracts_in, load_test_contracts

# How many of the best passages are read to find the first few contracts.
PASSAGES = 200


def contracts_in_order(index, passages: Sequence[Span], query: str, count: int) -> list[str]:
    """The first `count` different contracts among the best passages for `query`.

    The first one is the contract step 1 picks.
    """
    found: list[str] = []
    for number, _ in index.search(query, PASSAGES):
        contract = passages[number].file_path
        if contract not in found:
            found.append(contract)
            if len(found) == count:
                break
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    questions = load_questions(args.data / "benchmarks" / "cuad.json")
    test = load_test_contracts()
    corpus = Corpus(args.data / "corpus", contracts_in(questions), chosen.CUTTING, chosen.SIZE)
    tuning = [q for q in questions if not set(q.contracts) & test]
    places: Counter[str] = Counter()
    for question in tuning:
        [right] = question.contracts
        order = contracts_in_order(corpus.index, corpus.passages, question.query, 5)
        place = order.index(right) + 1 if right in order else None
        places["first" if place == 1 else f"{place}" if place else "not in the first five"] += 1
    wrong = len(tuning) - places["first"]
    print(f"{len(tuning):,} tuning questions. Step 1 picks the right contract for {places['first']:,}.")
    print(f"For the other {wrong:,}, the right contract is:")
    for place in ("2", "3", "4", "5", "not in the first five"):
        print(f"  {'number ' + place if place.isdigit() else place:<22} {places[place]:>4}  ({places[place] / wrong:.0%})")


if __name__ == "__main__":
    main()

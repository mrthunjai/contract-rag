"""Random baseline: what the scorer reports when retrieval knows nothing.

    python3 -m contract_search.baseline

It runs on the tuning contracts only. Two scopes are shown:

- "All contracts": random passages from anywhere in the corpus. This is the
  floor for the real task.
- "Right contract": random passages from the contract the question is about.
  This is the floor for a retriever that has already found the contract.

Any real retriever has to beat these numbers at the same budget.
"""

from __future__ import annotations

import argparse
import random
from collections.abc import Sequence
from pathlib import Path

from contract_search.data import Span, load_questions, read_contract
from contract_search.scoring import score_question, summarise
from contract_search.split import contracts_in, load_test_contracts, split_questions

WINDOW = 500
BUDGETS = (500, 1_000, 2_000, 5_000)


def random_passages(
    rng: random.Random,
    contracts: Sequence[str],
    lengths: dict[str, int],
    budget: int,
) -> list[Span]:
    """Random WINDOW-character passages, more than enough to fill the budget."""
    passages = []
    for _ in range(2 * (budget // WINDOW + 1)):
        contract = rng.choice(contracts)
        length = lengths[contract]
        start = rng.randrange(max(1, length - WINDOW + 1))
        passages.append(Span(contract, start, min(length, start + WINDOW)))
    return passages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    tuning_contracts = contracts_in(tuning)
    corpus_dir = args.data / "corpus"
    lengths = {
        contract: len(read_contract(corpus_dir, contract))
        for contract in tuning_contracts
    }

    print(
        f"Random baseline on the tuning contracts: {len(tuning_contracts):,} "
        f"contracts, {len(tuning):,} questions, seed {args.seed}"
    )
    print()
    print(f"{'Scope':<16}{'Budget':>8}{'Recall':>10}{'Hit rate':>10}")
    for scope in ("All contracts", "Right contract"):
        for budget in BUDGETS:
            rng = random.Random(args.seed)
            scores = []
            for question in tuning:
                pool = (
                    tuning_contracts
                    if scope == "All contracts"
                    else list(question.contracts)
                )
                passages = random_passages(rng, pool, lengths, budget)
                scores.append(score_question(question, passages, budget))
            result = summarise(scores)
            print(
                f"{scope:<16}{budget:>8,}{result.recall:>10.2%}{result.hit_rate:>10.2%}"
            )


if __name__ == "__main__":
    main()

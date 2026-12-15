"""Look closely at questions the chosen setup got wrong. Tuning questions only.

    .venv/bin/python -m contract_search.misses

A miss is a question where less than half of the marked text was returned
within the budget. Ten are drawn at random with a fixed seed, so they are not
hand-picked. For each one this prints where the search went wrong:

- Did step 1 find the right contract?
- Where did the first search (inside the contract) place each passage that
  holds marked text? The reranker only reads the first few.
- Where did the reranker then place it, and did it fit inside the budget?
- What was returned first instead?

Run `final_run --split tuning` first: this reads the results it saved. The
test contracts are never read here, so they stay unseen for later stages.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence
from pathlib import Path

from contract_search import chosen
from contract_search.choose import Searcher, _not_saved
from contract_search.compare import Corpus
from contract_search.data import Span, load_questions, read_contract
from contract_search.final_run import REHEARSAL_RESULT
from contract_search.inspect_data import split_query
from contract_search.rerank import reorder
from contract_search.scoring import BUDGET, keep_within_budget, score_question
from contract_search.split import contracts_in, load_test_contracts, split_questions

COUNT = 10
SEED = 0


def pick_misses(
    found_and_marked: Sequence[tuple[int, int]], count: int = COUNT, seed: int = SEED
) -> list[int]:
    """Positions of `count` randomly drawn misses, in rising order.

    A miss is a question with less than half its marked characters found.
    """
    misses = [
        position
        for position, (found, marked) in enumerate(found_and_marked)
        if 2 * found < marked
    ]
    drawn = random.Random(seed).sample(misses, min(count, len(misses)))
    return sorted(drawn)


def holders(passages: Sequence[Span], first: int, last: int, span: Span) -> list[int]:
    """Positions of the passages in first..last-1 that overlap a marked span."""
    return [
        number
        for number in range(first, last)
        if passages[number].start < span.end and span.start < passages[number].end
    ]


def _short(text: str, limit: int = 260) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    parser.add_argument("--count", type=int, default=COUNT)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
    from contract_search.rerank import Reranker
    from contract_search.scoring import BUDGETS

    with open(REHEARSAL_RESULT, encoding="utf-8") as handle:
        rehearsal = json.load(handle)
    column = BUDGETS.index(BUDGET)
    at_budget = [
        tuple(row[column])
        for row in rehearsal["per_question"]["found_and_marked"]["Reranked"]
    ]

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    if len(tuning) != len(at_budget):
        raise SystemExit("the saved rehearsal does not match the tuning questions")
    all_misses = sum(2 * found < marked for found, marked in at_budget)
    nothing = sum(found == 0 for found, _ in at_budget)
    picked = pick_misses(at_budget, args.count, args.seed)

    model = Model()
    corpus_dir = args.data / "corpus"
    corpus = Corpus(
        corpus_dir, contracts_in(questions), chosen.CUTTING, chosen.SIZE, "keyword"
    )
    vectors = passage_vectors(
        corpus.texts, _not_saved, Path("cache") / f"{chosen.CUTTING}-{chosen.SIZE}.npz"
    )
    searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries))
    reranker = Reranker(chosen.RERANKER)

    print(
        f"Chosen setup on the tuning questions, budget {BUDGET:,}: "
        f"{all_misses:,} of {len(tuning):,} questions are misses (under half the "
        f"marked text found); {nothing:,} of those found none of it."
    )
    print(f"{len(picked)} misses drawn at random, seed {args.seed}.")

    for label, position in enumerate(picked, start=1):
        question = tuning[position]
        [contract] = question.contracts
        _, actual = split_query(question.query)
        text = read_contract(corpus_dir, contract)
        first, last = corpus.ranges[contract]

        found_contract = searcher.find_contract(question.query, chosen.FIND)
        first_search = (
            searcher.search_inside(actual, found_contract, chosen.INSIDE)
            if found_contract
            else []
        )
        pairs = [(actual, corpus.texts[n]) for n in first_search[: chosen.DEPTH]]
        final = reorder(first_search, reranker.scores(pairs), chosen.DEPTH)
        retrieved = [corpus.passages[n] for n in final]
        score = score_question(question, retrieved, BUDGET)
        kept = keep_within_budget(retrieved, BUDGET).get(contract, [])

        print()
        print("=" * 100)
        print(f"MISS {label}  (tuning question {position})  {contract}")
        print(f"Question: {actual}")
        print(
            f"Contract: {len(text):,} characters in {last - first} passages. "
            f"Marked: {len(question.spans)} place(s), {score.marked_chars:,} characters. "
            f"Found: {score.found_chars:,} ({score.recall:.0%})."
        )
        print(
            "Step 1 found the right contract."
            if found_contract == contract
            else f"Step 1 found the WRONG contract: {found_contract}"
        )
        for span in question.spans[:6]:
            print(f"  MARKED [{span.start:,}-{span.end:,}] {_short(text[span.start:span.end])!r}")
            for number in holders(corpus.passages, first, last, span):
                passage = corpus.passages[number]
                rank_first = (
                    first_search.index(number) + 1 if number in first_search else None
                )
                rank_final = final.index(number) + 1 if number in final else None
                in_budget = sum(
                    max(0, min(end, passage.end) - max(start, passage.start))
                    for start, end in kept
                )
                read = (
                    "read by the reranker"
                    if rank_first and rank_first <= chosen.DEPTH
                    else "NOT read by the reranker"
                )
                print(
                    f"      held by passage [{passage.start:,}-{passage.end:,}]: "
                    f"first search place {rank_first}, {read}, final place "
                    f"{rank_final}, {in_budget} of its {passage.length} characters "
                    "inside the budget"
                )
        if len(question.spans) > 6:
            print(f"  ... and {len(question.spans) - 6} more marked places")
        print("  RETURNED FIRST:")
        for place, number in enumerate(final[:4], start=1):
            passage = corpus.passages[number]
            was = first_search.index(number) + 1
            print(
                f"    {place}. (first search place {was}) "
                f"[{passage.start:,}-{passage.end:,}] {_short(corpus.texts[number])!r}"
            )


if __name__ == "__main__":
    main()

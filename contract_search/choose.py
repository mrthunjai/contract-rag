"""Stage 3: compare complete setups on the tuning contracts, with intervals.

    .venv/bin/python -m contract_search.choose

Every setup searches in two steps (docs/log.md, 15 December, has the reason):
step 1 finds the contract using the whole question, step 2 searches inside it
using the actual question only. A setup is four choices:

- how contracts are cut ("fixed" or "sentences") and the size limit,
- which search finds the contract ("keyword" or "embedding"),
- which search works inside it ("keyword", "embedding", or "both", which
  combines the two rankings as described in combine.py).

Run `compare --search embedding` first: this reads the passage vectors it
saved. Tuning questions only; nothing here reads a test question.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from contract_search.combine import fuse
from contract_search.compare import TOP, Corpus
from contract_search.data import Question, Span, load_questions
from contract_search.inspect_data import split_query
from contract_search.intervals import excludes_zero, interval
from contract_search.passages import METHODS, SIZES
from contract_search.scoring import BUDGET, BUDGETS, score_question
from contract_search.split import contracts_in, load_test_contracts, split_questions

# (search that finds the contract, search used inside it)
KINDS = (
    ("keyword", "keyword"),
    ("embedding", "embedding"),
    ("keyword", "embedding"),
    ("keyword", "both"),
)
SCORES_FILE = Path("cache/tuning_scores.json")


@dataclass(frozen=True)
class Setup:
    """One complete way of searching."""

    method: str
    size: int
    find: str
    inside: str

    @property
    def name(self) -> str:
        return f"{self.method} {self.size:,} | find: {self.find} | inside: {self.inside}"


class Searcher:
    """Two-step search over one way of cutting, with both kinds of search ready."""

    def __init__(self, corpus: Corpus, embedding_index) -> None:
        """`corpus` must have been built with search="keyword"."""
        self.corpus = corpus
        self.indexes = {"keyword": corpus.index, "embedding": embedding_index}
        self._found: dict[tuple[str, str], str | None] = {}

    def find_contract(self, query: str, by: str) -> str | None:
        """Step 1: the contract the best passage for the whole question comes from."""
        key = (query, by)
        if key not in self._found:
            best = self.indexes[by].search(query, 1)
            self._found[key] = (
                self.corpus.passages[best[0][0]].file_path if best else None
            )
        return self._found[key]

    def search_inside(self, text: str, contract: str, by: str) -> list[int]:
        """Step 2: passages of one contract, best first, as positions."""
        first, last = self.corpus.ranges[contract]
        if by == "both":
            return fuse(
                [
                    self.search_inside(text, contract, "keyword"),
                    self.search_inside(text, contract, "embedding"),
                ]
            )
        return [n for n, _ in self.indexes[by].search(text, TOP, first, last)]

    def search(self, question: Question, find: str, inside: str) -> list[Span]:
        """Ranked passages for one question, best first."""
        contract = self.find_contract(question.query, find)
        if contract is None:
            return []
        _, actual_question = split_query(question.query)
        return [
            self.corpus.passages[number]
            for number in self.search_inside(actual_question, contract, inside)
        ]


def _not_saved(texts):
    raise RuntimeError(
        "passage vectors are not saved for this cutting; run "
        "`python -m contract_search.compare --search embedding` first"
    )


def _not_prepared(texts):
    raise RuntimeError(f"question was not embedded ahead of time: {texts[0][:60]!r}")


def run_cutting(
    data: Path, subset: str, method: str, size: int, known: dict
) -> dict[tuple[str, str], list[list[tuple[int, int]]]]:
    """For one cutting: every kind's (found, marked) characters per question and budget."""
    from contract_search.embedding import EmbeddingIndex, passage_vectors

    questions = load_questions(data / "benchmarks" / f"{subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    corpus = Corpus(data / "corpus", contracts_in(questions), method, size, "keyword")
    vectors = passage_vectors(
        corpus.texts, _not_saved, Path("cache") / f"{method}-{size}.npz"
    )
    searcher = Searcher(corpus, EmbeddingIndex(vectors, _not_prepared, known))

    results: dict[tuple[str, str], list[list[tuple[int, int]]]] = {
        kind: [] for kind in KINDS
    }
    for question in tuning:
        for find, inside in KINDS:
            retrieved = searcher.search(question, find, inside)
            row = []
            for budget in BUDGETS:
                score = score_question(question, retrieved, budget)
                row.append((score.found_chars, score.marked_chars))
            results[(find, inside)].append(row)
    return results


def recalls(rows: list[list[tuple[int, int]]], budget: int = BUDGET) -> list[float]:
    """Per-question recall at one budget."""
    column = BUDGETS.index(budget)
    return [row[column][0] / row[column][1] for row in rows]


def hits(rows: list[list[tuple[int, int]]], budget: int = BUDGET) -> list[float]:
    """Per-question hit (1.0 or 0.0) at one budget."""
    column = BUDGETS.index(budget)
    return [float(2 * row[column][0] >= row[column][1]) for row in rows]


def _range(low: float, high: float) -> str:
    return f"[{low:.1%}, {high:.1%}]"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    from contract_search.embedding import Model

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    contracts = [question.contracts[0] for question in tuning]

    texts = sorted(
        {
            text
            for question in tuning
            for text in (question.query, split_query(question.query)[1])
        }
    )
    known = dict(zip(texts, Model().queries(texts)))

    cuttings = [(method, size) for method in METHODS for size in SIZES]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(run_cutting, args.data, args.subset, method, size, known)
            for method, size in cuttings
        ]
        by_cutting = [future.result() for future in futures]
    scores = {
        Setup(method, size, find, inside): rows
        for (method, size), result in zip(cuttings, by_cutting)
        for (find, inside), rows in result.items()
    }

    SCORES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(SCORES_FILE, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "budgets": BUDGETS,
                "contracts": contracts,
                "setups": [
                    {
                        "method": setup.method,
                        "size": setup.size,
                        "find": setup.find,
                        "inside": setup.inside,
                        "found_and_marked": rows,
                    }
                    for setup, rows in scores.items()
                ],
            },
            handle,
        )

    print(
        f"Two-step setups, tuning questions only: {len(tuning):,} questions about "
        f"{len(set(contracts)):,} contracts; searching "
        f"{len(contracts_in(questions)):,} contracts"
    )
    print(
        f"Budget {BUDGET:,} characters. Each range is a 95% interval from redrawing "
        "contracts."
    )
    print()
    print(
        f"{'Cutting':<11}{'Size':>6}  {'Find':<10}{'Inside':<10}"
        f"{'Recall':>8}{'range':>17}{'Hit rate':>10}{'range':>17}"
    )
    average = {}
    for setup, rows in scores.items():
        recall, r_low, r_high = interval(recalls(rows), contracts)
        hit, h_low, h_high = interval(hits(rows), contracts)
        average[setup] = recall
        print(
            f"{setup.method:<11}{setup.size:>6,}  {setup.find:<10}{setup.inside:<10}"
            f"{recall:>8.1%}{_range(r_low, r_high):>17}"
            f"{hit:>10.1%}{_range(h_low, h_high):>17}"
        )

    def compare(first: Setup, second: Setup) -> None:
        gaps = [a - b for a, b in zip(recalls(scores[first]), recalls(scores[second]))]
        gap, low, high = interval(gaps, contracts)
        verdict = "more than chance" if excludes_zero(low, high) else "may be chance"
        print(f"{gap:>+7.1%} {_range(low, high):>16}  {verdict:<17} {first.name}")
        print(f"{'':>25}  {'against':<17} {second.name}")

    best = max(average, key=average.get)
    print()
    print(f"Best average recall: {best.name}")
    print()
    print("Differences in recall (first minus second), with 95% intervals")
    print()
    print("The best setup against the same search with each other cutting:")
    for method, size in cuttings:
        if (method, size) != (best.method, best.size):
            compare(best, Setup(method, size, best.find, best.inside))
    print()
    print("At the best cutting, each kind of search against the next:")
    here = [Setup(best.method, best.size, find, inside) for find, inside in KINDS]
    ranked = sorted(here, key=average.get, reverse=True)
    for first, second in zip(ranked, ranked[1:]):
        compare(first, second)


if __name__ == "__main__":
    main()

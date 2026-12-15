"""Compare ways of cutting and searching, on the tuning contracts only.

    python3 -m contract_search.compare --search keyword
    python3 -m contract_search.compare --search embedding

For each way of cutting (method and size limit) every contract is cut into
passages, the passages are prepared for keyword or embedding search, and
every tuning question is searched four ways. Embedding search needs the
packages listed in README.md and saves its passage vectors under cache/.

Every question in this benchmark has two parts: "Consider the <name of the
contract>; <the actual question>". The name is what tells you which contract
is meant. The actual question is what tells you which part of it to return.

- "All contracts, one step": one search with the whole question, over every
  contract. The plain way to do it.
- "All contracts, two steps": first search with the whole question and take
  the contract the best passage comes from. Then search inside that contract
  with the actual question only. This is the real task and the headline.
- "Right contract, whole question" and "Right contract, question only": the
  search is kept inside the contract the question is about, which the search
  is simply told. This shows how good a method is once the contract is known,
  and is the ceiling for the two-step search.

The questions come from the tuning contracts only. The text being searched is
every contract, test contracts included, because the task is to search the
whole collection and because the tuning and test numbers are only comparable
if both search a pile of the same size. No test question or marked answer is
read here.
"""

from __future__ import annotations

import argparse
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from contract_search.data import Question, Span, load_questions, read_contract
from contract_search.inspect_data import split_query
from contract_search.keyword import KeywordIndex
from contract_search.passages import METHODS, SIZES, cut
from contract_search.scoring import (
    BUDGET,
    BUDGETS,
    Summary,
    score_question,
    summarise,
)
from contract_search.split import contracts_in, load_test_contracts, split_questions

SEARCHES = ("keyword", "embedding")

SCOPES = (
    "All contracts, one step",
    "All contracts, two steps",
    "Right contract, whole question",
    "Right contract, question only",
)

# Passages asked for per search: far more than any budget here can hold.
TOP = 200


@dataclass(frozen=True)
class Row:
    """One line of the table."""

    method: str
    size: int
    passages: int
    scope: str
    by_budget: tuple[Summary, ...]
    kept_at_budget: float
    seconds: float


class Corpus:
    """Every contract cut into passages, in contract order, ready to search."""

    def __init__(
        self,
        corpus_dir: Path,
        contracts: list[str],
        method: str,
        size: int,
        search: str = "keyword",
        cache_dir: Path = Path("cache"),
    ) -> None:
        self.passages: list[Span] = []
        self.ranges: dict[str, tuple[int, int]] = {}
        texts: list[str] = []
        for contract in contracts:
            text = read_contract(corpus_dir, contract)
            first = len(self.passages)
            for start, end in cut(text, method, size):
                self.passages.append(Span(contract, start, end))
                texts.append(text[start:end])
            self.ranges[contract] = (first, len(self.passages))
        self.texts = texts
        if search == "keyword":
            self.index = KeywordIndex(texts)
        elif search == "embedding":
            # Imported here so that keyword search runs with nothing installed.
            from contract_search import embedding

            model = embedding.Model()
            vectors = embedding.passage_vectors(
                texts, model.passages, cache_dir / f"{method}-{size}.npz"
            )
            self.index = embedding.EmbeddingIndex(vectors, model.queries)
        else:
            raise ValueError(f"unknown search: {search!r}")

    def _inside(self, query: str, contract: str) -> list[tuple[int, float]]:
        first, last = self.ranges[contract]
        return self.index.search(query, TOP, first, last)

    def search(self, question: Question, scope: str) -> list[Span]:
        """Ranked passages for one question, best first."""
        _, actual_question = split_query(question.query)
        if scope == "All contracts, one step":
            found = self.index.search(question.query, TOP)
        elif scope == "All contracts, two steps":
            best = self.index.search(question.query, 1)
            found = (
                self._inside(actual_question, self.passages[best[0][0]].file_path)
                if best
                else []
            )
        else:
            # The benchmark has no question about more than one contract.
            [contract] = question.contracts
            whole = scope == "Right contract, whole question"
            found = self._inside(question.query if whole else actual_question, contract)
        return [self.passages[number] for number, _ in found]


def run_one(data: Path, subset: str, method: str, size: int, search: str) -> list[Row]:
    """Measure one way of cutting, in every scope, at every budget."""
    questions = load_questions(data / "benchmarks" / f"{subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    corpus = Corpus(data / "corpus", contracts_in(questions), method, size, search)
    if search == "embedding":
        corpus.index.prepare(
            text
            for question in tuning
            for text in (question.query, split_query(question.query)[1])
        )

    rows = []
    for scope in SCOPES:
        started = time.perf_counter()
        scores = {budget: [] for budget in BUDGETS}
        for question in tuning:
            retrieved = corpus.search(question, scope)
            for budget in BUDGETS:
                scores[budget].append(score_question(question, retrieved, budget))
        rows.append(
            Row(
                method=method,
                size=size,
                passages=len(corpus.passages),
                scope=scope,
                by_budget=tuple(summarise(scores[budget]) for budget in BUDGETS),
                kept_at_budget=sum(s.kept_chars for s in scores[BUDGET])
                / len(scores[BUDGET]),
                seconds=time.perf_counter() - started,
            )
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    parser.add_argument("--search", choices=SEARCHES, default="keyword")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    print(
        f"{args.search.capitalize()} search, tuning questions only: "
        f"{len(tuning):,} questions about "
        f"{len(contracts_in(tuning)):,} contracts; searching "
        f"{len(contracts_in(questions)):,} contracts"
    )
    print(
        f"Each cell is recall / hit rate. Headline budget: {BUDGET:,} characters."
    )
    print()

    configs = [(method, size) for method in METHODS for size in SIZES]
    if args.search == "keyword":
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = [
                pool.submit(run_one, args.data, args.subset, method, size, args.search)
                for method, size in configs
            ]
            results = [future.result() for future in futures]
    else:
        # One at a time: the embedding model already uses the whole machine.
        results = [
            run_one(args.data, args.subset, method, size, args.search)
            for method, size in configs
        ]

    header = f"{'Cutting':<11}{'Size':>6}{'Passages':>10}"
    for budget in BUDGETS:
        header += f"{f'at {budget:,}':>18}"
    header += f"{'Kept':>7}{'Secs':>7}"
    print(header)
    print()
    for scope in SCOPES:
        print(scope)
        for rows in results:
            for row in rows:
                if row.scope != scope:
                    continue
                line = f"{row.method:<11}{row.size:>6,}{row.passages:>10,}"
                for summary in row.by_budget:
                    cell = f"{summary.recall:.1%} / {summary.hit_rate:.1%}"
                    line += f"{cell:>18}"
                line += f"{row.kept_at_budget:>7,.0f}{row.seconds:>7.0f}"
                print(line)
        print()
    print(
        f"Kept = average characters kept at the {BUDGET:,} budget "
        "(shows the budget was filled). Secs = search time for all questions."
    )


if __name__ == "__main__":
    main()

"""Print what the data looks like before any retrieval code is written.

Run from the project folder:

    python3 -m contract_search.inspect_data
    python3 -m contract_search.inspect_data --examples 20 --seed 7

It answers the questions that decide the match rule and the splitting methods:
how many questions each contract has, how long contracts and marked answers
are, whether a question's text names its contract, and whether every offset
actually lands inside its file.
"""

from __future__ import annotations

import argparse
import random
import statistics
from collections import Counter
from pathlib import Path

from contract_search.data import (
    Question,
    list_contracts,
    load_questions,
    read_contract,
)

PREFIX = "Consider the "
# ContractNLI also writes "Consider <party>'s <title>; <question>".
SHORT_PREFIX = "Consider "


def summarise(values: list[int]) -> str:
    """Smallest, middle and largest of a list of counts or lengths."""
    if not values:
        return "none"
    return (
        f"min {min(values):,}  median {int(statistics.median(values)):,}  "
        f"max {max(values):,}"
    )


def split_query(query: str) -> tuple[str | None, str]:
    """Split "Consider the <title>; <question>" into (title, question).

    ContractNLI's "Consider DBT's Mutual Non-Disclosure Agreement; <question>"
    splits the same way, with "DBT's Mutual Non-Disclosure Agreement" as the
    title. Every CUAD question starts with "Consider the ", so it splits as
    before. Returns (None, query) when the query follows neither pattern.
    """
    for prefix in (PREFIX, SHORT_PREFIX):
        if query.startswith(prefix) and "; " in query:
            title, question = query[len(prefix) :].split("; ", 1)
            return title, question
    return None, query


def finding_words(query: str) -> str:
    """What step 1 searches with: the title when the query has one, else all of it."""
    title, _ = split_query(query)
    return title if title else query


def find_bad_spans(
    questions: list[Question], lengths: dict[str, int]
) -> list[tuple[str, str]]:
    """List (reason, detail) for every span that cannot be a real passage."""
    problems = []
    for question in questions:
        for span in question.spans:
            where = f"{span.file_path} [{span.start}, {span.end})"
            if span.file_path not in lengths:
                problems.append(("file missing from corpus", where))
            elif span.start < 0 or span.end <= span.start:
                problems.append(("empty or reversed", where))
            elif span.end > lengths[span.file_path]:
                problems.append(("runs past the end of the file", where))
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    parser.add_argument("--examples", type=int, default=5)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    corpus_dir = args.data / "corpus"
    benchmark_file = args.data / "benchmarks" / f"{args.subset}.json"

    contracts = list_contracts(corpus_dir, args.subset)
    texts = {path: read_contract(corpus_dir, path) for path in contracts}
    lengths = {path: len(text) for path, text in texts.items()}
    questions = load_questions(benchmark_file)

    print(f"Contracts in corpus/{args.subset}: {len(contracts):,}")
    print(f"Questions in benchmarks/{args.subset}.json: {len(questions):,}")

    per_contract = Counter(
        contract for question in questions for contract in question.contracts
    )
    without_questions = [path for path in contracts if path not in per_contract]
    multi_file = sum(1 for question in questions if len(question.contracts) > 1)
    print()
    print(f"Questions per contract:        {summarise(list(per_contract.values()))}")
    print(f"Contracts with no questions:   {len(without_questions):,}")
    print(f"Questions spanning >1 file:    {multi_file:,}")

    span_lengths = [span.length for q in questions for span in q.spans]
    print()
    print(f"Contract length (characters):  {summarise(list(lengths.values()))}")
    print(f"Answer span length:            {summarise(span_lengths)}")
    print(
        f"Answer spans per question:     {summarise([len(q.spans) for q in questions])}"
    )

    parts = [split_query(question.query) for question in questions]
    named = sum(1 for title, _ in parts if title is not None)
    kinds = Counter(question for _, question in parts)
    print()
    print(f'Queries shaped "Consider the <title>; <question>": {named:,}')
    print(f"Distinct question wordings:    {len(kinds):,}")
    for wording, count in kinds.most_common(5):
        print(f"  {count:>5,}  {wording}")

    problems = find_bad_spans(questions, lengths)
    print()
    print(f"Spans that do not fit their file: {len(problems):,}")
    for reason, where in problems[:10]:
        print(f"  {reason}: {where}")

    rng = random.Random(args.seed)
    sample = rng.sample(questions, min(args.examples, len(questions)))
    for number, question in enumerate(sample, start=1):
        print()
        print(f"--- Example {number} ---")
        print(f"Query: {question.query}")
        for span in question.spans:
            passage = texts.get(span.file_path, "")[span.start : span.end]
            shown = " ".join(passage.split())
            if len(shown) > 300:
                shown = shown[:300] + " ..."
            print(f"File:  {span.file_path}  [{span.start:,}, {span.end:,})")
            print(f"Text:  {shown}")


if __name__ == "__main__":
    main()

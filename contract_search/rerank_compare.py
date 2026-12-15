"""Stage 3, part 3: does a reranker on top of the leading setup help?

    .venv/bin/python -m contract_search.rerank_compare
    .venv/bin/python -m contract_search.rerank_compare --reranker gte-modernbert

Tuning questions only. The leading setup (docs/log.md, 15 December) cuts
contracts into sentence-based passages of 500 characters, finds the contract
with keyword search and searches inside it with embedding search. Here the
reranker re-orders that search's first 10, 25 or 50 passages.

Two things are reported for each depth: what it does to the score, and how
long one question takes, because a better score that takes ten times as long
may not be worth it.

Each run saves its per-question results under cache/. A run with another
reranker also prints the difference against the default one, if that has been
run, so two rerankers are compared on the same questions.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from contract_search.choose import Searcher, Setup, _not_saved, hits, recalls
from contract_search.compare import Corpus
from contract_search.data import load_questions
from contract_search.inspect_data import split_query
from contract_search.intervals import excludes_zero, interval
from contract_search.rerank import DEFAULT, DEPTHS, RERANKERS, Reranker, reorder
from contract_search.scoring import BUDGET, BUDGETS, score_question
from contract_search.split import contracts_in, load_test_contracts, split_questions

LEAD = Setup(method="sentences", size=500, find="keyword", inside="embedding")

# Questions timed one at a time, spread evenly through the tuning questions.
TIMED = 100


def saved_file(name: str) -> Path:
    return Path("cache") / f"rerank_{name}.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default="cuad")
    parser.add_argument("--reranker", choices=sorted(RERANKERS), default=DEFAULT)
    parser.add_argument("--depths", type=int, nargs="+", default=list(DEPTHS))
    args = parser.parse_args()
    depths = tuple(sorted(args.depths))

    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    contracts = [question.contracts[0] for question in tuning]
    actual = [split_query(question.query)[1] for question in tuning]

    model = Model()
    corpus = Corpus(
        args.data / "corpus", contracts_in(questions), LEAD.method, LEAD.size, "keyword"
    )
    vectors = passage_vectors(
        corpus.texts, _not_saved, Path("cache") / f"{LEAD.method}-{LEAD.size}.npz"
    )
    wordings = sorted(set(actual))
    known = dict(zip(wordings, model.queries(wordings)))
    searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries, known))
    reranker = Reranker(args.reranker)

    # The first search, then every pair the deepest reranking will need.
    deepest = max(depths)
    rankings = []
    pairs = []
    for question, text in zip(tuning, actual):
        contract = searcher.find_contract(question.query, LEAD.find)
        ranking = (
            searcher.search_inside(text, contract, LEAD.inside) if contract else []
        )
        rankings.append(ranking)
        pairs += [(text, corpus.texts[number]) for number in ranking[:deepest]]
    started = time.perf_counter()
    all_scores = reranker.scores(pairs)
    scoring_seconds = time.perf_counter() - started

    rows = {depth: [] for depth in (0, *depths)}
    position = 0
    for question, ranking in zip(tuning, rankings):
        count = min(deepest, len(ranking))
        scores = all_scores[position : position + count]
        position += count
        for depth in rows:
            order = reorder(ranking, scores, depth)
            retrieved = [corpus.passages[number] for number in order]
            row = []
            for budget in BUDGETS:
                score = score_question(question, retrieved, budget)
                row.append((score.found_chars, score.marked_chars))
            rows[depth].append(row)

    # Time per question, one question at a time, as a real user would see it.
    step = max(1, len(tuning) // TIMED)
    sample = list(range(0, len(tuning), step))[:TIMED]
    search_ms = []
    rerank_ms = {depth: [] for depth in depths}
    for number in sample:
        question, text = tuning[number], actual[number]
        started = time.perf_counter()
        best = corpus.index.search(question.query, 1)
        vector = model.queries([text])[0]
        if best:
            first, last = corpus.ranges[corpus.passages[best[0][0]].file_path]
            order = (vectors[first:last] @ vector).argsort(kind="stable")[::-1]
            ranking = [first + int(place) for place in order]
        else:
            ranking = []
        search_ms.append(1_000 * (time.perf_counter() - started))
        for depth in depths:
            started = time.perf_counter()
            reranker.scores([(text, corpus.texts[n]) for n in ranking[:depth]])
            rerank_ms[depth].append(1_000 * (time.perf_counter() - started))

    with open(saved_file(args.reranker), "w", encoding="utf-8") as handle:
        json.dump(
            {
                "reranker": RERANKERS[args.reranker],
                "budgets": BUDGETS,
                "contracts": contracts,
                "found_and_marked": {str(depth): rows[depth] for depth in rows},
            },
            handle,
        )

    print(
        f"Reranker: {args.reranker} = {RERANKERS[args.reranker][0]}\n"
        f"Reranking on top of: {LEAD.name}\n"
        f"Tuning questions only: {len(tuning):,} questions about "
        f"{len(set(contracts)):,} contracts. Budget {BUDGET:,} characters."
    )
    print(
        f"{len(pairs):,} question-passage pairs scored in {scoring_seconds:.0f} "
        "seconds as one batch."
    )
    print()
    print(
        f"{'Depth':>7}{'Recall':>8}{'range':>17}{'Hit rate':>10}{'range':>17}"
        f"{'ms/question':>13}"
    )
    base_ms = statistics.median(search_ms)
    for depth in rows:
        recall, r_low, r_high = interval(recalls(rows[depth]), contracts)
        hit, h_low, h_high = interval(hits(rows[depth]), contracts)
        cost = base_ms + (statistics.median(rerank_ms[depth]) if depth else 0.0)
        label = "none" if depth == 0 else str(depth)
        print(
            f"{label:>7}{recall:>8.1%}{f'[{r_low:.1%}, {r_high:.1%}]':>17}"
            f"{hit:>10.1%}{f'[{h_low:.1%}, {h_high:.1%}]':>17}{cost:>13.0f}"
        )
    print()
    print("Difference in recall against no reranking, same questions:")
    for depth in depths:
        gaps = [a - b for a, b in zip(recalls(rows[depth]), recalls(rows[0]))]
        gap, low, high = interval(gaps, contracts)
        verdict = "more than chance" if excludes_zero(low, high) else "may be chance"
        print(f"{depth:>7}{gap:>+8.1%}  [{low:+.1%}, {high:+.1%}]  {verdict}")
    print()
    print("Each depth against the one before it:")
    for deeper, shallower in zip(depths[1:], depths):
        gaps = [
            a - b for a, b in zip(recalls(rows[deeper]), recalls(rows[shallower]))
        ]
        gap, low, high = interval(gaps, contracts)
        verdict = "more than chance" if excludes_zero(low, high) else "may be chance"
        print(
            f"{deeper:>4} - {shallower:<3}{gap:>+7.1%}  [{low:+.1%}, {high:+.1%}]  {verdict}"
        )
    if args.reranker != DEFAULT and saved_file(DEFAULT).exists():
        with open(saved_file(DEFAULT), encoding="utf-8") as handle:
            other = json.load(handle)
        if other["contracts"] == contracts and other["budgets"] == list(BUDGETS):
            print()
            print(f"Difference in recall against the {DEFAULT} reranker, same depth:")
            for depth in depths:
                if str(depth) not in other["found_and_marked"]:
                    continue
                theirs = recalls(other["found_and_marked"][str(depth)])
                gaps = [a - b for a, b in zip(recalls(rows[depth]), theirs)]
                gap, low, high = interval(gaps, contracts)
                verdict = (
                    "more than chance" if excludes_zero(low, high) else "may be chance"
                )
                print(f"{depth:>7}{gap:>+8.1%}  [{low:+.1%}, {high:+.1%}]  {verdict}")
    print()
    print("Recall at the other budgets:")
    for budget in BUDGETS:
        cells = "  ".join(
            f"{'none' if depth == 0 else depth}: "
            f"{sum(recalls(rows[depth], budget)) / len(tuning):.1%}"
            for depth in rows
        )
        print(f"  at {budget:,}: {cells}")
    print()
    print(
        f"ms/question = median over {len(sample)} questions run one at a time "
        "(find the contract, embed the question, search inside, rerank)."
    )


if __name__ == "__main__":
    main()

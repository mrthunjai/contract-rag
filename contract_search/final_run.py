"""Stage 3, part 4: score the four methods on one group of contracts.

    .venv/bin/python -m contract_search.final_run --split tuning
    .venv/bin/python -m contract_search.final_run --split test

The four methods, all with the cutting in chosen.py and all in two steps:

- Keyword:   keyword search finds the contract and searches inside it.
- Embedding: embedding search does both.
- Combined:  the chosen pair from chosen.py (one search finds the contract,
             the other searches inside it).
- Reranked:  Combined, then the reranker re-orders the best passages. This
             is the chosen setup.

`--split tuning` is a rehearsal and can be run any number of times. It should
reproduce the tuning numbers in docs/log.md, which shows this code measures
the same thing as the code the choices were made with.

`--split test` is the one honest measurement and is meant to run once. It
refuses to start if anything is uncommitted (so the choice is on record
first) or if a test result already exists, and it writes the result, with the
commit it ran from, to results/test_run.json.

The other two LegalBench-RAG contract sets were never used to choose
anything, so every one of their questions is a test question:

    .venv/bin/python -m contract_search.final_run --subset contractnli --split all
    .venv/bin/python -m contract_search.final_run --subset maud --split all

These follow the same run-once rules and write results/test_run_<subset>.json.
Step 1 picks among the contracts of that set only, as the benchmark does.

After those results were read, two fixes were chosen on the CUAD tuning
contracts. `--remeasured` scores a set again with them, once, into
results/test_run_<subset>_remeasured.json. It is labelled as re-measured, not
blind: the fixes were thought of after looking at these sets. The CUAD test
contracts can be re-measured the same way (`--split test --remeasured`, into
results/test_run_remeasured.json); their first score stays the blind one.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from contract_search import chosen
from contract_search.choose import Searcher, _not_saved, hits, recalls
from contract_search.compare import Corpus
from contract_search.data import Question, load_questions
from contract_search.inspect_data import finding_words, split_query
from contract_search.intervals import excludes_zero, interval
from contract_search.rerank import RERANKERS, reorder
from contract_search.scoring import BUDGET, BUDGETS, score_question
from contract_search.split import contracts_in, load_test_contracts, split_questions

# name -> (search that finds the contract, search inside it, reranked?)
METHODS = {
    "Keyword": ("keyword", "keyword", False),
    "Embedding": ("embedding", "embedding", False),
    "Combined": (chosen.FIND, chosen.INSIDE, False),
    "Reranked": (chosen.FIND, chosen.INSIDE, True),
}
TEST_RESULT = Path("results/test_run.json")
REHEARSAL_RESULT = Path("cache/tuning_run.json")
TUNED_ON = "cuad"
TIMED = 100

Rows = list[list[tuple[int, int]]]
Depth = int | Callable[[int], int]
ScorePairs = Callable[[Sequence[tuple[str, str]]], list[float]]


def result_path(subset: str, split: str, remeasured: bool = False) -> Path:
    """Where a run's result is written."""
    if split == "tuning":
        return REHEARSAL_RESULT
    after = "_remeasured" if remeasured else ""
    if split == "test":
        return TEST_RESULT.with_name(f"test_run{after}.json")
    return Path("results") / f"test_run_{subset}{after}.json"


def wrong_split(subset: str, split: str) -> str | None:
    """Why this subset and split do not go together, or None if they do.

    CUAD was split into tuning and test contracts. The other sets were never
    used to choose anything, so all their questions are scored, once.
    """
    if subset == TUNED_ON and split == "all":
        return "CUAD was split: use --split tuning or --split test."
    if subset != TUNED_ON and split != "all":
        return (
            f"Nothing was tuned on {subset}, so every question is a test "
            "question: use --split all."
        )
    return None


def refusal(
    result_exists: bool, uncommitted: str, target: Path = TEST_RESULT
) -> str | None:
    """Why the test run must not start, or None if it may.

    `uncommitted` is the output of `git status --porcelain`: empty when
    every change is committed.
    """
    if result_exists:
        return (
            f"{target} already exists. The test contracts are scored once; "
            "a second run would let the result be picked."
        )
    if uncommitted.strip():
        return (
            "There are uncommitted changes. Commit the chosen setup first, so "
            "the record shows it was fixed before the test contracts were scored."
        )
    return None


def evaluate(
    questions: Sequence[Question],
    searcher: Searcher,
    score_pairs: ScorePairs,
    depth: Depth,
) -> dict[str, Rows]:
    """For each method: (found, marked) characters per question and budget.

    `depth` is how many passages the reranker reads: a number, or a function
    of the contract's length in characters (chosen.depth_for).
    """
    rows: dict[str, Rows] = {name: [] for name in METHODS}
    for question in questions:
        _, actual_question = split_query(question.query)
        for name, (find, inside, reranked) in METHODS.items():
            contract = searcher.find_contract(finding_words(question.query), find)
            ranking = (
                searcher.search_inside(actual_question, contract, inside)
                if contract
                else []
            )
            if reranked:
                if not callable(depth):
                    reads = depth
                elif contract:
                    reads = depth(characters(searcher.corpus, contract))
                else:
                    reads = 0
                pairs = [
                    (actual_question, searcher.corpus.texts[number])
                    for number in ranking[:reads]
                ]
                ranking = reorder(ranking, score_pairs(pairs), reads)
            retrieved = [searcher.corpus.passages[number] for number in ranking]
            row = []
            for budget in BUDGETS:
                score = score_question(question, retrieved, budget)
                row.append((score.found_chars, score.marked_chars))
            rows[name].append(row)
    return rows


def characters(corpus: Corpus, contract: str) -> int:
    """A contract's length: where its last passage ends."""
    first, last = corpus.ranges[contract]
    return corpus.passages[last - 1].end if last > first else 0


def summary(rows: Rows, contracts: Sequence[str]) -> dict:
    """Recall and hit rate at the main budget with intervals, plus the other budgets."""
    recall, recall_low, recall_high = interval(recalls(rows), contracts)
    hit, hit_low, hit_high = interval(hits(rows), contracts)
    return {
        "recall": recall,
        "recall_interval": [recall_low, recall_high],
        "hit_rate": hit,
        "hit_rate_interval": [hit_low, hit_high],
        "recall_by_budget": {
            str(budget): sum(recalls(rows, budget)) / len(rows) for budget in BUDGETS
        },
    }


def difference(first: Rows, second: Rows, contracts: Sequence[str]) -> dict:
    """Recall of `first` minus recall of `second` on the same questions."""
    gaps = [a - b for a, b in zip(recalls(first), recalls(second))]
    gap, low, high = interval(gaps, contracts)
    return {"gap": gap, "interval": [low, high], "real": excludes_zero(low, high)}


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], capture_output=True, text=True, check=True
    ).stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--split", choices=("tuning", "test", "all"), required=True)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--subset", default=TUNED_ON)
    parser.add_argument(
        "--remeasured",
        action="store_true",
        help="score an untuned set again after the fixes (labelled, not blind)",
    )
    args = parser.parse_args()
    if args.remeasured and args.split == "tuning":
        raise SystemExit("--remeasured is for test scores: use --split test or --split all.")

    mismatch = wrong_split(args.subset, args.split)
    if mismatch:
        raise SystemExit(mismatch)
    target = result_path(args.subset, args.split, args.remeasured)
    if args.split != "tuning":
        reason = refusal(target.exists(), _git("status", "--porcelain"), target)
        if reason:
            raise SystemExit(reason)

    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
    from contract_search.rerank import Reranker

    questions = load_questions(args.data / "benchmarks" / f"{args.subset}.json")
    if args.split == "all":
        group = questions
    else:
        tuning, test = split_questions(questions, load_test_contracts())
        group = tuning if args.split == "tuning" else test
    contracts = [question.contracts[0] for question in group]

    model = Model()
    corpus = Corpus(
        args.data / "corpus",
        contracts_in(questions),
        chosen.CUTTING,
        chosen.SIZE,
        "keyword",
    )
    if args.subset == TUNED_ON:
        vectors = passage_vectors(
            corpus.texts,
            _not_saved,
            Path("cache") / f"{chosen.CUTTING}-{chosen.SIZE}.npz",
        )
    else:
        vectors = passage_vectors(
            corpus.texts,
            model.passages,
            Path("cache") / f"{args.subset}-{chosen.CUTTING}-{chosen.SIZE}.npz",
        )
    texts = sorted(
        {
            text
            for q in group
            for text in (finding_words(q.query), split_query(q.query)[1])
        }
    )
    known = dict(zip(texts, model.queries(texts)))
    searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries, known))
    reranker = Reranker(chosen.RERANKER)

    rows = evaluate(group, searcher, reranker.scores, chosen.depth_for)

    # Time per question for the chosen setup, one question at a time.
    step = max(1, len(group) // TIMED)
    search_ms, rerank_ms = [], []
    for question in group[::step][:TIMED]:
        _, actual_question = split_query(question.query)
        fresh = Searcher(corpus, EmbeddingIndex(vectors, model.queries))
        started = time.perf_counter()
        contract = fresh.find_contract(finding_words(question.query), chosen.FIND)
        ranking = (
            fresh.search_inside(actual_question, contract, chosen.INSIDE)
            if contract
            else []
        )
        search_ms.append(1_000 * (time.perf_counter() - started))
        started = time.perf_counter()
        reads = chosen.depth_for(characters(corpus, contract)) if contract else 0
        reranker.scores([(actual_question, corpus.texts[n]) for n in ranking[:reads]])
        rerank_ms.append(1_000 * (time.perf_counter() - started))

    names = list(METHODS)
    result = {
        "subset": args.subset,
        "remeasured": args.remeasured,
        "split": args.split,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(_git("status", "--porcelain")),
        "questions": len(group),
        "contracts": len(set(contracts)),
        "contracts_searched": len(contracts_in(questions)),
        "budget": BUDGET,
        "chosen": {
            "cutting": chosen.CUTTING,
            "size": chosen.SIZE,
            "find": chosen.FIND,
            "find_with": chosen.FIND_WITH,
            "inside": chosen.INSIDE,
            "reranker": RERANKERS[chosen.RERANKER][0],
            "depth": chosen.DEPTH,
            "long_contract": chosen.LONG_CONTRACT,
            "long_depth": chosen.LONG_DEPTH,
        },
        "methods": {name: summary(rows[name], contracts) for name in names},
        "differences": {
            f"{later} minus {earlier}": difference(rows[later], rows[earlier], contracts)
            for earlier, later in zip(names, names[1:])
        },
        "ms_per_question": {
            "search": statistics.median(search_ms),
            "reranking_adds": statistics.median(rerank_ms),
            "timed_questions": len(search_ms),
        },
        "per_question": {
            "contracts": contracts,
            "found_and_marked": rows,
        },
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(result, handle)

    title = {
        "tuning": "tuning contracts (rehearsal)",
        "test": (
            "TEST contracts, re-measured with the fixes (second look)"
            if args.remeasured
            else "TEST contracts"
        ),
        "all": (
            f"{args.subset}, re-measured after looking at this set (not blind)"
            if args.remeasured
            else f"{args.subset} (every question is a test question)"
        ),
    }[args.split]
    print(
        f"{title}: {result['questions']:,} questions about {result['contracts']:,} "
        f"contracts; searching {result['contracts_searched']:,} contracts"
    )
    print(
        f"Cutting: {chosen.CUTTING} {chosen.SIZE:,}. Budget {BUDGET:,} characters. "
        "Ranges are 95% intervals from redrawing contracts."
    )
    print()
    print(f"{'Method':<11}{'Recall':>8}{'range':>17}{'Hit rate':>10}{'range':>17}")
    for name in names:
        s = result["methods"][name]
        r_low, r_high = s["recall_interval"]
        h_low, h_high = s["hit_rate_interval"]
        print(
            f"{name:<11}{s['recall']:>8.1%}{f'[{r_low:.1%}, {r_high:.1%}]':>17}"
            f"{s['hit_rate']:>10.1%}{f'[{h_low:.1%}, {h_high:.1%}]':>17}"
        )
    print()
    print("Difference in recall, each method against the one before:")
    for label, d in result["differences"].items():
        low, high = d["interval"]
        verdict = "more than chance" if d["real"] else "may be chance"
        print(f"  {label:<28}{d['gap']:>+7.1%}  [{low:+.1%}, {high:+.1%}]  {verdict}")
    print()
    print("Recall at each budget:")
    for name in names:
        cells = "  ".join(
            f"{int(budget):,}: {value:.1%}"
            for budget, value in result["methods"][name]["recall_by_budget"].items()
        )
        print(f"  {name:<11}{cells}")
    print()
    timing = result["ms_per_question"]
    print(
        f"Time per question (median of {timing['timed_questions']}, one at a time): "
        f"search {timing['search']:.0f} ms, reranking adds "
        f"{timing['reranking_adds']:.0f} ms."
    )
    print(f"Saved to {target} (commit {result['commit'][:7]}).")


if __name__ == "__main__":
    main()

"""Stage 4: have a model answer questions, and grade the answers.

    .venv/bin/python -m contract_search.answer_run --arms pilot --answerable 10
    .venv/bin/python -m contract_search.answer_run --arms tuning --answerable 500
    .venv/bin/python -m contract_search.answer_run --split test --arms test

Each "arm" is one model, one effort setting and one amount of contract text.
For every question the chosen search (chosen.py) finds the contract and ranks
its passages once; each arm then sees either the first so-many characters of
that ranking or the whole contract, and its reply is graded by answers.py.

Questions: contracts are drawn at random (fixed seed) from the tuning
contracts until they hold `--answerable` questions that have an answer. Each
contract also gets as many no-answer questions as it has questions with an
answer, drawn from the original CUAD labels.

With `--arms tuning` the run ends by applying the size-choice rule of
docs/answer_rule.md to the main model's rows.

The arms run side by side, one thread each. Inside an arm the questions go one
at a time, contract by contract, so that a whole contract sent once is re-read
from the cache by the questions that follow.

`--split test` is the one honest measurement and is meant to run once: every
test contract, every question, at the settings in chosen_answers.py and with
the whole contract. It refuses to start if anything is uncommitted (so the
choice is on record first) or if a test result already exists, and it writes
the result, with the commit it ran from, to results/answers_test.json. Without
`--split test` only tuning contracts are used.

THIS SPENDS MONEY: every new call is billed to the signed-in organization.
Calls already made are read back from cache/answers/calls.jsonl for free, so a
run that stops part-way picks up where it left off.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from contract_search import chosen, chosen_answers
from contract_search.answer_table import (
    Graded,
    Range,
    choose_size,
    correct_flags,
    differences,
    gap,
    rates,
)
from contract_search.answers import (
    AnswerScore,
    ContractText,
    grade,
    parse_answer,
)
from contract_search.ask import HAIKU, SONNET, Asker, Reply, Usage, cost
from contract_search.choose import Searcher, _not_saved
from contract_search.compare import Corpus
from contract_search.data import Question, load_questions, read_contract
from contract_search.inspect_data import split_query
from contract_search.no_answer import candidates, check, draw, load_labels
from contract_search.prompt import SIZES, WHOLE, excerpts
from contract_search.rerank import reorder
from contract_search.split import contracts_in, load_test_contracts, split_questions

SEED = 0
LABELS = Path("data/cuad_labels/master_clauses.csv")

# name -> list of (model, effort, characters of contract text or WHOLE)
ARMS = {
    # A small first run: does everything work, and what does a call really cost?
    "pilot": [
        *[(SONNET, "low", size) for size in (*SIZES, WHOLE)],
        (SONNET, "high", SIZES[0]),
        (HAIKU, "low", SIZES[0]),
    ],
    # Two cheap rows, to look at raw replies after a change to the prompt.
    "probe": [(SONNET, "low", SIZES[0]), (HAIKU, "low", SIZES[0])],
    # The comparison that picks the amount of contract text. Sonnet is the main
    # model and the choice is made on its rows; Haiku is shown beside it.
    "tuning": [
        *[(SONNET, "low", size) for size in (*SIZES, WHOLE)],
        *[(HAIKU, "low", size) for size in (*SIZES, WHOLE)],
    ],
    # The one run on the test contracts: the chosen size and the whole contract.
    "test": [
        (model, chosen_answers.EFFORT, size)
        for model in (chosen_answers.MAIN_MODEL, chosen_answers.SECOND_MODEL)
        for size in (chosen_answers.SIZE, WHOLE)
    ],
}
MAIN_MODEL = chosen_answers.MAIN_MODEL
TEST_RESULT = Path("results/answers_test.json")
# The client retries a failed call this many times, waiting longer each time,
# before the run stops. Calls already made are kept, so a stopped run resumes.
RETRIES = 8


@dataclass(frozen=True)
class Item:
    """One question to ask: the benchmark's wording and what the lawyers marked."""

    query: str
    contract: str
    marked: tuple[tuple[int, int], ...]  # empty when the contract has no such clause


def test_refusal(split: str, arms: str, result_exists: bool, uncommitted: str) -> str | None:
    """Why this run must not start, or None if it may.

    `uncommitted` is the output of `git status --porcelain`: empty when
    everything is committed.
    """
    if split != "test":
        if arms == "test":
            return "The test arms are only for --split test."
        return None
    if arms != "test":
        return "The test contracts are answered with --arms test only."
    if result_exists:
        return (
            f"{TEST_RESULT} already exists. The test contracts are answered once; "
            "a second run would be a second look."
        )
    if uncommitted.strip():
        return (
            "There are uncommitted changes. Commit the chosen settings first, so "
            "the record shows they were fixed before the test contracts were used."
        )
    return None


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], capture_output=True, text=True, check=True
    ).stdout.strip()


def sample_contracts(questions: Sequence[Question], answerable: int, seed: int = SEED) -> list[str]:
    """Contracts drawn at random until they hold `answerable` questions, in draw order."""
    per_contract = Counter(question.contracts[0] for question in questions)
    order = sorted(per_contract)
    random.Random(seed).shuffle(order)
    drawn: list[str] = []
    total = 0
    for contract in order:
        if total >= answerable:
            break
        drawn.append(contract)
        total += per_contract[contract]
    return drawn


def build_items(questions: Sequence[Question], labels, contracts: Sequence[str]) -> list[Item]:
    """The questions for these contracts, with and without an answer, grouped by contract."""
    chosen_questions = [q for q in questions if q.contracts[0] in set(contracts)]
    wanted = Counter(q.contracts[0] for q in chosen_questions)
    without = draw(candidates(labels, chosen_questions), wanted)
    items: list[Item] = []
    for contract in contracts:
        items += [
            Item(q.query, contract, tuple((s.start, s.end) for s in q.spans))
            for q in chosen_questions
            if q.contracts[0] == contract
        ]
        items += [Item(q.query, contract, ()) for q in without if q.contract == contract]
    return items


def arm_name(model: str, effort: str, size) -> str:
    text = "whole contract" if size == WHOLE else f"{size:,} characters"
    return f"{model.removeprefix('claude-')} | effort {effort} | {text}"


def percent(value: Range | None) -> str:
    """'41.2% [35.0, 47.9]', or a dash when there were no such questions."""
    if value is None:
        return "-"
    rate, low, high = value
    return f"{100 * rate:.1f}% [{100 * low:.1f}, {100 * high:.1f}]"


def points(value: Range) -> str:
    """A difference in percentage points: '-3.1 [-7.0, +0.8]'."""
    rate, low, high = value
    return f"{100 * rate:+.1f} [{100 * low:+.1f}, {100 * high:+.1f}]"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--arms", choices=sorted(ARMS), required=True)
    parser.add_argument("--split", choices=("tuning", "test"), default="tuning")
    parser.add_argument("--answerable", type=int, default=None)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    on_test = args.split == "test"
    reason = test_refusal(
        args.split, args.arms, TEST_RESULT.exists(), _git("status", "--porcelain")
    )
    if reason:
        raise SystemExit(reason)
    if not on_test and args.answerable is None:
        raise SystemExit("--answerable is needed on the tuning contracts.")
    if on_test and (args.answerable is not None or args.out is not None):
        raise SystemExit("The test run takes every question and saves to its own file.")

    import anthropic

    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
    from contract_search.rerank import Reranker

    questions = load_questions(args.data / "benchmarks" / "cuad.json")
    test_contracts = load_test_contracts()
    tuning, held_out = split_questions(questions, test_contracts)
    labels = load_labels(LABELS)
    agreement = check(labels, questions)
    if agreement.contracts_without_labels or agreement.asked_but_labelled_empty:
        raise SystemExit(f"the labels file disagrees with the benchmark: {agreement}")

    if on_test:
        pool = held_out
        contracts = sorted({question.contracts[0] for question in pool})
        if set(contracts) - test_contracts:
            raise SystemExit("a tuning contract is among the test questions; refusing to run")
    else:
        pool = tuning
        contracts = sample_contracts(pool, args.answerable)
        if set(contracts) & test_contracts:
            raise SystemExit("a test contract was drawn; refusing to run")
    items = build_items(pool, labels, contracts)
    with_answer = sum(bool(item.marked) for item in items)
    print(
        f"{'TEST' if on_test else 'Tuning'} contracts only. {len(contracts)} contracts, {len(items)} questions: "
        f"{with_answer} with an answer, {len(items) - with_answer} without.",
        flush=True,
    )

    corpus_dir = args.data / "corpus"
    corpus = Corpus(
        corpus_dir, contracts_in(questions), chosen.CUTTING, chosen.SIZE, "keyword"
    )
    vectors = passage_vectors(
        corpus.texts, _not_saved, Path("cache") / f"{chosen.CUTTING}-{chosen.SIZE}.npz"
    )
    searcher = Searcher(corpus, EmbeddingIndex(vectors, Model().queries))
    reranker = Reranker(chosen.RERANKER)

    # Search once per question; every arm reuses the ranking.
    texts: dict[str, str] = {}
    prepared: dict[str, ContractText] = {}
    found_contract: list[str | None] = []
    rankings: list[list] = []
    for item in items:
        _, actual = split_query(item.query)
        contract = searcher.find_contract(item.query, chosen.FIND)
        first = searcher.search_inside(actual, contract, chosen.INSIDE) if contract else []
        pairs = [(actual, corpus.texts[n]) for n in first[: chosen.DEPTH]]
        final = reorder(first, reranker.scores(pairs), chosen.DEPTH)
        found_contract.append(contract)
        rankings.append([corpus.passages[n] for n in final])
        for name in {item.contract, contract} - {None}:
            if name not in texts:
                texts[name] = read_contract(corpus_dir, name)
        if item.contract not in prepared:
            prepared[item.contract] = ContractText(texts[item.contract])
    wrong_contract = sum(f != item.contract for f, item in zip(found_contract, items))
    print(
        f"Step 1 found the wrong contract for {wrong_contract} of {len(items)} questions.",
        flush=True,
    )

    client = anthropic.Anthropic(max_retries=RETRIES)
    arms = ARMS[args.arms]
    # One asker for each model and effort, shared by that model's arms.
    askers = {(model, effort): Asker(client, model, effort) for model, effort, _ in arms}

    def run_arm(arm) -> tuple[list[Reply], list[AnswerScore]]:
        model, effort, size = arm
        asker = askers[model, effort]
        replies: list[Reply] = []
        scores: list[AnswerScore] = []
        for item, contract, ranked in zip(items, found_contract, rankings):
            if contract is None:
                shown = ""
            elif size == WHOLE:
                shown = texts[contract]
            else:
                shown = excerpts(texts[contract], ranked, size)
            reply = asker.ask(shown, item.query, cache=size == WHOLE)
            answer = parse_answer(reply.text) if reply.text is not None else None
            replies.append(reply)
            # Quotes are looked up in the contract the question is really about.
            scores.append(grade(answer, prepared[item.contract], item.marked))
        return replies, scores

    with ThreadPoolExecutor(max_workers=len(arms)) as pool:
        outcomes = list(pool.map(run_arm, arms))

    results = []
    total_cost = 0.0
    graded_by_arm: dict[tuple, list[Graded]] = {}
    for arm, (replies, scores) in zip(arms, outcomes):
        model, effort, size = arm
        graded = [
            Graded(item.contract, bool(item.marked), score.outcome, score.right_place)
            for item, score in zip(items, scores)
        ]
        graded_by_arm[arm] = graded
        table = rates(graded)
        spent = sum(cost(reply.usage, model) for reply in replies)
        cold = sum(
            cost(Usage(r.usage.prompt, 0, 0, r.usage.output), model) for r in replies
        )
        quotes = sum(score.quotes for score in scores)
        located = sum(score.quotes_located for score in scores)
        name = arm_name(model, effort, size)
        total_cost += spent
        print()
        print(name)
        print(f"  correct        {percent(table.correct)}   of {table.with_answer} with an answer")
        print(f"  right place    {percent(table.right_place)}")
        print(f"  wrong refusal  {percent(table.wrong_refusal)}")
        print(f"  made up        {percent(table.made_up)}   of {table.without_answer} without")
        print(
            f"  unreadable {table.unreadable} | stop reasons "
            f"{dict(Counter(reply.stop_reason for reply in replies))} | "
            f"quotes located {located} of {quotes}"
        )
        print(
            f"  per question: {sum(r.usage.prompt for r in replies) / len(replies):,.0f} tokens read "
            f"({sum(r.usage.cache_read for r in replies) / len(replies):,.0f} from cache), "
            f"{sum(r.usage.output for r in replies) / len(replies):,.0f} written, "
            f"${spent / len(replies):.5f} as billed, ${cold / len(replies):.5f} with no cache "
            f"| arm total ${spent:.2f}"
        )
        results.append(
            {
                "arm": name,
                "model": model,
                "effort": effort,
                "size": size,
                "cost": spent,
                "cost_with_no_cache": cold,
                "rates": asdict(table),
                "questions": [
                    {
                        "query": item.query,
                        "contract": item.contract,
                        "has_answer": bool(item.marked),
                        "outcome": score.outcome,
                        "right_place": score.right_place,
                        "score": asdict(score),
                        "reply": reply.text,
                        "stop_reason": reply.stop_reason,
                        "usage": asdict(reply.usage),
                    }
                    for item, score, reply in zip(items, scores, replies)
                ],
            }
        )

    # The size-choice rule, on the main model's rows that show excerpts.
    sized = {
        size: graded_by_arm[arm]
        for arm in arms
        for model, effort, size in [arm]
        if model == MAIN_MODEL and size != WHOLE
    }
    choice = None
    if len(sized) > 1 and len({effort for model, effort, _ in arms if model == MAIN_MODEL}) == 1:
        flags = {size: correct_flags(graded)[0] for size, graded in sized.items()}
        _, question_contracts = correct_flags(next(iter(sized.values())))
        largest = max(flags)
        print()
        print(f"Correct rate against {largest:,} characters, question by question:")
        gaps = differences(flags, question_contracts)
        for size, lower in gaps.items():
            verdict = "below by more than chance" if lower[2] < 0 else "not below by more than chance"
            print(f"  {size:>6,} characters: {points(lower)} points, {verdict}")
        chosen_size = choose_size(flags, question_contracts)
        print(f"The rule picks {chosen_size:,} characters on these questions.")
        choice = {
            "largest": largest,
            "differences": {str(size): list(lower) for size, lower in gaps.items()},
            "picked": chosen_size,
        }

    # The main model against each other model, at each amount of text both saw.
    model_gaps: dict[str, dict] = {}
    for other in sorted({model for model, _, _ in arms} - {MAIN_MODEL}):
        for arm in arms:
            model, effort, size = arm
            partner = (other, effort, size)
            if model != MAIN_MODEL or partner not in graded_by_arm:
                continue
            gaps_here = gap(graded_by_arm[arm], graded_by_arm[partner])
            if not model_gaps:
                print()
                print("Main model minus the other model, question by question, in points:")
            text = "whole contract" if size == WHOLE else f"{size:,} characters"
            shown_gaps = " | ".join(
                f"{label} {points(value)}" for label, value in gaps_here.items() if value
            )
            print(f"  {other.removeprefix('claude-')}, {text}: {shown_gaps}")
            model_gaps[f"{other}|{size}"] = {
                label: list(value) for label, value in gaps_here.items() if value
            }

    # The whole contract against each amount of excerpts, model by model: what
    # the search costs in accuracy, and what it changes in refusals.
    whole_gaps: dict[str, dict] = {}
    for arm in arms:
        model, effort, size = arm
        whole = (model, effort, WHOLE)
        if size == WHOLE or whole not in graded_by_arm:
            continue
        gaps_here = gap(graded_by_arm[whole], graded_by_arm[arm])
        if not whole_gaps:
            print()
            print("Whole contract minus excerpts, question by question, in points:")
        shown_gaps = " | ".join(
            f"{label} {points(value)}" for label, value in gaps_here.items() if value
        )
        print(f"  {model.removeprefix('claude-')}, {size:,} characters: {shown_gaps}")
        whole_gaps[f"{model}|{size}"] = {
            label: list(value) for label, value in gaps_here.items() if value
        }

    new_calls = sum(asker.new_calls for asker in askers.values())
    print()
    print(
        f"All arms at list prices: ${total_cost:.2f}. New calls made in this run: {new_calls} "
        "(calls read back from the saved file cost nothing)."
    )
    if on_test:
        out = TEST_RESULT
    else:
        out = args.out or Path("cache") / f"answers_{args.arms}_{args.answerable}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    # Read before the result file is created: a new, untracked result file would
    # itself count as an uncommitted change.
    commit = _git("rev-parse", "HEAD")
    uncommitted = bool(_git("status", "--porcelain"))
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "split": args.split,
                "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "commit": commit,
                "uncommitted_changes": uncommitted,
                "arms": results,
                "contracts": contracts,
                "choice": choice,
                "main_minus_other": model_gaps,
                "whole_minus_excerpts": whole_gaps,
            },
            handle,
            ensure_ascii=False,
        )
    print(f"Saved to {out}.")


if __name__ == "__main__":
    main()

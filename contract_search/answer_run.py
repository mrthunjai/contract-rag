"""Stage 4: have a model answer questions, and grade the answers. Tuning contracts only.

    .venv/bin/python -m contract_search.answer_run --arms pilot --answerable 10

Each "arm" is one model, one effort setting and one amount of contract text.
For every question the chosen search (chosen.py) finds the contract and ranks
its passages once; each arm then sees either the first so-many characters of
that ranking or the whole contract, and its reply is graded by answers.py.

Questions: contracts are drawn at random (fixed seed) from the tuning
contracts until they hold `--answerable` questions that have an answer. Each
contract also gets as many no-answer questions as it has questions with an
answer, drawn from the original CUAD labels.

THIS SPENDS MONEY: every new call is billed to the signed-in organization.
Calls already made are read back from cache/answers/calls.jsonl for free.
The test contracts are never used here.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from contract_search import chosen
from contract_search.answers import (
    CORRECT,
    MADE_UP,
    UNREADABLE,
    WRONG_REFUSAL,
    WRONG_TEXT,
    AnswerScore,
    ContractText,
    grade,
    parse_answer,
)
from contract_search.ask import HAIKU, SONNET, Asker, Reply, cost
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
}


@dataclass(frozen=True)
class Item:
    """One question to ask: the benchmark's wording and what the lawyers marked."""

    query: str
    contract: str
    marked: tuple[tuple[int, int], ...]  # empty when the contract has no such clause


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--arms", choices=sorted(ARMS), required=True)
    parser.add_argument("--answerable", type=int, required=True)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    import anthropic

    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
    from contract_search.rerank import Reranker

    questions = load_questions(args.data / "benchmarks" / "cuad.json")
    tuning, _ = split_questions(questions, load_test_contracts())
    labels = load_labels(LABELS)
    agreement = check(labels, questions)
    if agreement.contracts_without_labels or agreement.asked_but_labelled_empty:
        raise SystemExit(f"the labels file disagrees with the benchmark: {agreement}")

    contracts = sample_contracts(tuning, args.answerable)
    items = build_items(tuning, labels, contracts)
    with_answer = sum(bool(item.marked) for item in items)
    print(
        f"Tuning contracts only. {len(contracts)} contracts, {len(items)} questions: "
        f"{with_answer} with an answer, {len(items) - with_answer} without."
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
    print(f"Step 1 found the wrong contract for {wrong_contract} of {len(items)} questions.")

    client = anthropic.Anthropic()
    results = []
    total_cost = 0.0
    total_new = 0
    for model, effort, size in ARMS[args.arms]:
        asker = Asker(client, model, effort)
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

        outcomes = Counter(score.outcome for score in scores)
        answered = [s for s, item in zip(scores, items) if item.marked]
        unanswered = [s for s, item in zip(scores, items) if not item.marked]
        spent = sum(cost(reply.usage, model) for reply in replies)
        quotes = sum(score.quotes for score in scores)
        located = sum(score.quotes_located for score in scores)
        name = arm_name(model, effort, size)
        total_cost += spent
        total_new += asker.new_calls
        print()
        print(name)
        print(
            f"  with an answer ({len(answered)}): "
            f"correct {sum(s.outcome == CORRECT for s in answered)}, "
            f"wrong text {sum(s.outcome == WRONG_TEXT for s in answered)}, "
            f"wrong refusal {sum(s.outcome == WRONG_REFUSAL for s in answered)} "
            f"| right place {sum(s.right_place for s in answered)}"
        )
        print(
            f"  without an answer ({len(unanswered)}): "
            f"made up {sum(s.outcome == MADE_UP for s in unanswered)}"
        )
        print(
            f"  unreadable {outcomes[UNREADABLE]} | stop reasons "
            f"{dict(Counter(reply.stop_reason for reply in replies))} | "
            f"quotes located {located} of {quotes}"
        )
        print(
            f"  per question: {sum(r.usage.prompt for r in replies) / len(replies):,.0f} tokens read "
            f"({sum(r.usage.cache_read for r in replies) / len(replies):,.0f} from cache), "
            f"{sum(r.usage.output for r in replies) / len(replies):,.0f} written, "
            f"${spent / len(replies):.5f} | arm total ${spent:.3f} | new calls {asker.new_calls}"
        )
        results.append(
            {
                "arm": name,
                "model": model,
                "effort": effort,
                "size": size,
                "cost": spent,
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

    print()
    print(
        f"All arms at list prices: ${total_cost:.3f}. New calls made in this run: {total_new} "
        "(calls read back from the saved file cost nothing)."
    )
    out = args.out or Path("cache") / f"answers_{args.arms}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"arms": results, "contracts": contracts}, handle, ensure_ascii=False)
    print(f"Saved to {out}.")


if __name__ == "__main__":
    main()

"""Stage 4: was the answer in the text the model was shown?

    .venv/bin/python -m contract_search.answer_shown

Reads a saved answer run (the test run unless --result says otherwise) and
repeats the search for each question that has an answer. The questions are
split in two: those where the excerpts held at least half of the marked text
(the stage 3 "hit"), and those where the search dropped it. Each model's
outcomes are then counted in each group, for the excerpts and for the whole
contract.

This separates two ways of losing an answer: the search dropped the text, or
the model had the text and still got it wrong.

No model is asked anything. As a check that the excerpts rebuilt here are the
ones the model saw, every rebuilt prompt is looked up among the saved calls.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from contract_search import chosen
from contract_search.answers import CORRECT, UNREADABLE, WRONG_REFUSAL, WRONG_TEXT
from contract_search.ask import CALLS_FILE, call_key
from contract_search.choose import Searcher, _not_saved
from contract_search.compare import Corpus
from contract_search.data import load_questions, read_contract
from contract_search.inspect_data import split_query
from contract_search.prompt import WHOLE, excerpts
from contract_search.rerank import reorder
from contract_search.scoring import score_question
from contract_search.split import contracts_in, load_test_contracts, split_questions

OUTCOMES = (CORRECT, WRONG_TEXT, WRONG_REFUSAL, UNREADABLE)


def by_shown(shown: Sequence[bool], outcomes: Sequence[str]) -> dict[bool, Counter]:
    """Outcome counts for the questions whose answer was shown, and for the rest."""
    if len(shown) != len(outcomes):
        raise ValueError("need one outcome for each question")
    table = {True: Counter(), False: Counter()}
    for was_shown, outcome in zip(shown, outcomes):
        table[was_shown][outcome] += 1
    return table


def row(label: str, counts: Counter) -> str:
    total = sum(counts.values())
    cells = "".join(
        f"{counts[outcome]:>6} ({100 * counts[outcome] / total:4.1f}%)" if total else f"{'-':>14}"
        for outcome in OUTCOMES
    )
    return f"  {label:<40}{total:>6}{cells}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--result", type=Path, default=Path("results/answers_test.json"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
    from contract_search.rerank import Reranker

    with open(args.result, encoding="utf-8") as handle:
        result = json.load(handle)
    arms = {(arm["model"], arm["size"]): arm for arm in result["arms"]}

    questions = load_questions(args.data / "benchmarks" / "cuad.json")
    tuning, held_out = split_questions(questions, load_test_contracts())
    pool = held_out if result["split"] == "test" else tuning
    by_query = {question.query: question for question in pool}

    first_arm = result["arms"][0]["questions"]
    places = [n for n, asked in enumerate(first_arm) if asked["has_answer"]]
    asked = [by_query[first_arm[n]["query"]] for n in places]
    print(
        f"{args.result}: {result['split']} contracts, {len(asked)} questions with an answer.",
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

    # The same search answer_run made for these questions.
    found: list[str | None] = []
    rankings: list[list] = []
    for question in asked:
        _, actual = split_query(question.query)
        contract = searcher.find_contract(question.query, chosen.FIND)
        first = searcher.search_inside(actual, contract, chosen.INSIDE) if contract else []
        pairs = [(actual, corpus.texts[n]) for n in first[: chosen.DEPTH]]
        final = reorder(first, reranker.scores(pairs), chosen.DEPTH)
        found.append(contract)
        rankings.append([corpus.passages[n] for n in final])

    saved: set[str] | None = None
    if CALLS_FILE.exists():
        with open(CALLS_FILE, encoding="utf-8") as handle:
            saved = {json.loads(line)["key"] for line in handle if line.strip()}
    texts: dict[str, str] = {}

    for (model, size), arm in arms.items():
        if size == WHOLE:
            continue
        scores = [
            score_question(question, ranked, size) for question, ranked in zip(asked, rankings)
        ]
        shown = [score.hit for score in scores]
        print()
        print(f"{model.removeprefix('claude-')} | {size:,} characters")
        print(
            f"  The excerpts held at least half of the marked text for {sum(shown)} of "
            f"{len(shown)} questions ({100 * sum(shown) / len(shown):.1f}%); on average "
            f"{100 * sum(score.recall for score in scores) / len(scores):.1f}% of the marked text."
        )
        if saved is not None:
            missing = 0
            for question, contract, ranked in zip(asked, found, rankings):
                if contract is None:
                    continue
                if contract not in texts:
                    texts[contract] = read_contract(corpus_dir, contract)
                prompt_text = excerpts(texts[contract], ranked, size)
                missing += call_key(model, arm["effort"], prompt_text, question.query) not in saved
            print(
                f"  Check: {len(asked) - missing} of {len(asked)} rebuilt prompts are among "
                "the saved calls."
            )
        header = "".join(f"{outcome:>14}" for outcome in OUTCOMES)
        print(f"  {'':<40}{'asked':>6}{header}")
        rows = [("excerpts", arm)]
        if (model, WHOLE) in arms:
            rows.append(("whole contract", arms[model, WHOLE]))
        for was_shown, group in ((True, "answer in the excerpts"), (False, "answer dropped")):
            for label, source in rows:
                outcomes = [source["questions"][n]["outcome"] for n in places]
                print(row(f"{group}, {label}", by_shown(shown, outcomes)[was_shown]))


if __name__ == "__main__":
    main()

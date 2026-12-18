"""Ask one question from the command line and see what the search returns.

    python3 -m contract_search.search "Which law governs the reseller agreement between i3 and Bravatek?"
    .venv/bin/python -m contract_search.search --full "the same question"

Without --full this is keyword search only. It needs nothing installed and no
model, so it is the quickest way to see a result, and it is the weakest of the
four methods measured (the first row of the search table). With --full it is
the chosen setup, the one the MCP server uses: keyword search finds the
contract, embedding search ranks its passages and a reranker re-orders the
best of them. That needs the packages and the one-time preparation in the
README.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from contract_search import chosen
from contract_search.scoring import BUDGET
from contract_search.own import FOLDER, OwnContracts
from contract_search.tools import (
    COLLECTIONS,
    SEARCH_MAX,
    SEARCH_MIN,
    Library,
    Problem,
    Search,
    own_searcher,
)

ROOT = Path(__file__).resolve().parent.parent


class KeepsTheOrder:
    """Stands where the reranker would: every passage gets the same score, so nothing moves."""

    def scores(self, pairs):
        return [0.0] * len(pairs)


def keyword_search(library: Library, data_dir: Path) -> Search:
    """The tool's search with keyword search doing every step and no reranker."""
    from contract_search.choose import Searcher
    from contract_search.compare import Corpus
    from contract_search.data import load_questions
    from contract_search.split import contracts_in

    contracts = contracts_in(load_questions(data_dir / "benchmarks" / "cuad.json"))
    corpus = Corpus(data_dir / "corpus", contracts, chosen.CUTTING, chosen.SIZE, "keyword")
    own = library.own
    make_own = None if own is None else (lambda ids: own_searcher(own.folder, ids))
    # The keyword index is given in the embedding index's place; the two are used the same way.
    return Search(library, Searcher(corpus, corpus.index), KeepsTheOrder(), make_own)


def shown(result: dict) -> list[str]:
    """A search result as lines of text for a person."""
    lines = [
        f"Collection: {'your own contracts' if result['collection'] == 'own' else 'the benchmark'}",
        f"Contract: {result['contract']}",
        f"  opens:  {result['contract_opening'][:110]}",
    ]
    for other in result["other_contracts"]:
        lines.append(f"Next best: {other['contract']}")
    kept = sum(excerpt["end"] - excerpt["start"] for excerpt in result["excerpts"])
    lines.append(
        f"{len(result['excerpts'])} excerpts, {kept:,} of the contract's "
        f"{result['contract_characters']:,} characters:"
    )
    for excerpt in result["excerpts"]:
        lines.append("")
        where = f"characters {excerpt['start']:,} to {excerpt['end']:,}"
        if "pages" in excerpt:
            first, last = excerpt["pages"]
            where += f", page {first}" if first == last else f", pages {first} to {last}"
        lines.append(f"[{where}]")
        lines.append(" ".join(excerpt["text"].split()))
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("question")
    parser.add_argument("--contract", help="an id, or words that name the contract")
    parser.add_argument("--characters", type=int, default=BUDGET, help="how much text to return")
    parser.add_argument("--full", action="store_true", help="use the chosen setup (needs the models)")
    parser.add_argument(
        "--collection",
        choices=COLLECTIONS,
        help="your own contracts or the benchmark (default: your own, once any are added)",
    )
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    if not SEARCH_MIN <= args.characters <= SEARCH_MAX:
        raise SystemExit(f"--characters must be from {SEARCH_MIN} to {SEARCH_MAX}.")
    if not (args.data / "benchmarks" / "cuad.json").exists():
        raise SystemExit(f"No data under {args.data}. See 'Get the data' in the README.")

    from contract_search.data import load_questions
    from contract_search.split import contracts_in

    contracts = contracts_in(load_questions(args.data / "benchmarks" / "cuad.json"))
    library = Library(
        args.data / "corpus", contracts, ROOT / "out" / "tracked_changes", OwnContracts(ROOT / FOLDER)
    )
    if args.full:
        from contract_search.prepare import missing, packages_missing
        from contract_search.tools import load_search

        if reason := packages_missing():
            raise SystemExit(reason)
        if lacking := missing(ROOT):
            raise SystemExit(
                "Not prepared yet: " + "; ".join(lacking) + ". Run "
                ".venv/bin/python -m contract_search.prepare"
            )
        search = load_search(library, args.data, ROOT / "models", ROOT / "cache")
    else:
        search = keyword_search(library, args.data)
    try:
        result = search.search(args.question, args.contract, args.characters, args.collection)
    except Problem as problem:
        raise SystemExit(str(problem)) from problem
    print("Chosen setup." if args.full else "Keyword search only (the weakest method measured).")
    print("\n".join(shown(result)))


if __name__ == "__main__":
    main()

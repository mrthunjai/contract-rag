"""What the four MCP tools do, with no MCP in it.

docs/mcp_tools.md describes the tools. This file is the work behind them, as
plain Python that takes ordinary values and returns dictionaries, so it can be
tested without a server or a client. contract_search/mcp_server.py wraps it.

A contract is named by its id, which is its path under the corpus folder, for
example "cuad/GOCALLINC_03_30_2000-EX-10.7-Promotion Agreement.txt". A contract
a person added themselves has an id starting "mine/" (contract_search/own.py).
Places are character positions counted from 0, and every range is [start, end).

Only `Search.search` may work out which contract is meant. Everything else
takes the exact id and refuses anything else.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from contract_search import chosen
from contract_search.answers import MIN_QUOTE, ContractText
from contract_search.data import read_contract
from contract_search.own import PREFIX, OwnContracts
from contract_search.rerank import reorder
from contract_search.runner_up import contracts_in_order
from contract_search.scoring import keep_within_budget
from contract_search.tracked_change import paragraphs, write_docx

# Limits on what one call may ask for.
SEARCH_MIN = 500
SEARCH_MAX = 12_000
STRETCH_MAX = 20_000

# Characters of a contract's start shown with every search result.
OPENING = 200

# How many of the next-best contracts a search names when it picked the contract
# itself. On the tuning questions, every time the first pick was wrong the right
# contract was the second (25 of 25, contract_search/runner_up.py); two leaves
# room for an agreement the collection holds three times.
RUNNERS_UP = 2

# The two collections a search can look in.
OWN = "own"
BENCHMARK = "benchmark"
COLLECTIONS = (OWN, BENCHMARK)


class Problem(ValueError):
    """A call that cannot be carried out. The message is written for the assistant to read."""


def citation(contract: str, start: int, end: int, pages: tuple[int, int] | None = None) -> str:
    """One line that says where a stretch of text is, with its pages if it came from a PDF."""
    line = f"{contract}, characters {start} to {end}"
    if pages is None:
        return line
    first, last = pages
    return f"{line}, page {first}" if first == last else f"{line}, pages {first} to {last}"


class Library:
    """The contracts by id, and the three tools that need nothing but their text."""

    def __init__(
        self,
        corpus_dir: Path,
        contracts: Sequence[str],
        out_dir: Path,
        own: OwnContracts | None = None,
    ) -> None:
        """`own` is the person's own contracts; None means there is no such collection."""
        self._corpus_dir = corpus_dir
        self._known = frozenset(contracts)
        self._out_dir = out_dir
        self.own = own
        self._texts: dict[str, str] = {}

    def __contains__(self, contract: str) -> bool:
        return contract in self._known or self.is_own(contract)

    def is_own(self, contract: str) -> bool:
        return self.own is not None and contract.startswith(PREFIX) and contract in self.own

    def text(self, contract: str) -> str:
        """One contract's text. A Problem if there is no contract with that id."""
        if self.is_own(contract):
            # Not kept in memory: an added contract can be removed and its id reused.
            return read_contract(self.own.folder, contract)
        if contract not in self._known:
            raise Problem(
                f"No contract has the id {contract!r}. Use this server's search tool with "
                "words that name the contract; its result gives the exact id."
            )
        if contract not in self._texts:
            self._texts[contract] = read_contract(self._corpus_dir, contract)
        return self._texts[contract]

    def pages(self, contract: str, start: int, end: int) -> tuple[int, int] | None:
        """The first and last page of a stretch, for a contract added from a PDF; else None."""
        if not self.is_own(contract):
            return None
        first = self.own.page_of(contract, start)
        if first is None:
            return None
        return first, self.own.page_of(contract, max(start, end - 1))

    def with_pages(self, result: dict, contract: str, start: int, end: int) -> dict:
        if (pages := self.pages(contract, start, end)) is not None:
            result["pages"] = list(pages)
        return result

    def _stretch(self, contract: str, start: int, end: int) -> tuple[str, int]:
        """The contract's text and the end actually used, after checking the range."""
        text = self.text(contract)
        if start < 0 or start >= len(text):
            raise Problem(
                f"start is {start}, but this contract has {len(text)} characters "
                f"(positions 0 to {len(text) - 1})."
            )
        if end <= start:
            raise Problem(f"end ({end}) must be greater than start ({start}).")
        if end - start > STRETCH_MAX:
            raise Problem(
                f"That is {end - start} characters. One call returns at most "
                f"{STRETCH_MAX}; ask for a shorter stretch."
            )
        return text, min(end, len(text))

    def add_contract(self, path: str, name: str | None = None) -> dict:
        """Read a file on this machine and add it to the person's own contracts."""
        from contract_search.readers import Unreadable

        if self.own is None:
            raise Problem("Contracts cannot be added to this server.")
        try:
            return self.own.add(Path(path), name)
        except Unreadable as error:
            raise Problem(str(error)) from error

    def read_section(self, contract: str, start: int, end: int) -> dict:
        text, end = self._stretch(contract, start, end)
        return self.with_pages(
            {
                "contract": contract,
                "start": start,
                "end": end,
                "text": text[start:end],
                "contract_characters": len(text),
            },
            contract,
            start,
            end,
        )

    def get_citation(self, contract: str, quote: str) -> dict:
        """Where a quote is in a contract, by the stage 4 rule (docs/answer_rule.md)."""
        text = self.text(contract)
        if len(" ".join(quote.split())) < MIN_QUOTE:
            raise Problem(
                f"The quote must be at least {MIN_QUOTE} characters. A shorter one "
                "could match almost anywhere."
            )
        places = ContractText(text).places(quote)
        if not places:
            return {"found": False, "occurrences": 0}
        start, end = places[0]
        return self.with_pages(
            {
                "found": True,
                "occurrences": len(places),
                "start": start,
                "end": end,
                "text": text[start:end],
                "citation": citation(contract, start, end, self.pages(contract, start, end)),
            },
            contract,
            start,
            end,
        )

    def clause_as_tracked_change(
        self, contract: str, start: int, end: int, when: datetime | None = None
    ) -> dict:
        """Write the Word file and say where it is."""
        text, end = self._stretch(contract, start, end)
        clause = text[start:end]
        if not paragraphs(clause):
            raise Problem("That stretch of the contract is only white space.")
        name = Path(contract).stem
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
        path = (self._out_dir / f"{safe}_{start}-{end}.docx").resolve()
        cited = citation(contract, start, end, self.pages(contract, start, end))
        write_docx(
            path,
            source=f"Clause from {name}",
            clause=clause,
            citation=f"Source: {cited}",
            when=when or datetime.now(timezone.utc),
        )
        return {
            "path": str(path),
            "uri": path.as_uri(),
            "citation": cited,
            "characters": end - start,
        }


class Search:
    """The search chosen in stage 3 (contract_search/chosen.py), for one question at a time.

    Two collections: the benchmark's contracts, searched by `searcher`, and the
    person's own, searched by a searcher `make_own` builds over them. That one is
    built again whenever a contract is added, which takes a second or two.
    """

    def __init__(
        self,
        library: Library,
        searcher,
        reranker,
        make_own: Callable[[list[str]], object] | None = None,
    ) -> None:
        """`searcher` is a choose.Searcher; `reranker` has .scores(pairs).

        `make_own(ids)` returns a choose.Searcher over those own contracts.
        """
        self._library = library
        self._searcher = searcher
        self._reranker = reranker
        self._make_own = make_own
        self._own: tuple[str, object] | None = None
        # The indexes remember questions as they go, so one search at a time.
        self._lock = threading.Lock()

    def _own_searcher(self):
        own = self._library.own
        version = own.version()
        if self._own is None or self._own[0] != version:
            self._own = (version, self._make_own(own.ids()))
        return self._own[1]

    def _collection(self, named: str, collection: str | None) -> str:
        """Which collection to look in. Yours, once you have added any, unless told otherwise."""
        if collection is not None and collection not in COLLECTIONS:
            raise Problem(f"collection must be {OWN!r} or {BENCHMARK!r}.")
        has_own = self._library.own is not None and bool(self._library.own.ids())
        if named in self._library:
            given = OWN if self._library.is_own(named) else BENCHMARK
            if collection is not None and collection != given:
                raise Problem(f"{named!r} is in the {given} collection, not the {collection} one.")
            return given
        chosen_collection = collection or (OWN if has_own else BENCHMARK)
        if chosen_collection == OWN:
            if not has_own:
                raise Problem(
                    "No contracts of your own have been added yet. Add one with this "
                    "server's tool for adding a contract, or search the benchmark collection."
                )
            if self._make_own is None:
                raise Problem("This search cannot look in your own contracts.")
        return chosen_collection

    def _contract(self, question: str, named: str, searcher) -> tuple[str, list[str]]:
        """Which contract to search, and the next-best ones. The only place a contract is guessed."""
        if named in self._library:
            return named, []
        if named.endswith(".txt"):
            # It looks like an id and is not one. Refuse rather than guess.
            raise Problem(
                f"No contract has the id {named!r}. To find a contract, put words that "
                "name it (the parties and the kind of agreement) in `contract` instead."
            )
        # The contract's name alone when there is one (chosen.FIND_WITH,
        # 18 December): the question's own wording is shared by many contracts
        # and can outweigh the name. With no name, the question is all there is.
        whole = named if named else question
        # The first contract in this order is the one stage 3's step 1 picks.
        order = contracts_in_order(
            searcher.indexes[chosen.FIND],
            searcher.corpus.passages,
            whole,
            1 + RUNNERS_UP,
        )
        if not order:
            raise Problem("No contract shares a word with that question. Try other words.")
        return order[0], order[1:]

    def _opening(self, contract: str) -> str:
        return " ".join(self._library.text(contract)[:OPENING].split())

    def search(
        self,
        question: str,
        contract: str | None = None,
        max_characters: int = SEARCH_MAX,
        collection: str | None = None,
    ) -> dict:
        question = question.strip()
        if not question:
            raise Problem("The question is empty.")
        if not SEARCH_MIN <= max_characters <= SEARCH_MAX:
            raise Problem(f"max_characters must be from {SEARCH_MIN} to {SEARCH_MAX}.")
        named = (contract or "").strip()
        with self._lock:
            where = self._collection(named, collection)
            searcher = self._own_searcher() if where == OWN else self._searcher
            found, others = self._contract(question, named, searcher)
            corpus = searcher.corpus
            first = searcher.search_inside(question, found, chosen.INSIDE)
            reads = chosen.depth_for(len(self._library.text(found)))
            pairs = [(question, corpus.texts[number]) for number in first[:reads]]
            final = reorder(first, self._reranker.scores(pairs), reads)
        ranked = [corpus.passages[number] for number in final]
        # The stage 3 rule: passages in ranked order until the allowance is used.
        kept = keep_within_budget(ranked, max_characters).get(found, []) if ranked else []
        text = self._library.text(found)
        return {
            "collection": where,
            "contract": found,
            "contract_opening": self._opening(found),
            "contract_characters": len(text),
            "other_contracts": [
                {"contract": other, "contract_opening": self._opening(other)} for other in others
            ],
            "excerpts": [
                self._library.with_pages(
                    {"start": start, "end": end, "text": text[start:end]}, found, start, end
                )
                for start, end in kept
            ],
        }


def own_searcher(folder: Path, ids: list[str], model=None):
    """The chosen search's two-step searcher over a person's own contracts.

    With `model` None, keyword search stands in for embedding search (the
    command-line search without --full). The passage vectors are kept in the
    folder and remade only when the passages change.
    """
    from contract_search.choose import Searcher
    from contract_search.compare import Corpus

    corpus = Corpus(folder, ids, chosen.CUTTING, chosen.SIZE, "keyword")
    if model is None:
        return Searcher(corpus, corpus.index)
    from contract_search.embedding import EmbeddingIndex, passage_vectors

    vectors = passage_vectors(corpus.texts, model.passages, folder / "vectors.npz")
    return Searcher(corpus, EmbeddingIndex(vectors, model.queries))


def load_search(library: Library, data_dir: Path, models_dir: Path, cache_dir: Path) -> Search:
    """Build the chosen search over every contract. Takes a while: two models are loaded."""
    from contract_search.choose import Searcher, _not_saved
    from contract_search.compare import Corpus
    from contract_search.data import load_questions
    from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
    from contract_search.rerank import Reranker
    from contract_search.split import contracts_in

    contracts = contracts_in(load_questions(data_dir / "benchmarks" / "cuad.json"))
    corpus = Corpus(data_dir / "corpus", contracts, chosen.CUTTING, chosen.SIZE, "keyword")
    vectors = passage_vectors(
        corpus.texts, _not_saved, cache_dir / f"{chosen.CUTTING}-{chosen.SIZE}.npz"
    )
    model = Model(models_dir)
    searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries))
    own = library.own
    make_own = None if own is None else (lambda ids: own_searcher(own.folder, ids, model))
    return Search(library, searcher, Reranker(chosen.RERANKER, models_dir), make_own)

"""What the four MCP tools do, with no MCP in it.

docs/mcp_tools.md describes the tools. This file is the work behind them, as
plain Python that takes ordinary values and returns dictionaries, so it can be
tested without a server or a client. contract_search/mcp_server.py wraps it.

A contract is named by its id, which is its path under the corpus folder, for
example "cuad/GOCALLINC_03_30_2000-EX-10.7-Promotion Agreement.txt". Places
are character positions counted from 0, and every range is [start, end).

Only `Search.search` may work out which contract is meant. Everything else
takes the exact id and refuses anything else.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from contract_search import chosen
from contract_search.answers import MIN_QUOTE, ContractText
from contract_search.data import read_contract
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


class Problem(ValueError):
    """A call that cannot be carried out. The message is written for the assistant to read."""


def citation(contract: str, start: int, end: int) -> str:
    """One line that says where a stretch of text is."""
    return f"{contract}, characters {start} to {end}"


class Library:
    """The contracts by id, and the three tools that need nothing but their text."""

    def __init__(self, corpus_dir: Path, contracts: Sequence[str], out_dir: Path) -> None:
        self._corpus_dir = corpus_dir
        self._known = frozenset(contracts)
        self._out_dir = out_dir
        self._texts: dict[str, str] = {}

    def __contains__(self, contract: str) -> bool:
        return contract in self._known

    def text(self, contract: str) -> str:
        """One contract's text. A Problem if there is no contract with that id."""
        if contract not in self._known:
            raise Problem(
                f"No contract has the id {contract!r}. Use this server's search tool with "
                "words that name the contract; its result gives the exact id."
            )
        if contract not in self._texts:
            self._texts[contract] = read_contract(self._corpus_dir, contract)
        return self._texts[contract]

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

    def read_section(self, contract: str, start: int, end: int) -> dict:
        text, end = self._stretch(contract, start, end)
        return {
            "contract": contract,
            "start": start,
            "end": end,
            "text": text[start:end],
            "contract_characters": len(text),
        }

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
        return {
            "found": True,
            "occurrences": len(places),
            "start": start,
            "end": end,
            "text": text[start:end],
            "citation": citation(contract, start, end),
        }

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
        cited = citation(contract, start, end)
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
    """The search chosen in stage 3 (contract_search/chosen.py), for one question at a time."""

    def __init__(self, library: Library, searcher, reranker) -> None:
        """`searcher` is a choose.Searcher; `reranker` has .scores(pairs)."""
        self._library = library
        self._searcher = searcher
        self._reranker = reranker
        # The indexes remember questions as they go, so one search at a time.
        self._lock = threading.Lock()

    def _contract(self, question: str, named: str) -> tuple[str, list[str]]:
        """Which contract to search, and the next-best ones. The only place a contract is guessed."""
        if named in self._library:
            return named, []
        if named.endswith(".txt"):
            # It looks like an id and is not one. Refuse rather than guess.
            raise Problem(
                f"No contract has the id {named!r}. To find a contract, put words that "
                "name it (the parties and the kind of agreement) in `contract` instead."
            )
        # Stage 3 measured this step on the benchmark's wording, "Consider the
        # <contract>; <question>", so the same wording is built here.
        whole = f"Consider the {named}; {question}" if named else question
        # The first contract in this order is the one stage 3's step 1 picks.
        order = contracts_in_order(
            self._searcher.indexes[chosen.FIND],
            self._searcher.corpus.passages,
            whole,
            1 + RUNNERS_UP,
        )
        if not order:
            raise Problem("No contract shares a word with that question. Try other words.")
        return order[0], order[1:]

    def _opening(self, contract: str) -> str:
        return " ".join(self._library.text(contract)[:OPENING].split())

    def search(self, question: str, contract: str | None = None, max_characters: int = SEARCH_MAX) -> dict:
        question = question.strip()
        if not question:
            raise Problem("The question is empty.")
        if not SEARCH_MIN <= max_characters <= SEARCH_MAX:
            raise Problem(f"max_characters must be from {SEARCH_MIN} to {SEARCH_MAX}.")
        with self._lock:
            found, others = self._contract(question, (contract or "").strip())
            corpus = self._searcher.corpus
            first = self._searcher.search_inside(question, found, chosen.INSIDE)
            pairs = [(question, corpus.texts[number]) for number in first[: chosen.DEPTH]]
            final = reorder(first, self._reranker.scores(pairs), chosen.DEPTH)
        ranked = [corpus.passages[number] for number in final]
        # The stage 3 rule: passages in ranked order until the allowance is used.
        kept = keep_within_budget(ranked, max_characters).get(found, []) if ranked else []
        text = self._library.text(found)
        return {
            "contract": found,
            "contract_opening": self._opening(found),
            "contract_characters": len(text),
            "other_contracts": [
                {"contract": other, "contract_opening": self._opening(other)} for other in others
            ],
            "excerpts": [
                {"start": start, "end": end, "text": text[start:end]} for start, end in kept
            ],
        }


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
    searcher = Searcher(corpus, EmbeddingIndex(vectors, Model(models_dir).queries))
    return Search(library, searcher, Reranker(chosen.RERANKER, models_dir))

"""The MCP server: five tools over the contracts.

    .venv/bin/python -m contract_search.mcp_server

An MCP client (Claude Code, Claude Desktop, or contract_search/mcp_ask.py)
starts this program and talks to it over its standard input and output. The
tools are described in docs/mcp_tools.md; the work behind them is in
contract_search/tools.py. This file only says how each tool looks to the
assistant: its name, its description, its inputs and what it returns.

Nothing may be printed to standard output here: that channel carries the
protocol. Messages for a person go to standard error.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal, NotRequired, TypedDict

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ResourceLink, TextContent, ToolAnnotations
from pydantic import Field

from contract_search.answers import MIN_QUOTE
from contract_search.own import FOLDER, PREFIX, OwnContracts
from contract_search.query_log import QueryLog
from contract_search.tools import (
    SEARCH_MAX,
    SEARCH_MIN,
    STRETCH_MAX,
    Library,
    Problem,
    Search,
)

ROOT = Path(__file__).resolve().parent.parent
NAME = "contract-search"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# The wording the assistant reads. docs/mcp_tasks.md: fixed before the first
# run of the tasks; a later change is logged and both results are kept. Changed
# since on 17 December 2026, and on 18 December 2026 for your own contracts
# (docs/log.md).
#
# No tool is named here by its bare name. A client may show the tools under
# longer names (Claude Code shows mcp__contract-search__read_section), and a
# model that copies a bare name from this wording calls a tool that is not there.
INSTRUCTIONS = (
    "Search and quote contracts in two collections: the person's own contracts, which "
    "they add from PDF, Word or text files on this machine (ids start with \"mine/\"), "
    "and a benchmark of 462 public commercial contracts (the CUAD collection of filings "
    "with the US Securities and Exchange Commission). A contract is named by its id, "
    "which a search returns. Places in a contract are character positions counted "
    "from 0; for a contract added from a PDF, results also give page numbers."
)

SEARCH = (
    "Find the parts of one contract most likely to answer a question. Use this first "
    "for any question about what a contract says, and to get a contract's id. Returns "
    "the id of the contract searched, its opening words (check they are the contract "
    "you meant), and excerpts with their character positions. When the contract was "
    "picked from a description, the next-best contracts are listed too: the collection "
    "holds some agreements more than once, for example an unsigned form and the signed "
    "agreement, so if the request could mean one of those, say so or search it by its "
    "id. The excerpts are the best-matching passages, not the whole contract: if they "
    "do not hold the answer, the contract may still have it, and this server's tool "
    "for reading part of a contract can read further. Once the person has added "
    "contracts of their own, the search looks only in those unless collection is "
    "\"benchmark\"; the result says which collection was searched."
)
READ = (
    "Return a stretch of one contract in full, by character positions. Use it to read "
    "around an excerpt, or to look in a part of the contract the search did not return."
)
CITE = (
    "Check that a quote is word for word in a contract, and get where it is. Runs of "
    "white space count as one space; nothing else may differ. Returns found true with "
    "the positions and a one-line citation, or found false when the contract does not "
    "contain those exact words."
)
TRACK = (
    "Write a Word file (.docx) in which a stretch of a contract appears as a tracked "
    "insertion, followed by its citation, so a reader can accept or reject it in Word. "
    "Use only when asked for a Word file or a tracked change. Writes one file on this "
    "machine and returns its path."
)
ADD = (
    "Add a contract of the person's own from a file on this machine: a PDF with "
    "selectable text, a Word file (.docx) or a plain-text file (.txt). Use only when the "
    "person asks to add or search a file of theirs. A scanned PDF (pictures of pages) is "
    "refused with the reason. Returns the contract's new id; searches then look in the "
    "person's own contracts. Adding the same file again returns the id it already has."
)

ContractId = Annotated[
    str,
    Field(
        description="The contract's id exactly as a search returned it, for "
        'example "cuad/GOCALLINC_03_30_2000-EX-10.7-Promotion Agreement.txt".'
    ),
]
Start = Annotated[int, Field(ge=0, description="Position of the first character wanted.")]
End = Annotated[
    int,
    Field(
        ge=1,
        description=f"Position one past the last character wanted. At most {STRETCH_MAX:,} "
        "after start.",
    ),
]


Pages = Annotated[
    list[int],
    Field(description="First and last page of the stretch; only for a contract added from a PDF."),
]


class Excerpt(TypedDict):
    start: int
    end: int
    text: str
    pages: NotRequired[Pages]


class OtherContract(TypedDict):
    contract: str
    contract_opening: str


class SearchResult(TypedDict):
    collection: Annotated[
        str, Field(description='Which collection was searched: "own" or "benchmark".')
    ]
    contract: Annotated[str, Field(description="The id of the contract that was searched.")]
    contract_opening: Annotated[str, Field(description="The contract's first words.")]
    contract_characters: Annotated[int, Field(description="The contract's length.")]
    other_contracts: Annotated[
        list[OtherContract],
        Field(
            description="The next-best contracts for the description, best first, with "
            "their first words. They were not searched. Empty when the contract was "
            "given by id."
        ),
    ]
    excerpts: Annotated[
        list[Excerpt], Field(description="Passages in contract order, with their positions.")
    ]


class Section(TypedDict):
    contract: str
    start: int
    end: Annotated[int, Field(description="Cut back to the contract's length if it ran past.")]
    text: str
    contract_characters: int
    pages: NotRequired[Pages]


class Citation(TypedDict):
    found: bool
    occurrences: Annotated[int, Field(description="How many places match; the first is given.")]
    start: NotRequired[int]
    end: NotRequired[int]
    text: NotRequired[Annotated[str, Field(description="The words exactly as the contract has them.")]]
    citation: NotRequired[str]
    pages: NotRequired[Pages]


class AddedContract(TypedDict):
    contract: Annotated[str, Field(description='The new id, starting "mine/".')]
    already_added: Annotated[bool, Field(description="True if this file had been added before.")]
    kind: Annotated[str, Field(description='"pdf", "docx" or "txt".')]
    pages: Annotated[int | None, Field(description="Pages in a PDF; null for Word and text files.")]
    contract_characters: int
    contract_opening: Annotated[str, Field(description="The contract's first words.")]


class TrackedChange(TypedDict):
    path: str
    uri: str
    citation: str
    characters: int


def _reported(tool: Callable) -> Callable:
    """Turn a Problem into the error the assistant is shown, so it can try again."""

    @functools.wraps(tool)
    def run(*args, **kwargs):
        try:
            return tool(*args, **kwargs)
        except Problem as problem:
            raise ToolError(str(problem)) from problem

    return run


def _private(tool: str, inputs: dict) -> dict:
    """The inputs as the query log may keep them: never a file name or an own contract's id."""
    if tool == "add_contract":
        return {}
    return {
        key: f"{PREFIX}(your contract)" if isinstance(value, str) and value.startswith(PREFIX) else value
        for key, value in inputs.items()
    }


def build(
    library: Library, get_search: Callable[[], Search], log: QueryLog | None = None
) -> MCPServer:
    """The server. `get_search` is called when a search is first needed.

    Every call is noted in `log` (contract_search/query_log.py); without one,
    nothing is written.
    """
    log = log or QueryLog(None)

    def around(tool: str, inputs: dict, call: Callable[[], dict]) -> dict:
        """Note the call in the log, with anything that could name a file of the person's taken out."""
        return log.around(tool, _private(tool, inputs), call)

    server = MCPServer(NAME, instructions=INSTRUCTIONS, log_level="WARNING")
    reads = ToolAnnotations(
        read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
    )
    writes = ToolAnnotations(
        read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
    )

    @server.tool(title="Search a contract", description=SEARCH, annotations=reads)
    @_reported
    def search_contracts(
        question: Annotated[
            str,
            Field(
                min_length=1,
                description="What to look for, as a plain question, for example "
                '"Which law governs this agreement?". Do not put the contract\'s name here.',
            ),
        ],
        contract: Annotated[
            str | None,
            Field(
                description="Which contract: an id from an earlier result, or words that "
                "name it (the parties and the kind of agreement). Left out, the "
                "best-matching contract is picked from the question alone."
            ),
        ] = None,
        max_characters: Annotated[
            int,
            Field(
                ge=SEARCH_MIN,
                le=SEARCH_MAX,
                description="How many characters of contract text to return.",
            ),
        ] = SEARCH_MAX,
        collection: Annotated[
            Literal["own", "benchmark"] | None,
            Field(
                description='Where to look: "own" for the person\'s own contracts, '
                '"benchmark" for the 462 public ones. Left out: their own if any have '
                "been added, otherwise the benchmark."
            ),
        ] = None,
    ) -> SearchResult:
        inputs = {
            "question": question,
            "contract": contract,
            "max_characters": max_characters,
            "collection": collection,
        }
        return around(
            "search_contracts",
            inputs,
            lambda: get_search().search(question, contract, max_characters, collection=collection),
        )

    @server.tool(title="Read part of a contract", description=READ, annotations=reads)
    @_reported
    def read_section(contract: ContractId, start: Start, end: End) -> Section:
        inputs = {"contract": contract, "start": start, "end": end}
        return around(
            "read_section", inputs, lambda: library.read_section(contract, start, end)
        )

    @server.tool(title="Check a quote and cite it", description=CITE, annotations=reads)
    @_reported
    def get_citation(
        contract: ContractId,
        quote: Annotated[
            str,
            Field(
                min_length=MIN_QUOTE,
                description=f"The words to look for, at least {MIN_QUOTE} characters.",
            ),
        ],
    ) -> Citation:
        inputs = {"contract": contract, "quote": quote}
        return around("get_citation", inputs, lambda: library.get_citation(contract, quote))

    @server.tool(title="Clause as a Word tracked change", description=TRACK, annotations=writes)
    @_reported
    def clause_as_tracked_change(
        contract: ContractId, start: Start, end: End
    ) -> Annotated[CallToolResult, TrackedChange]:
        inputs = {"contract": contract, "start": start, "end": end}
        made = around(
            "clause_as_tracked_change",
            inputs,
            lambda: library.clause_as_tracked_change(contract, start, end),
        )
        return CallToolResult(
            content=[
                TextContent(type="text", text=json.dumps(made, indent=2)),
                ResourceLink(
                    type="resource_link",
                    name=Path(made["path"]).name,
                    uri=made["uri"],
                    mime_type=DOCX,
                    description=f"Tracked change. {made['citation']}",
                ),
            ],
            structured_content=made,
        )

    @server.tool(title="Add a contract of your own", description=ADD, annotations=writes)
    @_reported
    def add_contract(
        path: Annotated[
            str,
            Field(
                min_length=1,
                description="The full path of the file on this machine, for example "
                '"/Users/me/Documents/Supply Agreement.pdf".',
            ),
        ],
        name: Annotated[
            str | None,
            Field(description="A short name for the contract's id. Left out: the file's name."),
        ] = None,
    ) -> AddedContract:
        return around(
            "add_contract", {"path": path, "name": name}, lambda: library.add_contract(path, name)
        )

    return server


def lazily(make: Callable[[], Search]) -> Callable[[], Search]:
    """Call `make` once, the first time the result is asked for, and keep it."""
    lock = threading.Lock()
    kept: list[Search] = []

    def get() -> Search:
        with lock:
            if not kept:
                kept.append(make())
            return kept[0]

    return get


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "tracked_changes")
    parser.add_argument(
        "--contracts-folder",
        type=Path,
        default=ROOT / FOLDER,
        help="where your own contracts are kept (git ignores my_contracts/)",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=ROOT / "out" / "query_log.jsonl",
        help="where each tool call is noted: tool, time, result count (never the question)",
    )
    parser.add_argument("--no-log", action="store_true", help="write no query log")
    parser.add_argument(
        "--log-questions",
        action="store_true",
        help="also write each call's inputs to the log (off by default)",
    )
    args = parser.parse_args()

    # The models are already on this machine; never go looking for them online.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

    from contract_search.data import load_questions
    from contract_search.split import contracts_in
    from contract_search.tools import load_search

    contracts = contracts_in(load_questions(args.data / "benchmarks" / "cuad.json"))
    library = Library(args.data / "corpus", contracts, args.out, OwnContracts(args.contracts_folder))
    from contract_search.prepare import missing

    if lacking := missing(ROOT):
        # The other three tools need only the contract text, so the server still
        # starts; a search says what has to be done first.
        def get_search() -> Search:
            raise Problem(
                "The search is not ready on this machine: " + "; ".join(lacking) + " missing. "
                "The person running the server has to run "
                "`.venv/bin/python -m contract_search.prepare` once."
            )
    else:
        get_search = lazily(
            lambda: load_search(library, args.data, ROOT / "models", ROOT / "cache")
        )
        # Start loading the two models now, so the first search does not wait for all of it.
        threading.Thread(target=get_search, daemon=True).start()
    log = QueryLog(None if args.no_log else args.log, with_questions=args.log_questions)
    build(library, get_search, log).run()


if __name__ == "__main__":
    main()

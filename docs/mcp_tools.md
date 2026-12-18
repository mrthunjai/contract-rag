# The MCP server: five tools

Drafted on 16 December 2026 before any server code, then built the same day
(`contract_search/mcp_server.py`, with the work behind the tools in
`contract_search/tools.py`). "What building it settled", near the end, lists
what was decided or found after the draft. The tasks the tools are judged on are
in `docs/mcp_tasks.md`.

## What this is

An MCP server is a small program that offers tools to an AI assistant. The
assistant reads each tool's name, description and input fields, decides when to
call one, and gets the result back as data. This server puts the contract search
of stages 1 to 3 behind four tools, over the same 462 public contracts. Stage 7
(18 December 2026) added a fifth, for adding contracts of your own; see "Your own
contracts (18 December 2026)" below.

The tool format follows the MCP specification as read on 16 December 2026
(version 2026-07-28): each tool has a
`name`, a `title`, a `description`, an `inputSchema`, an `outputSchema` and
behaviour hints (`annotations`).

## How a contract is named

Every contract has an **id**: its file name in the data, for example
`cuad/GOCALLINC_03_30_2000-EX-10.7-Promotion Agreement.txt`. Places inside a
contract are **character positions**, counted from 0, as in stages 1 to 4.

Only `search_contracts` accepts a description of a contract in words. The other
three take the exact id, which a search result supplies. A wrong contract is the
one mistake that makes every later step wrong without any sign of it, so only
one tool is allowed to guess, and its result shows what it picked.

## The tools

### 1. `search_contracts`

Finds the parts of one contract most likely to answer a question.

| Input | Type | Meaning |
|---|---|---|
| `question` | text, required | What to look for, as a plain question. Not the contract's name. |
| `contract` | text, optional | Which contract: an id from an earlier result, or words that name it (the parties and the kind of agreement). Left out, the best-matching contract is picked from the question alone. |
| `max_characters` | whole number, 500 to 12,000, default 12,000 | How much contract text to return. |

Returns: `contract` (the id used), `contract_opening` (its first 200 characters
with runs of white space as one space, so the assistant can see it is the
contract meant), `contract_characters` (its
length), `other_contracts` (the next two contracts for the description, each with
its id and opening words; empty when the contract was given by id), and
`excerpts`, a list of `{start, end, text}` in contract order.

How it works: the chosen setup of stage 3, with two changes from 18 December
(`docs/log.md`). Keyword search picks the contract, from its name when one is
given; embedding search ranks its passages; a reranker re-orders the first 25
(the first 100 in a contract of 100,000 characters or more); and passages are
kept in ranked order up to `max_characters`.

Why the default is 12,000: on the tuning contracts 5,000 characters gave 5.3
points fewer correct answers and 2,000 gave 11.7 fewer (`docs/context_budget.md`).

### 2. `read_section`

Returns a stretch of one contract in full.

| Input | Type | Meaning |
|---|---|---|
| `contract` | text, required | The contract's id. |
| `start` | whole number, required | First character wanted. |
| `end` | whole number, required | One past the last character wanted. At most 20,000 after `start`. |

Returns: `contract`, `start`, `end` (as actually used: `end` is cut back to the
contract's length), `text`, `contract_characters`.

Why it exists: the excerpts held the marked answer for 79.7% of test questions.
This is how the assistant looks further for the rest, or reads around an excerpt.

### 3. `get_citation`

Checks that a quote is really in a contract, and says where.

| Input | Type | Meaning |
|---|---|---|
| `contract` | text, required | The contract's id. |
| `quote` | text, required, at least 20 characters | The words to look for. |

Returns: `found` (true or false). When found: `start`, `end`, `text` (the words
exactly as the contract has them), `occurrences` (how many places match; the
first is returned) and `citation`, one line naming the contract and the
positions.

The match is the stage 4 grading rule: runs of white space count as one space and
nothing else may differ. A quote that is not in the contract is a normal result
with `found: false`, not an error, because "it is not there" is the answer.

### 4. `clause_as_tracked_change`

Writes a Word file in which a stretch of a contract appears as a tracked
insertion, followed by its citation, so a reader can accept or reject it in Word.

| Input | Type | Meaning |
|---|---|---|
| `contract` | text, required | The contract's id. |
| `start` | whole number, required | First character of the clause. |
| `end` | whole number, required | One past its last character. At most 20,000 after `start`. |

Returns: a link to the file (`.docx`), plus `path`, `citation` and `characters`.
The file goes in an output folder inside the project. Asking for the same clause
twice writes the same file again.

The Word file is built from scratch as zipped XML. No Word library and no
employer code.

## Behaviour hints

| Tool | Changes anything? | Same call twice gives the same result? | Reaches outside this machine? |
|---|---|---|---|
| `search_contracts` | no | yes | no |
| `read_section` | no | yes | no |
| `get_citation` | no | yes | no |
| `clause_as_tracked_change` | writes one file | yes | no |
| `add_contract` | copies one file into `my_contracts/` | yes | no |

## Errors

- An unknown contract id, or a range outside the contract, comes back as a tool
  error with a message saying what to do ("use this server's search tool ...").
  The assistant can read it and try again.
- A quote that is not found, and a search with nothing good to return, are normal
  results.

## Alternatives rejected

- **A fifth tool that lists all contracts.** 462 file names are about 37,000
  characters in every conversation that calls it. Search already finds a contract
  from a description.
- **Letting every tool take a description of the contract.** A wrong guess in
  `read_section` or `get_citation` would return text from another contract with
  nothing to show it.
- **Naming a section by its heading or number.** The contracts are plain text
  with no reliable section marks. Character positions are exact and are what the
  search returns.
- **Returning the Word file inside the reply as encoded data.** The specification
  allows it, but it puts the whole file into the conversation. A link to a local
  file is enough for a server that runs on the user's own machine.
- **One search across all contracts at once.** In stage 3 that scored 4 to 11%
  against 55% for the two-step search inside one contract.

## What building it settled

Decided on 16 December 2026, after the draft was reviewed:

1. **The two clients that run the tasks.** Claude Code in its scripted mode
   (`contract_search/mcp_claude_code.py`) and this project's own small client on
   the Messages API (`contract_search/mcp_ask.py`). Both run all 30 tasks
   unattended and record every tool call. Claude Desktop cannot be scripted, so it
   is a manual check only.
2. **A tracked change goes into a new Word file only.** Inserting into someone's
   document means choosing where, which is a second problem.
3. **The model is Claude Sonnet 5.5** in both clients, at effort "medium" (the
   documented starting point for tool use with this model; not tuned here).

Found while building:

- **A contract named in words.** When `contract` is words and not an id, the
  search looks for those words alone (since 18 December; before, it built the
  benchmark's "Consider the <contract>; <question>"). A question's own wording is
  shared by many contracts and can outweigh the name. With `contract` left out,
  the question alone is used.
- **Something that looks like an id but is not one is refused.** A `contract`
  ending in `.txt` that matches no contract is an error, not a search by its
  words: a slightly wrong id should not quietly become a guess.
- **The Word file squeezes runs of spaces.** In these contracts a line break
  ends a paragraph (no contract breaks its sentences across lines), so each line
  becomes one Word paragraph. But 273 of the 462 contracts have runs of spaces in
  the middle of sentences, left from how the filing was laid out, so inside a
  paragraph each run of white space becomes one space. The citation still gives
  positions in the contract text as it is.
- **Where the Word files go.** `out/tracked_changes/`, named after the contract
  and the positions. The folder is not committed.
- **Start-up, measured.** The server answers the first handshake in half a
  second and loads the two models in the background. The first search waited 14
  seconds on this machine; later searches took under a second.
- **The SDK.** The official MCP Python SDK, version 2.3.0 (`mcp` on PyPI). It
  builds each tool's input and output schema from the Python function's types.

Checked on 16 December 2026: all four tools were called through a real MCP
client talking to the server as a separate program. The Word file's XML passes
the Word schema (ISO/IEC 29500). Word for Mac opened a three-paragraph file with
no repair prompt and showed the clause as a tracked insertion. Accepting and
rejecting was **not** exercised: the copy of Word on this machine is not
activated and opens files as view only.

## Changed after the task runs (17 December 2026)

Both clients had run the 30 tasks by then (`docs/log.md`, 16 December). Those
results are kept as they are. The tasks were then run once more on the changed
tools, as a separate result; what that showed is under each change.

- **A search names the next-best contracts.** Both clients failed the same two
  tasks because the collection holds one agreement twice and nothing in the
  result said so. `other_contracts` now lists the next two contracts for the
  description. Why two: on the 2,818 tuning questions the first pick was wrong
  25 times, and all 25 times the right contract was the second
  (`python3 -m contract_search.runner_up`); two leaves room for an agreement
  held three times. The contract that is searched is still the first pick, the
  step stage 3 measured. In the second run, the answers to both tasks about
  that agreement said, from both clients, that the collection holds two
  versions and which one was read; in the first run none did.
- **No tool is named by its bare name in anything the assistant reads.** Claude
  Code shows the tools as `mcp__contract-search__read_section` and so on. Three
  times in its run the model called `read_section` or `get_citation` by the
  short name and was told there was no such tool. The descriptions and error
  messages used the short names; they now say what the tool does ("this
  server's search tool"). The second run still had two such calls from Claude
  Code (three before), so the wording was not the cause, or not the only one.
  Each of the five came with a malformed input as well (a number sent as text,
  or no input at all), and the own client, which shows the short names, had
  none in either run. The model recovered on the next call every time.

## Your own contracts (18 December 2026)

Stage 7c. The four tools above are unchanged in what they did; three of them
gained something, and there is a fifth.

### 5. `add_contract`

Adds a contract of the person's own from a file on the machine the server runs on.

| Input | Type | Meaning |
|---|---|---|
| `path` | text, required | The file's full path. A PDF with selectable text, a `.docx` or a `.txt`. |
| `name` | text, optional | A short name for the id. Left out: the file's name. |

Returns: `contract` (the new id, `mine/<name>.txt`), `already_added`, `kind`,
`pages` (for a PDF), `contract_characters` and `contract_opening`. Adding the
same file again returns the id it already has, so it is marked as giving the
same result twice. It writes into `my_contracts/` only, which git ignores. A
scanned PDF, another kind of file, a relative path or a file that is not there
comes back as a tool error saying why.

What else changed:

- **`search_contracts` takes `collection`**, `"own"` or `"benchmark"`. Left
  out, it searches the person's own contracts once any are added, otherwise the
  benchmark (decided 17 December). A contract given by id is searched in its own
  collection; asking for the other one is an error. The result says which
  collection was searched, so a search that went to the wrong one is visible.
  Inside a collection the two steps are those of stage 3.
- **Pages.** For a contract added from a PDF, excerpts, `read_section` and
  `get_citation` give `pages` (first and last), and citations, including the one
  in a tracked change, end with ", page N" or ", pages N to M".
- **The search over your own contracts** is the chosen setup run over them alone:
  its own keyword index and passage vectors, built again when a contract is added
  (vectors kept in `my_contracts/vectors.npz`).
- **The query log** never records a file name. `add_contract` calls are logged
  with no inputs even with `--log-questions`, and any own contract's id is logged
  as `mine/(your contract)`.

Not measured: step 1 (finding the contract) over a handful of a person's own
contracts, rather than 462, and with their wording. Stage 7d's 20 hand-marked
questions are the first look.

## Connecting a client

Claude Code, from the project folder:

    claude mcp add -e PYTHONPATH="$PWD" contract-search -- "$PWD/.venv/bin/python" -m contract_search.mcp_server

Claude Desktop, in its `claude_desktop_config.json` (use the full paths on your
machine):

    {"mcpServers": {"contract-search": {
      "command": "/path/to/contract-rag/.venv/bin/python",
      "args": ["-m", "contract_search.mcp_server"],
      "env": {"PYTHONPATH": "/path/to/contract-rag"}}}}

## Limits

- **The search step was measured on one wording.** Stage 3 used the benchmark's
  "Consider the <contract>; <question>"; finding by the name alone was measured
  on the same questions. A person's wording, and a question with no contract
  named, are not measured. Tasks 11 and 12 are a first look.
- **Start-up.** The server loads two models (about 2.4 GB on disk); the first
  search waits for them.
- **The file link is local.** `clause_as_tracked_change` returns a path on the
  machine the server runs on. A client on another machine could not open it.
- **One contract per search.** A question across many contracts needs many calls.

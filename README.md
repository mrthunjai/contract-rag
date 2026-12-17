# Contract search

Retrieval over public commercial contracts, with every design choice backed by a
measurement on contracts that were never used for tuning. An MCP server will sit on
top so any AI assistant can use it.

**Status:** stages 1 to 4 of 6 are done; stage 5 (the MCP server) is built, and an assistant using it completed 28 of its 30 tasks from each of two clients (this project's own, and Claude Code), and 28 and 29 in a second run after three changes to the tools; accepting and rejecting the tracked change in Word is still to be checked. Stages 1 and 2: data, scorer, two ways of cutting contracts into passages, keyword search and embedding search, all measured on the tuning contracts (`docs/log.md` has the tables). Stage 3: one setup was chosen on the tuning contracts, committed, and then scored once on the 139 test contracts. It found 63.9% of the marked text within 2,000 characters (95% interval 60.4 to 67.4; 1,224 questions). `docs/log.md` has the full table, `docs/decision_record.md` the choices and what was rejected on one page, and `docs/misses.md` ten failures and why each happened.

Stage 4: a model answers the question from the text the search returns, and each answer is graded by looking its quotes up in the contract. The grading rule and the prompt budget were written before any answer existed (`docs/answer_rule.md`), the amount of contract text was picked on tuning contracts, and the test contracts were answered once. On 1,224 questions with an answer and 1,191 whose contract has no such clause, Claude Sonnet 5.5 shown 12,000 characters of excerpts was correct on 59.5% (95% interval 56.1 to 62.9), wrongly refused 21.4% and reported a clause that is not labelled on 16.3%, at $0.0117 a question. Shown the whole contract it was correct on 67.4%, at $0.0523 a question sent fresh and $0.0079 with the contract cached. `docs/context_budget.md` has what is dropped and the trade of accuracy for cost on one page, with Claude Haiku 5.5 beside it.

The contracts are public SEC filings, so the models may have seen them in training.

## Get the data

The data is not in this repository.

1. Read the usage terms of CUAD and of LegalBench-RAG (links below).
2. Download the LegalBench-RAG data from the link in its README.
3. Put it here so the layout is:

   ```text
   data/corpus/cuad/<contract>.txt
   data/benchmarks/cuad.json
   ```

Only the `cuad` part is used. The contract text must be the copy that ships with
LegalBench-RAG: the answer offsets point into those exact files.

Stage 4 also needs the original CUAD labels, to know which contracts have no
clause of a given type. Download `master_clauses.csv` from the
`theatticusproject/cuad` dataset on Hugging Face (CC BY 4.0; the numbers here
used revision `a3c393f5d103fd0c516374e4fdff676c8176dcb1`) and put it at:

```text
data/cuad_labels/master_clauses.csv
```

## Run

From this folder, with Python 3.11 or later and no packages installed:

```bash
python3 -m unittest discover -s tests -v
```

```bash
python3 -m contract_search.inspect_data
```

```bash
python3 -m contract_search.split
```

```bash
python3 -m contract_search.baseline
```

```bash
python3 -m contract_search.compare --search keyword
```

The last one takes about six minutes.

### Embedding search

Embedding search needs two packages and a model. Install them into a folder
inside the project so nothing else on the machine changes:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install sentence-transformers numpy
```

```bash
.venv/bin/python -m contract_search.compare --search embedding
```

The first run downloads the model (BAAI/bge-small-en-v1.5, 133 MB, MIT licence)
into `models/` and saves the passage vectors under `cache/` (about 730 MB). It
takes roughly 20 minutes on an Apple-silicon laptop; later runs reuse the saved
vectors.

Then, to compare complete setups with intervals (about four minutes):

```bash
.venv/bin/python -m contract_search.choose
```

And to measure reranking on top of the leading setup (about five minutes; the
first run downloads cross-encoder/ms-marco-MiniLM-L6-v2, 91 MB, Apache 2.0):

```bash
.venv/bin/python -m contract_search.rerank_compare
```

### Answers from a model

This part costs money: every new call is billed to your Anthropic account.
Calls already made are saved under `cache/answers/` and are free to replay.
Install the client and sign in (`ant auth login`, or set `ANTHROPIC_API_KEY`):

```bash
.venv/bin/python -m pip install anthropic==2.21.0
```

A first small run, 22 questions on one tuning contract (under $1):

```bash
.venv/bin/python -m contract_search.answer_run --arms pilot --answerable 10
```

The comparison that picks the amount of contract text (992 tuning questions,
about $33 and 50 minutes):

```bash
.venv/bin/python -m contract_search.answer_run --arms tuning --answerable 500
```

The test run already happened and its result is in `results/answers_test.json`;
the script refuses to run it again. To split that result by whether the search
kept the answer (no model calls, about 15 minutes):

```bash
.venv/bin/python -m contract_search.answer_shown
```

### The MCP server

Needs the official MCP Python SDK as well: `pip install "mcp==2.3.0"`.

```bash
.venv/bin/python -m contract_search.mcp_server
```

That starts the server, which then waits for an MCP client on its standard input. `docs/mcp_tools.md` describes its four tools and how to connect Claude Code or Claude Desktop. The server needs the data, the saved passage vectors in `cache/` and the two models in `models/` from the steps above; it loads the models in the background and the first search waits for them.

`docs/mcp_tasks.md` has the 30 tasks the tools are judged on and the rule that decides success. To run them (each asks a model, so each costs money or plan usage):

```bash
.venv/bin/python -m contract_search.mcp_ask            # this project's own client
.venv/bin/python -m contract_search.mcp_claude_code    # Claude Code as the client
.venv/bin/python -m contract_search.mcp_score results/mcp_own.json results/mcp_claude_code.json
```

## Layout

- `contract_search/data.py`: loads the questions and the contract text.
- `contract_search/inspect_data.py`: prints what the data looks like.
- `contract_search/split.py`: fixes the test contracts in `splits/test_contracts.txt`.
- `contract_search/scoring.py`: the match rule (`docs/match_rule.md` has the reasons).
- `contract_search/baseline.py`: the random baseline every retriever must beat.
- `contract_search/passages.py`: two ways of cutting a contract into passages.
- `contract_search/keyword.py`: keyword search (BM25), written from scratch.
- `contract_search/embedding.py`: embedding search with a small open model.
- `contract_search/compare.py`: measures cutting and search choices on the tuning contracts.
- `contract_search/intervals.py`: 95% intervals, by redrawing whole contracts.
- `contract_search/combine.py`: combines two rankings into one.
- `contract_search/choose.py`: compares complete two-step setups on the tuning contracts, with intervals.
- `contract_search/rerank.py`: a second model that re-orders the first search's best passages.
- `contract_search/rerank_compare.py`: measures reranking and its time per question on the tuning contracts.
- `contract_search/chosen.py`: the one setup chosen on the tuning contracts.
- `contract_search/final_run.py`: scores the four methods on the tuning contracts (a rehearsal) or, once, on the test contracts.
- `results/test_run.json`: the one test-contract result, with the commit it ran from.
- `contract_search/answers.py`: grades a model's reply by looking its quotes up in the contract.
- `contract_search/no_answer.py`: draws the questions whose contract has no such clause, from the CUAD labels.
- `contract_search/prompt.py`: the instructions, the reply's shape, and the excerpts the model is shown.
- `contract_search/ask.py`: sends a question to a model and saves every call, so a rerun is free.
- `contract_search/answer_table.py`: the rates with their intervals, and the rule that picks the amount of text.
- `contract_search/answer_run.py`: runs the answers on tuning contracts or, once, on the test contracts.
- `contract_search/chosen_answers.py`: the amount of text and the models chosen on the tuning contracts.
- `contract_search/answer_shown.py`: splits a result by whether the excerpts held the answer.
- `results/answers_test.json`: the one test-contract answer result, with every reply and the commit it ran from.
- `contract_search/tools.py`: what the four MCP tools do, as plain Python with no MCP in it.
- `contract_search/tracked_change.py`: writes a Word file with a clause as a tracked insertion, from scratch.
- `contract_search/mcp_server.py`: the MCP server: each tool's name, description, inputs and result.
- `tasks/mcp_tasks.json` and `contract_search/mcp_tasks.py`: the 30 tasks, and the check of them against the data.
- `contract_search/mcp_score.py`: the success rule, applied to recorded runs.
- `contract_search/mcp_ask.py`: this project's own MCP client, a loop on the Messages API.
- `contract_search/mcp_claude_code.py`: runs the tasks from Claude Code and reads its output.
- `contract_search/runner_up.py`: measures where the right contract stands when the search's first pick is wrong.
- `contract_search/local_paths.py`: keeps this machine's folder names out of saved results.
- `results/mcp_own.json` and `results/mcp_claude_code.json`: each client's one run of the 30 tasks, with every tool call and reply.
- `results/mcp_own_after_changes.json` and `results/mcp_claude_code_after_changes.json`: the same tasks run once more after the tools were changed on 17 December 2026.
- `tests/`: checks that run on a tiny made-up data folder.
- `contract_search/misses.py`: shows ten randomly drawn tuning misses and where each went wrong.
- `docs/log.md`: dated log of what was tried, the numbers and the decisions.
- `docs/decision_record.md`: the chosen setup, the alternatives rejected and the limits, on one page.
- `docs/misses.md`: ten misses explained, and the same breakdown across all misses.
- `docs/answer_rule.md`: the grading rule and the prompt budget, written before any answer existed.
- `docs/mcp_tools.md`: the four tools, the alternatives rejected, and what building them settled.
- `docs/mcp_tasks.md`: the 30 tasks and the success rule, written before the server.
- `docs/context_budget.md`: what is dropped when the text does not fit, and the trade of accuracy for cost, on one page.

## Data and attribution

- **CUAD**, The Atticus Project, CC BY 4.0. 510 commercial contracts from public
  SEC filings, labelled by lawyers. https://www.atticusprojectai.org/cuad
  The questions with no answer are built from its label file, `master_clauses.csv`.
- **LegalBench-RAG**, ZeroEntropy, code under the MIT licence. Questions with the
  exact supporting text marked. https://github.com/zeroentropy-ai/legalbenchrag

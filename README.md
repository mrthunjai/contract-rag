# Contract RAG

Retrieval-augmented generation over public commercial contracts. Search finds
the passages, a model answers by quoting them, and an MCP server lets an AI
assistant use the same tools. Every design choice is backed by a measurement on
contracts that were never used for tuning. It runs on your own machine; nothing
is hosted.

## Results

The searching and answering tables are from one run each on 139 test contracts
held back from every choice. `python3 -m contract_search.tables` prints them again from the saved
per-question results, in under a second, with nothing installed.

**Searching.** A question names a contract in words and asks about it ("Consider
the reseller agreement between i3 and Bravatek; which law governs it?"). The
search returns 2,000 characters of contract text, about half a page. *Marked
text found* is how much of the passage a lawyer marked as the answer is inside
those 2,000 characters: if 300 characters were marked and 240 come back, that
question scores 80%. 1,224 questions, searching all 462 contracts.

| Method | Marked text found | Questions with any of it found |
|---|---|---|
| Keyword | 32.8% [29.6, 35.9] | 31.2% [27.6, 34.8] |
| Embedding | 51.0% [47.6, 54.5] | 50.5% [46.8, 54.2] |
| Combined | 51.5% [48.1, 55.0] | 51.1% [47.6, 54.8] |
| Reranked | 63.9% [60.4, 67.4] | 64.3% [60.5, 68.0] |

- Embedding against Keyword: +18.2 points [+15.1, +21.5], a real difference.
- Combined against Embedding: +0.5 points [-0.9, +1.9], no difference shown.
- Reranked against Combined: +12.4 points [+10.2, +14.7], a real difference.

*Keyword* counts shared words; *Embedding* compares meaning with a small open
model; *Combined* uses keywords to find the contract and meaning inside it;
*Reranked* adds a second model that rereads the best 25 passages, and is the
setup chosen. Numbers in brackets are 95% intervals: the range the figure would
likely fall in on other contracts like these.

**Other kinds of contract.** The chosen setup was then scored, once, on the two
other contract sets in LegalBench-RAG, which nothing had been tuned on: 95
non-disclosure agreements (ContractNLI, 977 questions) and 150 merger agreements
(MAUD, 1,676 questions). It found less than half as much as on CUAD, for two
different reasons, both traced after the runs:

- **NDAs: the wrong contract.** The first step picked the right NDA for only 36%
  of questions. The questions are long and use wording every NDA shares, which
  outweighed the party name.
- **Mergers: the right contract, the wrong passages.** The first step was right
  99.5% of the time; the loss is inside the contract. These agreements average
  about 350,000 characters, six times a CUAD contract, and the questions are
  short labels such as "What is the Type of Consideration".

Two fixes were chosen on the CUAD tuning contracts: find the contract by its name
alone, and let the reranker read 100 passages instead of 25 in contracts of
100,000 characters or more. All three sets were then scored again (Reranked, 2,000
characters):

| Contracts | First run (blind) | With the fixes | Gain on the same questions |
|---|---|---|---|
| CUAD test, 1,224 questions | 63.9% [60.4, 67.4] | 64.8% [61.3, 68.1] | +0.9 points [-0.1, +2.0], no difference shown |
| NDAs (ContractNLI), 977 | 26.7% [20.5, 33.1] | 54.6% [47.5, 61.7] | +28.0 points [+21.6, +34.6] |
| Mergers (MAUD), 1,676 | 28.0% [26.8, 29.1] | 29.2% [28.0, 30.4] | +1.2 points [+0.6, +2.0] |

The fixes cost nothing measurable on CUAD and doubled the NDA score. The second
runs are not blind: the fixes were thought of after reading the first results,
though both were chosen on CUAD's tuning contracts. In long contracts the deeper
reranking takes about 2.3 seconds a question instead of 0.6. The merger
agreements' short questions remain the open problem.

**Answering.** A model is shown either the 12,000 characters the search picks or
the whole contract, and must quote the answer or say the contract has none.
*Correct* counts a quote that covers the marked answer (1,224 questions that have
one); *Wrong refusal* is "not in this contract" when the answer is there; *Made up* is a quote
offered for a clause the contract does not have (1,191 such questions).

| Model and what it is shown | Correct | Wrong refusal | Made up | Cost per question, each sent on its own |
|---|---|---|---|---|
| Claude Sonnet 5.5, 12,000 characters of excerpts | 59.5% [56.1, 62.9] | 21.4% [19.1, 23.9] | 16.3% [14.1, 18.4] | $0.0117 |
| Claude Sonnet 5.5, whole contract | 67.4% [64.2, 70.5] | 15.4% [13.5, 17.5] | 19.8% [17.2, 22.3] | $0.0522 |
| Claude Haiku 5.5, 12,000 characters of excerpts | 54.6% [50.9, 58.6] | 26.5% [23.8, 29.2] | 14.9% [12.8, 16.9] | $0.0006 |
| Claude Haiku 5.5, whole contract | 63.1% [59.6, 66.5] | 18.5% [16.4, 20.8] | 22.7% [20.0, 25.4] | $0.0026 |

With Sonnet, excerpts give up about 8 points of correct answers and cost a
little over a fifth of sending the whole contract. When many questions about one
contract are asked within a few minutes, the whole contract becomes the cheaper
choice too, because it is read back from a cache: $0.0079 a question for Sonnet
in this run.
`docs/context_budget.md` has that trade on one page.

**Using the tools.** An assistant given the four MCP tools finished 28 of 30
written tasks from each of two clients (this project's own and Claude Code).
`docs/mcp_tasks.md` has the tasks and the rule that decides success. In one
later run, Claude Code was asked in plain words to add a contract PDF and say
which law governs it and how much notice ends it. It added the file with the
fifth tool, searched it twice and answered both with exact quotes and page
numbers, for $0.035.

**Reading PDFs.** On the test contracts, the chosen search finds 61.1% [57.8,
64.5] of the marked text when it reads the original PDFs, against 63.9% from
clean text; "Your own contracts" below has the details.

**Read these numbers with two limits in mind.** The contracts are public SEC
filings and both datasets are public, so the models may have seen these
contracts, and perhaps these questions, in training. And each test set has now
been scored twice, the second time with the fixes; only the first run of each is
a clean test.

`docs/decision_record.md` has the choices and what was rejected on one page,
`docs/misses.md` ten failures and why each happened, and `docs/log.md` every
measurement in date order.

## Five-minute setup

Needs Python 3.11 or later and git; no packages.

1. Get the code:

   ```bash
   git clone https://github.com/mrthunjai/contract-rag.git
   ```

   ```bash
   cd contract-rag
   ```

2. Get the data. Open the **Data** link at the top of the
   [LegalBench-RAG README](https://github.com/zeroentropy-ai/legalbenchrag),
   read the usage terms there, and download the `corpus/cuad` folder and the
   file `benchmarks/cuad.json` (about 31 MB together). Put them here:

   ```text
   data/corpus/cuad/<contract>.txt
   data/benchmarks/cuad.json
   ```

3. Ask a question:

   ```bash
   python3 -m contract_search.search "Which law governs the reseller agreement between i3 Integrative Creative Solutions and Bravatek Solutions?"
   ```

   It prints the contract it picked, the next two candidates, and five excerpts
   with their places in the contract; the law clause is one of them. This is
   keyword search only, the weakest row of the first table, because it needs
   nothing installed.

4. Print the two tables:

   ```bash
   python3 -m contract_search.tables
   ```

## The full setup

The chosen search and the MCP server need four packages (a fifth, pypdf,
reads PDF files of your own), two models (about
2.4 GB) and a vector for every passage, made once: longer than five minutes,
mostly the download and then several minutes of computing. These are the
versions the numbers were measured with. Install into a folder inside the
project so nothing else on the machine changes:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install "sentence-transformers==6.3.0" "numpy==2.5.5" "torch==2.15.0" "mcp==2.3.0" "pypdf==7.4.0"
```

```bash
.venv/bin/python -m contract_search.prepare
```

```bash
.venv/bin/python -m contract_search.search --full "Which law governs the reseller agreement between i3 Integrative Creative Solutions and Bravatek Solutions?"
```

To let Claude Code use the tools, from this folder:

```bash
claude mcp add -e PYTHONPATH="$PWD" contract-search -- "$PWD/.venv/bin/python" -m contract_search.mcp_server
```

The assistant starts the server itself and talks to it over standard input and
output. `docs/mcp_tools.md` has the five tools and the setting for Claude Desktop.

**The query log.** Each tool call adds one line to `out/query_log.jsonl`: the
tool, the time it finished, whether it worked, how many results came back and
how long it took. What was asked is never written unless the server is started
with `--log-questions`; `--no-log` turns the log off.
`python3 -m contract_search.query_log` summarises it.

## Your own contracts

Add a contract of your own and it is searched, read, cited and written as a
tracked change like the 462. Everything stays on your machine.

```bash
.venv/bin/python -m contract_search.add_contract "/path/to/Supply Agreement.pdf"
```

```bash
.venv/bin/python -m contract_search.search --full "Which law governs this agreement?"
```

- **Files.** A PDF with selectable text, a Word file (`.docx`) or a plain-text
  file (`.txt`). A scanned PDF (pictures of the pages) is refused with the reason;
  there is no OCR. In Word files, tracked changes are read as if accepted.
- **From an assistant.** The MCP server's fifth tool adds a file when you ask,
  for example "add /path/to/lease.pdf and tell me the notice period". Tested once
  with Claude Code on a PDF: it added the file and answered from it with quotes.
- **Which contracts are searched.** Once you have added any, searches look only
  in yours; `--collection benchmark` (or the tool's `collection` input) searches
  the 462. Every result says which collection it came from. The two steps stay
  the same: find the contract, then search inside it.
- **Page numbers.** Excerpts, quotes and tracked changes from a PDF give the page
  as well as the character positions, so you can find the clause in the file.
- **Where it is kept.** `my_contracts/`: a copy of each file, the text read from
  it and its passage vectors. Git ignores the folder, and a test checks it. The
  query log never holds a file name, even with `--log-questions`.
- **Listing and removing.** `--list` shows what you added; `--remove mine/<name>.txt`
  deletes a contract and its copies.

**What reading a PDF costs, measured.** CUAD also publishes every contract as
the original PDF, so the same questions can be asked of both. On the 139 test
contracts (run once): 98.0% of the marked answer text is still there in the text
read from the PDFs, and the chosen search finds 61.1% [57.8, 64.5] of it in 2,000
characters, against 63.9% from the clean text, about 3 points lower. Rejoining
each PDF page's printed lines into paragraphs before cutting won 3.9 points of
that back on the tuning contracts. `docs/log.md` (17 and 18 December) has the
details.

## Every step again

Stage 4 also needs the original CUAD labels, to know which contracts have no
clause of a given type. Download `master_clauses.csv` from the
`theatticusproject/cuad` dataset on Hugging Face (CC BY 4.0; the numbers here
used revision `a3c393f5d103fd0c516374e4fdff676c8176dcb1`) and put it at:

```text
data/cuad_labels/master_clauses.csv
```

The `cuad` part of LegalBench-RAG is used throughout. Its `contractnli` and
`maud` parts (the corpus folders and benchmark files, from the same download)
are used only for the runs on other kinds of contract. The contract text must be
the copy that ships with it: the answer offsets point into those exact files.

Each saved result records the commit it ran from. The history was recreated on
17 December 2026 to remove local folder names; `docs/log.md` maps the ids recorded
before then to the new ones.

Each stage can be run again from this folder. With Python 3.11 or later and no packages installed:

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

Needs the packages from "The full setup" below.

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

The two fixes were chosen with these, on the tuning contracts (the second takes
about 35 minutes):

```bash
.venv/bin/python -m contract_search.find_by_title
```

```bash
.venv/bin/python -m contract_search.long_depth
```

The scores on other kinds of contract come from `final_run` (about 10 and 30
minutes). Each result is written once: the command refuses to start while its
result file in `results/` exists, so delete that file first to run it again.

```bash
.venv/bin/python -m contract_search.final_run --subset contractnli --split all
```

```bash
.venv/bin/python -m contract_search.final_run --subset maud --split all
```

`--remeasured` scores a set again with the fixes into a separate file
(`--split test --remeasured` for the CUAD test contracts).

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

### The MCP server's tasks

The server itself is in "The full setup" above. `docs/mcp_tools.md` describes its five tools and how to connect Claude Code or Claude Desktop. The server needs the data, the saved passage vectors in `cache/` and the two models in `models/` from the steps above; it loads the models in the background and the first search waits for them.

`docs/mcp_tasks.md` has the 30 tasks the tools are judged on and the rule that decides success. To run them (each asks a model, so each costs money or plan usage):

```bash
.venv/bin/python -m contract_search.mcp_ask            # this project's own client
.venv/bin/python -m contract_search.mcp_claude_code    # Claude Code as the client
.venv/bin/python -m contract_search.mcp_score results/mcp_own.json results/mcp_claude_code.json
```

## Layout

- `contract_search/tables.py`: the two results tables, worked out again from the saved test results.
- `contract_search/search.py`: one question from the command line, keyword only or with the chosen setup.
- `contract_search/prepare.py`: the one-time download of the two models and the passage vectors.
- `contract_search/query_log.py`: the server's query log and its summary.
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
- `results/test_run_contractnli.json` and `results/test_run_maud.json`: the one run on each of the two other contract sets.
- `results/test_run_remeasured.json`, `results/test_run_contractnli_remeasured.json` and `results/test_run_maud_remeasured.json`: each set scored again with the two fixes (not blind).
- `contract_search/find_by_title.py`: measures finding the contract by its name against the whole question, on the tuning contracts.
- `contract_search/long_depth.py`: measures reranking depths in long tuning contracts.
- `contract_search/answers.py`: grades a model's reply by looking its quotes up in the contract.
- `contract_search/no_answer.py`: draws the questions whose contract has no such clause, from the CUAD labels.
- `contract_search/prompt.py`: the instructions, the reply's shape, and the excerpts the model is shown.
- `contract_search/ask.py`: sends a question to a model and saves every call, so a rerun is free.
- `contract_search/answer_table.py`: the rates with their intervals, and the rule that picks the amount of text.
- `contract_search/answer_run.py`: runs the answers on tuning contracts or, once, on the test contracts.
- `contract_search/chosen_answers.py`: the amount of text and the models chosen on the tuning contracts.
- `contract_search/answer_shown.py`: splits a result by whether the excerpts held the answer.
- `results/answers_test.json`: the one test-contract answer result, with every reply and the commit it ran from.
- `contract_search/tools.py`: what the five MCP tools do, as plain Python with no MCP in it.
- `contract_search/tracked_change.py`: writes a Word file with a clause as a tracked insertion, from scratch.
- `contract_search/mcp_server.py`: the MCP server: each tool's name, description, inputs and result.
- `tasks/mcp_tasks.json` and `contract_search/mcp_tasks.py`: the 30 tasks, and the check of them against the data.
- `contract_search/mcp_score.py`: the success rule, applied to recorded runs.
- `contract_search/mcp_ask.py`: this project's own MCP client, a loop on the Messages API.
- `contract_search/mcp_claude_code.py`: runs the tasks from Claude Code and reads its output.
- `contract_search/runner_up.py`: measures where the right contract stands when the search's first pick is wrong.
- `contract_search/local_paths.py`: keeps this machine's folder names out of saved results.
- `contract_search/readers.py`: reads PDF, Word and text files, with where each page starts.
- `contract_search/pdf_loss.py`: measures what PDF reading loses against the clean text.
- `results/pdf_loss_test.json`: the one test-contract PDF result.
- `contract_search/own.py`: your own contracts, kept in `my_contracts/`.
- `contract_search/add_contract.py`: adds, lists and removes them from the command line.
- `contract_search/own_task.py` and `results/own_task.json`: one request in which Claude Code adds a contract on its own and answers from it, and its result.
- `results/mcp_own.json` and `results/mcp_claude_code.json`: each client's one run of the 30 tasks, with every tool call and reply.
- `results/mcp_own_after_changes.json` and `results/mcp_claude_code_after_changes.json`: the same tasks run once more after the tools were changed on 17 December 2026.
- `tests/`: checks that run on a tiny made-up data folder.
- `contract_search/misses.py`: shows ten randomly drawn tuning misses and where each went wrong.
- `docs/log.md`: dated log of what was tried, the numbers and the decisions.
- `docs/decision_record.md`: the chosen setup, the alternatives rejected and the limits, on one page.
- `docs/misses.md`: ten misses explained, and the same breakdown across all misses.
- `docs/answer_rule.md`: the grading rule and the prompt budget, written before any answer existed.
- `docs/mcp_tools.md`: the five tools, the alternatives rejected, and what building them settled.
- `docs/mcp_tasks.md`: the 30 tasks and the success rule, written before the server.
- `docs/context_budget.md`: what is dropped when the text does not fit, and the trade of accuracy for cost, on one page.

## Licence

The code and the writing here are under the MIT licence (`LICENSE`). The
contract passages and benchmark questions in `results/` are not: they keep the
licences below.

## Data and attribution

This repository holds no contract files and no benchmark files. It does hold
short passages of contract text and the benchmark's questions inside the saved
results (`results/`), so both licences below apply to those files.

- **CUAD** (Contract Understanding Atticus Dataset), by The Atticus Project,
  licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  510 commercial contracts from public SEC filings, labelled by lawyers.
  https://www.atticusprojectai.org/cuad. Paper: Hendrycks, Burns, Chen and Ball,
  "CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review", NeurIPS 2021.
  Changes made here: the contract text is the copy that ships with LegalBench-RAG;
  passages in `results/` are cut from it unchanged, with white space sometimes
  squeezed; the questions with no answer are built from CUAD's label file,
  `master_clauses.csv`.
- **LegalBench-RAG**, by ZeroEntropy, under the MIT licence. Questions about
  those contracts with the exact supporting text marked.
  https://github.com/zeroentropy-ai/legalbenchrag. Paper: Pipitone and Alami,
  "LegalBench-RAG: A Benchmark for Retrieval-Augmented Generation in the Legal
  Domain", 2024. Its notice, which goes with the questions copied into `results/`:

  > Copyright (c) 2025 ZeroEntropy. Permission is hereby granted, free of
  > charge, to any person obtaining a copy of this software and associated
  > documentation files (the "Software"), to deal in the Software without
  > restriction [...] subject to the following conditions: The above copyright
  > notice and this permission notice shall be included in all copies or
  > substantial portions of the Software.

  The full text is in its [LICENSE](https://github.com/zeroentropy-ai/legalbenchrag/blob/master/LICENSE).
  Its README also asks users to agree to the usage policies of the datasets it
  is built from; only the CUAD part is used here.
- **Models**: BAAI/bge-small-en-v1.5 (MIT) and BAAI/bge-reranker-v2-m3
  (Apache 2.0), downloaded by `prepare`, not held here. Answers in `results/`
  were written by Claude Sonnet 5.5 and Claude Haiku 5.5.

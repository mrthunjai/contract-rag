# Contract search

Retrieval over public commercial contracts, with every design choice backed by a
measurement on contracts that were never used for tuning. An MCP server will sit on
top so any AI assistant can use it.

**Status:** stages 1 to 3 of 6 are done. Stages 1 and 2: data, scorer, two ways of cutting contracts into passages, keyword search and embedding search, all measured on the tuning contracts (`docs/log.md` has the tables). Stage 3: one setup was chosen on the tuning contracts, committed, and then scored once on the 139 test contracts. It found 63.9% of the marked text within 2,000 characters (95% interval 60.4 to 67.4; 1,224 questions). `docs/log.md` has the full table, `docs/decision_record.md` the choices and what was rejected on one page, and `docs/misses.md` ten failures and why each happened.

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
- `tests/`: checks that run on a tiny made-up data folder.
- `contract_search/misses.py`: shows ten randomly drawn tuning misses and where each went wrong.
- `docs/log.md`: dated log of what was tried, the numbers and the decisions.
- `docs/decision_record.md`: the chosen setup, the alternatives rejected and the limits, on one page.
- `docs/misses.md`: ten misses explained, and the same breakdown across all misses.

## Data and attribution

- **CUAD**, The Atticus Project, CC BY 4.0. 510 commercial contracts from public
  SEC filings, labelled by lawyers. https://www.atticusprojectai.org/cuad
- **LegalBench-RAG**, ZeroEntropy, code under the MIT licence. Questions with the
  exact supporting text marked. https://github.com/zeroentropy-ai/legalbenchrag

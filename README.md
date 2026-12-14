# Contract search

Retrieval over public commercial contracts, with every design choice backed by a
measurement on contracts that were never used for tuning. An MCP server will sit on
top so any AI assistant can use it.

**Status:** stage 1 of 6 (data and scorer) is built. Only a random baseline has been measured; no retriever exists yet.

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

## Layout

- `contract_search/data.py`: loads the questions and the contract text.
- `contract_search/inspect_data.py`: prints what the data looks like.
- `contract_search/split.py`: fixes the test contracts in `splits/test_contracts.txt`.
- `contract_search/scoring.py`: the match rule (`docs/match_rule.md` has the reasons).
- `contract_search/baseline.py`: the random baseline every retriever must beat.
- `tests/`: checks that run on a tiny made-up data folder.
- `docs/log.md`: dated log of what was tried, the numbers and the decisions.

## Data and attribution

- **CUAD**, The Atticus Project, CC BY 4.0. 510 commercial contracts from public
  SEC filings, labelled by lawyers. https://www.atticusprojectai.org/cuad
- **LegalBench-RAG**, ZeroEntropy, code under the MIT licence. Questions with the
  exact supporting text marked. https://github.com/zeroentropy-ai/legalbenchrag

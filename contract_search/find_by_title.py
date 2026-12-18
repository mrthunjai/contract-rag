"""Fix 1 check: step 1 on the CUAD tuning questions, whole question against title only.

    .venv/bin/python -m contract_search.find_by_title

Tuning questions only. Prints how often keyword and embedding search pick the
right contract each way (docs/log.md, 18 December 2026).
"""

from pathlib import Path
from contract_search import chosen
from contract_search.choose import Searcher, _not_saved
from contract_search.compare import Corpus
from contract_search.data import load_questions
from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
from contract_search.inspect_data import split_query
from contract_search.intervals import interval
from contract_search.split import contracts_in, load_test_contracts, split_questions


def main() -> None:
    qs = load_questions(Path("data/benchmarks/cuad.json"))
    tuning, _ = split_questions(qs, load_test_contracts())
    corpus = Corpus(Path("data/corpus"), contracts_in(qs), chosen.CUTTING, chosen.SIZE, "keyword")
    vectors = passage_vectors(corpus.texts, _not_saved, Path("cache") / f"{chosen.CUTTING}-{chosen.SIZE}.npz")
    model = Model()
    texts = sorted({t for q in tuning for t in (q.query, split_query(q.query)[0])})
    searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries, dict(zip(texts, model.queries(texts)))))
    contracts = [q.contracts[0] for q in tuning]
    results = {}
    for by in ("keyword", "embedding"):
        for label in ("whole", "title"):
            right = []
            for q in tuning:
                text = q.query if label == "whole" else split_query(q.query)[0]
                right.append(1.0 if searcher.find_contract(text, by) == q.contracts[0] else 0.0)
            results[(by, label)] = right
            share, low, high = interval(right, contracts)
            print(f"{by:<10}{label:<6} step 1 right {share:.1%} [{low:.1%}, {high:.1%}]")
    gap = [a - b for a, b in zip(results[("keyword", "title")], results[("keyword", "whole")])]
    g, l, h = interval(gap, contracts)
    print(f"keyword title minus whole: {g:+.1%} [{l:+.1%}, {h:+.1%}]  (questions {len(tuning)})")


if __name__ == "__main__":
    main()

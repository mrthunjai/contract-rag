"""Fix 2 check: step 2 options on long CUAD tuning contracts.

    .venv/bin/python -m contract_search.long_depth [MIN_CHARACTERS] [OUT_FILE]

Tuning questions about contracts of at least MIN_CHARACTERS (default 100,000).
The right contract is given, so only step 2 is measured. Each question's top
passages are scored by the reranker once and the scores are reused for every
depth (docs/log.md, 18 December 2026).
"""

import json
import sys
import time
from pathlib import Path
from contract_search import chosen
from contract_search.choose import Searcher, _not_saved, recalls, hits
from contract_search.compare import Corpus
from contract_search.data import load_questions, read_contract
from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
from contract_search.inspect_data import split_query
from contract_search.intervals import interval, excludes_zero
from contract_search.rerank import Reranker, reorder
from contract_search.scoring import BUDGETS, score_question
from contract_search.split import contracts_in, load_test_contracts, split_questions


def main() -> None:
    LONG = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
    OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("cache/long_depth.json")
    qs = load_questions(Path("data/benchmarks/cuad.json"))
    tuning, _ = split_questions(qs, load_test_contracts())
    length = {}
    group = []
    for q in tuning:
        c = q.contracts[0]
        if c not in length:
            length[c] = len(read_contract(Path("data/corpus"), c))
        if length[c] >= LONG:
            group.append(q)
    corpus = Corpus(Path("data/corpus"), contracts_in(qs), chosen.CUTTING, chosen.SIZE, "keyword")
    vectors = passage_vectors(corpus.texts, _not_saved, Path("cache") / f"{chosen.CUTTING}-{chosen.SIZE}.npz")
    model = Model()
    actuals = sorted({split_query(q.query)[1] for q in group})
    searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries, dict(zip(actuals, model.queries(actuals)))))
    reranker = Reranker(chosen.RERANKER)
    DEPTHS = (0, 25, 50, 100)
    rows = {f"{inside}-{d}": [] for inside in ("embedding", "both") for d in DEPTHS}
    started = time.time()
    for i, q in enumerate(group):
        actual = split_query(q.query)[1]
        contract = q.contracts[0]
        rankings = {inside: searcher.search_inside(actual, contract, inside) for inside in ("embedding", "both")}
        need = list(dict.fromkeys(n for r in rankings.values() for n in r[:100]))
        score = dict(zip(need, reranker.scores([(actual, corpus.texts[n]) for n in need])))
        for inside, ranking in rankings.items():
            for d in DEPTHS:
                order = reorder(ranking, [score[n] for n in ranking[:d]], d) if d else ranking
                retrieved = [corpus.passages[n] for n in order]
                rows[f"{inside}-{d}"].append([
                    (s.found_chars, s.marked_chars)
                    for s in (score_question(q, retrieved, b) for b in BUDGETS)
                ])
        if i % 50 == 0:
            print(f"{i}/{len(group)} {time.time() - started:.0f}s", flush=True)
    contracts = [q.contracts[0] for q in group]
    json.dump({"long": LONG, "contracts": contracts, "rows": rows}, open(OUT, "w"))
    print(f"{len(group)} questions, {len(set(contracts))} contracts >= {LONG:,} characters; right contract given")
    base = recalls(rows["embedding-25"])
    for name, r in rows.items():
        rec = recalls(r)
        s, lo, hi = interval(rec, contracts)
        g, glo, ghi = interval([a - b for a, b in zip(rec, base)], contracts)
        at5 = sum(recalls(r, BUDGETS[-1])) / len(r)
        print(f"{name:<14} recall {s:.1%} [{lo:.1%}, {hi:.1%}]  vs current {g:+.1%} [{glo:+.1%}, {ghi:+.1%}] {'real' if excludes_zero(glo, ghi) else 'may be chance'}  at 5,000: {at5:.1%}")


if __name__ == "__main__":
    main()

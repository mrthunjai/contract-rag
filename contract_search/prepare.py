"""One-time preparation for the chosen setup and the MCP server.

    .venv/bin/python -m contract_search.prepare

Downloads the two models into models/ and saves a vector for every passage of
every contract under cache/. After this nothing is downloaded again: the
server and `search --full` only read what is on the machine.

- BAAI/bge-small-en-v1.5, the embedding model (133 MB, MIT licence).
- BAAI/bge-reranker-v2-m3, the reranker (2.3 GB, Apache 2.0).
- cache/sentences-500.npz, the passage vectors (about 120 MB), which take
  several minutes to compute.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from contract_search import chosen
from contract_search.rerank import RERANKERS

ROOT = Path(__file__).resolve().parent.parent
EMBEDDING = "BAAI/bge-small-en-v1.5"


def _model_folder(models: Path, name: str) -> Path:
    # Where the Hugging Face library keeps a downloaded model.
    return models / ("models--" + name.replace("/", "--"))


def vectors_file(root: Path) -> Path:
    return root / "cache" / f"{chosen.CUTTING}-{chosen.SIZE}.npz"


def missing(root: Path) -> list[str]:
    """What the chosen setup needs that is not on this machine yet."""
    lacking = []
    for name in (EMBEDDING, RERANKERS[chosen.RERANKER][0]):
        if not _model_folder(root / "models", name).exists():
            lacking.append(f"the model {name}")
    if not vectors_file(root).exists():
        lacking.append("the saved passage vectors")
    return lacking


def packages_missing() -> str | None:
    """A sentence saying which packages to install, or None when they are there."""
    import importlib.util

    lacking = [name for name in ("sentence_transformers", "numpy") if importlib.util.find_spec(name) is None]
    if not lacking:
        return None
    return (
        "This needs packages that are not installed (" + ", ".join(lacking) + "). "
        "See 'The full setup' in the README, and run it with .venv/bin/python."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    if not (args.data / "benchmarks" / "cuad.json").exists():
        raise SystemExit(f"No data under {args.data}. See 'Get the data' in the README.")
    if reason := packages_missing():
        raise SystemExit(reason)

    from contract_search.compare import Corpus
    from contract_search.data import load_questions
    from contract_search.embedding import Model, passage_vectors
    from contract_search.rerank import Reranker
    from contract_search.split import contracts_in

    started = time.perf_counter()
    lacking = missing(ROOT)
    print("To do: " + ("; ".join(lacking) if lacking else "nothing, everything is already here") + ".")
    contracts = contracts_in(load_questions(args.data / "benchmarks" / "cuad.json"))
    corpus = Corpus(args.data / "corpus", contracts, chosen.CUTTING, chosen.SIZE, "keyword")
    print(f"{len(contracts)} contracts cut into {len(corpus.texts):,} passages.")
    model = Model(ROOT / "models")
    vectors = passage_vectors(corpus.texts, model.passages, vectors_file(ROOT))
    print(f"Passage vectors: {len(vectors):,} saved in {vectors_file(ROOT).relative_to(ROOT)}.")
    reranker = Reranker(chosen.RERANKER, ROOT / "models")
    reranker.scores([("Which law governs?", "This Agreement is governed by the laws of Ohio.")])
    print(f"Reranker {RERANKERS[chosen.RERANKER][0]} loaded and tried once.")
    print(f"Ready, in {time.perf_counter() - started:.0f} seconds.")


if __name__ == "__main__":
    main()

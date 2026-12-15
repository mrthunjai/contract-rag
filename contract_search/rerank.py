"""Reranking: a second, slower look at the best candidates.

The embedding model never reads the question and a passage together. It turns
each into numbers on its own and compares the numbers. That is fast, because
the passages are done ahead of time, but detail is lost.

A reranker (the technical name is "cross-encoder") reads the question and one
passage side by side and gives one score for how well that passage answers
the question. It is more careful and far slower, because nothing can be done
ahead of time: every question-passage pair has to be read. So it is used only
on the first search's best few passages, called the depth here:

1. The fast search ranks the passages.
2. The reranker scores the first `depth` of them and puts those in its own
   order. Everything after stays where the fast search put it.

Three models can be used (RERANKERS below). None was trained on contracts as
far as its model card says. A reranker trained on CUAD itself exists and is
deliberately left out: it has seen the contracts this project tests on.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

# name used here -> (model on Hugging Face, exact published version). The
# version is fixed so a later change to a model cannot move the numbers.
RERANKERS = {
    # Apache 2.0, 23 million parameters, 91 MB. Trained on web search questions.
    "minilm": (
        "cross-encoder/ms-marco-MiniLM-L6-v2",
        "233902d25c440f23af6f7d6e94d2946bac0bee0a",
    ),
    # Apache 2.0, 149 million parameters, 598 MB.
    "gte-modernbert": (
        "Alibaba-NLP/gte-reranker-modernbert-base",
        "f7481e6055501a30fb19d090657df9ec1f79ab2c",
    ),
    # Apache 2.0, 568 million parameters, 2.3 GB.
    "bge-v2-m3": (
        "BAAI/bge-reranker-v2-m3",
        "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
    ),
}
DEFAULT = "minilm"
BATCH = 64

# How many of the first search's passages the reranker reads.
DEPTHS = (10, 25, 50)


class Reranker:
    """A reranking model, downloaded into `folder` the first time it is used.

    Every model is limited to 512 tokens for question and passage together,
    which is far more than a 500-character passage needs.
    """

    def __init__(self, name: str = DEFAULT, folder: Path = Path("models")) -> None:
        from sentence_transformers import CrossEncoder

        model, revision = RERANKERS[name]
        self.name = name
        self._model = CrossEncoder(
            model, revision=revision, cache_folder=str(folder), max_length=512
        )

    def scores(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        """One score per (question, passage) pair; higher means a better answer."""
        if not pairs:
            return []
        found = self._model.predict(
            list(pairs), batch_size=BATCH, show_progress_bar=False
        )
        return [float(score) for score in found]


def reorder(ranking: Sequence[int], scores: Sequence[float], depth: int) -> list[int]:
    """Put the first `depth` passages of `ranking` in the reranker's order.

    `scores[i]` is the reranker's score for `ranking[i]`; only the first
    `depth` are used. Equal scores keep the first search's order. Passages
    beyond `depth` keep their places.
    """
    if depth < 0:
        raise ValueError("depth cannot be negative")
    head = list(ranking[:depth])
    if len(scores) < len(head):
        raise ValueError("a score is needed for each of the passages to reorder")
    order = sorted(range(len(head)), key=lambda place: (-scores[place], place))
    return [head[place] for place in order] + list(ranking[depth:])

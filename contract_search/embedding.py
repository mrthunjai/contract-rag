"""Embedding search: find passages by meaning rather than by shared words.

An embedding model turns a piece of text into a list of numbers (here 384 of
them), called a vector. The model was trained so that texts with similar
meaning get similar vectors, even when they share no words: "most favored
nation" and "terms no less favourable than those given to any other customer"
should land close together.

Search is then simple:

1. Once, ahead of time: turn every passage into a vector.
2. For a question: turn it into a vector the same way, and score every
   passage by how closely its vector points in the same direction as the
   question's. That score is the "cosine similarity"; 1 means the same
   direction. Every vector here is scaled to length 1, which makes the score a
   plain sum of products (a "dot product").

This file needs numpy and sentence-transformers (see README.md); keyword
search does not.

Model: BAAI/bge-small-en-v1.5 (MIT licence, 33 million parameters, 133 MB,
reads at most 512 tokens, about 2,000 characters). Its model card says to put
a fixed instruction in front of questions, and nothing in front of passages.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
# The exact published version, so a later change to the model cannot move the numbers.
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
BATCH = 64

Encode = Callable[[list[str]], np.ndarray]


class Model:
    """The embedding model, downloaded into `folder` the first time it is used."""

    def __init__(self, folder: Path = Path("models")) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(
            MODEL, revision=REVISION, cache_folder=str(folder)
        )

    def _encode(self, texts: list[str], instruction: str | None) -> np.ndarray:
        vectors = self._model.encode(
            texts,
            prompt=instruction,
            batch_size=BATCH,
            normalize_embeddings=True,
            show_progress_bar=len(texts) > 5_000,
        )
        return np.asarray(vectors, dtype=np.float32)

    def passages(self, texts: list[str]) -> np.ndarray:
        """One vector of length 1 per passage."""
        return self._encode(texts, None)

    def queries(self, texts: list[str]) -> np.ndarray:
        """One vector of length 1 per question, with the model's instruction in front."""
        return self._encode(texts, QUERY_INSTRUCTION)


def fingerprint(texts: Iterable[str]) -> str:
    """A short code that changes if the model or any passage text changes."""
    digest = hashlib.sha256(f"{MODEL}@{REVISION}".encode())
    for text in texts:
        digest.update(b"\x00")
        digest.update(text.encode("utf-8"))
    return digest.hexdigest()


def passage_vectors(
    texts: Sequence[str], encode: Encode, cache_file: Path | None = None
) -> np.ndarray:
    """Vectors for every passage, reusing a saved copy when the passages are the same.

    Embedding the whole collection takes minutes, so the result is saved. The
    saved copy is used only if its fingerprint matches these exact passages.
    """
    code = fingerprint(texts)
    if cache_file is not None and cache_file.exists():
        with np.load(cache_file) as saved:
            if str(saved["fingerprint"]) == code:
                return saved["vectors"]
    vectors = encode(list(texts))
    if cache_file is not None:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "wb") as handle:
            np.savez(handle, vectors=vectors, fingerprint=np.array(code))
    return vectors


class EmbeddingIndex:
    """Passage vectors ready to search. Passages are known by their position."""

    def __init__(
        self,
        vectors: np.ndarray,
        encode_queries: Encode,
        known: dict[str, np.ndarray] | None = None,
    ) -> None:
        """`known` is questions that were already embedded, mapped to their vectors."""
        self.vectors = np.asarray(vectors, dtype=np.float32)
        self.size = len(self.vectors)
        self._encode_queries = encode_queries
        self._known: dict[str, np.ndarray] = dict(known or {})

    def prepare(self, queries: Iterable[str]) -> None:
        """Embed many questions in one go, which is much faster than one by one."""
        new = sorted(set(queries) - self._known.keys())
        if new:
            self._known.update(zip(new, self._encode_queries(new)))

    def search(
        self, query: str, top: int, first: int = 0, last: int | None = None
    ) -> list[tuple[int, float]]:
        """The `top` best passages as (position, score), best first.

        `first` and `last` limit the search to passages first..last-1. Unlike
        keyword search, every passage gets a score, so something is always
        returned. Equal scores go to the earlier passage.
        """
        if last is None:
            last = self.size
        self.prepare([query])
        scores = self.vectors[first:last] @ self._known[query]
        best = np.argsort(-scores, kind="stable")[:top]
        return [(first + int(number), float(scores[number])) for number in best]

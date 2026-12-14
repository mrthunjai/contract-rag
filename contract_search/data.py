"""Load the LegalBench-RAG questions and the contract text they point into.

Layout expected under the data folder (see README.md for how to get it):

    data/corpus/cuad/<contract>.txt     one plain-text file per contract
    data/benchmarks/cuad.json           {"tests": [{"query": ..., "snippets": [...]}]}

Each snippet is {"file_path": "cuad/<contract>.txt", "span": [start, end]}.
The span is a pair of character offsets into that file: text[start:end] is the
passage a lawyer marked as the answer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Span:
    """One marked answer passage: characters [start, end) of one contract file."""

    file_path: str
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class Question:
    """One benchmark question and every passage that answers it."""

    query: str
    spans: tuple[Span, ...]

    @property
    def contracts(self) -> tuple[str, ...]:
        """The contract files this question's answers come from, without repeats."""
        return tuple(dict.fromkeys(span.file_path for span in self.spans))


def read_contract(corpus_dir: Path, file_path: str) -> str:
    """Return one contract's text exactly as the benchmark's offsets expect it.

    The offsets were produced from text read in Python's default text mode,
    which turns every "\\r\\n" into "\\n". Reading the bytes and decoding them
    yourself would keep the "\\r" characters and shift every offset after the
    first Windows line ending, so this function is the only place a contract
    should be read.
    """
    with open(corpus_dir / file_path, encoding="utf-8") as handle:
        return handle.read()


def list_contracts(corpus_dir: Path, subset: str = "cuad") -> list[str]:
    """Return every contract file in one subset, as sorted paths relative to corpus_dir."""
    folder = corpus_dir / subset
    return sorted(
        path.relative_to(corpus_dir).as_posix()
        for path in folder.rglob("*.txt")
        if path.is_file()
    )


def load_questions(benchmark_file: Path) -> list[Question]:
    """Read one benchmark file into Question objects, in file order."""
    with open(benchmark_file, encoding="utf-8") as handle:
        raw = json.load(handle)

    questions = []
    for test in raw["tests"]:
        spans = tuple(
            Span(
                file_path=snippet["file_path"],
                start=int(snippet["span"][0]),
                end=int(snippet["span"][1]),
            )
            for snippet in test["snippets"]
        )
        questions.append(Question(query=test["query"], spans=spans))
    return questions


def span_text(corpus_dir: Path, span: Span) -> str:
    """Return the marked passage for one span."""
    return read_contract(corpus_dir, span.file_path)[span.start : span.end]

"""Checks for the loader, run on a tiny made-up data folder.

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from contract_search.data import (
    Span,
    list_contracts,
    load_questions,
    read_contract,
    span_text,
)
from contract_search.inspect_data import find_bad_spans, finding_words, split_query

# The second contract has Windows line endings and non-ASCII text on purpose:
# offsets only line up when the file is read the way read_contract reads it.
SUPPLY = "SUPPLY AGREEMENT\n\n1. Term. This Agreement expires on 31 December 2030.\n"
LICENCE_ON_DISK = (
    "ACORDO DE LICENÇA\r\n\r\n"
    "2. Lei aplicável. Este acordo é regido pelas leis de São Paulo.\r\n"
)
LICENCE_AS_READ = LICENCE_ON_DISK.replace("\r\n", "\n")


def span_of(text: str, passage: str) -> list[int]:
    start = text.index(passage)
    return [start, start + len(passage)]


class LoaderTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.data = Path(self._tmp.name)
        corpus = self.data / "corpus" / "cuad"
        corpus.mkdir(parents=True)
        (corpus / "supply.txt").write_bytes(SUPPLY.encode("utf-8"))
        (corpus / "licença.txt").write_bytes(LICENCE_ON_DISK.encode("utf-8"))

        self.expiry = "This Agreement expires on 31 December 2030."
        self.law = "Este acordo é regido pelas leis de São Paulo."
        benchmark = {
            "tests": [
                {
                    "query": "Consider the Supply Agreement; What is the expiration date of this contract?",
                    "snippets": [
                        {
                            "file_path": "cuad/supply.txt",
                            "span": span_of(SUPPLY, self.expiry),
                        }
                    ],
                    "tags": [],
                },
                {
                    "query": "Consider the Acordo de Licença; What is the governing law for this contract?",
                    "snippets": [
                        {
                            "file_path": "cuad/licença.txt",
                            "span": span_of(LICENCE_AS_READ, self.law),
                        }
                    ],
                },
            ]
        }
        benchmarks = self.data / "benchmarks"
        benchmarks.mkdir()
        (benchmarks / "cuad.json").write_text(
            json.dumps(benchmark, ensure_ascii=False), encoding="utf-8"
        )
        self.corpus_dir = self.data / "corpus"
        self.questions = load_questions(benchmarks / "cuad.json")

    def test_lists_contracts_sorted_and_relative(self) -> None:
        self.assertEqual(
            list_contracts(self.corpus_dir),
            ["cuad/licença.txt", "cuad/supply.txt"],
        )

    def test_loads_every_question_with_its_spans(self) -> None:
        self.assertEqual(len(self.questions), 2)
        first = self.questions[0]
        self.assertTrue(first.query.startswith("Consider the Supply Agreement; "))
        self.assertEqual(first.contracts, ("cuad/supply.txt",))
        self.assertEqual(first.spans[0].length, len(self.expiry))

    def test_span_text_returns_the_marked_passage(self) -> None:
        self.assertEqual(
            span_text(self.corpus_dir, self.questions[0].spans[0]), self.expiry
        )

    def test_offsets_hold_with_windows_line_endings_and_accents(self) -> None:
        self.assertEqual(
            read_contract(self.corpus_dir, "cuad/licença.txt"), LICENCE_AS_READ
        )
        self.assertEqual(
            span_text(self.corpus_dir, self.questions[1].spans[0]), self.law
        )

    def test_split_query_separates_title_from_question(self) -> None:
        self.assertEqual(
            split_query(self.questions[1].query),
            ("Acordo de Licença", "What is the governing law for this contract?"),
        )
        self.assertEqual(split_query("No pattern here"), (None, "No pattern here"))

    def test_step_1_searches_with_the_title_when_there_is_one(self) -> None:
        self.assertEqual(
            finding_words("Consider the Acordo de Licença; Which law applies?"),
            "Acordo de Licença",
        )
        self.assertEqual(finding_words("Which law applies?"), "Which law applies?")

    def test_split_query_also_reads_the_contractnli_wording(self) -> None:
        self.assertEqual(
            split_query("Consider São Paulo Ltda's Mutual NDA; Is it one-sided?"),
            ("São Paulo Ltda's Mutual NDA", "Is it one-sided?"),
        )
        self.assertEqual(
            split_query("Consider this; no title"), ("this", "no title")
        )
        self.assertEqual(
            split_query("Consider carefully what it says"),
            (None, "Consider carefully what it says"),
        )

    def test_bad_spans_are_reported(self) -> None:
        lengths = {"cuad/supply.txt": len(SUPPLY)}
        good = self.questions[0]
        self.assertEqual(find_bad_spans([good], lengths), [])

        broken = type(good)(
            query="q",
            spans=(
                Span("cuad/supply.txt", 10, 10),
                Span("cuad/supply.txt", 0, len(SUPPLY) + 1),
                Span("cuad/missing.txt", 0, 5),
            ),
        )
        reasons = [reason for reason, _ in find_bad_spans([broken], lengths)]
        self.assertEqual(
            reasons,
            [
                "empty or reversed",
                "runs past the end of the file",
                "file missing from corpus",
            ],
        )


if __name__ == "__main__":
    unittest.main()

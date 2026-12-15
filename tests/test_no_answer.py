"""Hand-worked cases for building no-answer questions from a made-up labels file."""

import csv
import tempfile
import unittest
from pathlib import Path

from contract_search.data import Question, Span
from contract_search.no_answer import (
    COLUMN_QUESTIONS,
    NoAnswerQuestion,
    candidates,
    check,
    contract_file,
    draw,
    load_labels,
    titles,
)

LAW = "What is the governing law for this contract?"
AUDIT = "What are the audit rights under this contract?"


def write_labels(folder: Path, rows: dict[str, dict[str, str]]) -> Path:
    """A labels file where every clause type is "[]" unless a row says otherwise."""
    path = folder / "master_clauses.csv"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, ["Filename", *COLUMN_QUESTIONS, "Governing Law-Answer"])
        writer.writeheader()
        for filename, filled in rows.items():
            writer.writerow(
                {"Filename": filename, **dict.fromkeys(COLUMN_QUESTIONS, "[]"), **filled}
            )
    return path


def question(contract: str, title: str, text: str) -> Question:
    return Question(f"Consider the {title}; {text}", (Span(contract, 0, 10),))


class LoadLabels(unittest.TestCase):
    def test_counts_the_labelled_passages_for_each_clause_type(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_labels(
                Path(folder),
                {
                    "Acme Supply.pdf": {"Governing Law": "['laws of Ohio', 'courts of Ohio']"},
                    "São Paulo Licença.PDF": {"Audit Rights": '["Licensee\'s books"]'},
                },
            )
            labels = load_labels(path)
        self.assertEqual(labels["cuad/Acme Supply.txt"]["Governing Law"], 2)
        self.assertEqual(labels["cuad/Acme Supply.txt"]["Audit Rights"], 0)
        self.assertEqual(labels["cuad/São Paulo Licença.txt"]["Audit Rights"], 1)
        self.assertEqual(len(labels["cuad/Acme Supply.txt"]), 35)

    def test_a_cell_that_is_not_a_list_of_text_is_refused(self):
        for bad in ("__import__('os').getcwd()", "{'a': 1}", "[1, 2]", "['open"):
            with self.subTest(bad), tempfile.TemporaryDirectory() as folder:
                path = write_labels(Path(folder), {"Acme.pdf": {"Insurance": bad}})
                with self.assertRaises(ValueError):
                    load_labels(path)

    def test_a_file_without_the_expected_columns_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "other.csv"
            path.write_text("Filename,Governing Law\nAcme.pdf,[]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_labels(path)

    def test_contract_file_follows_the_benchmark_naming(self):
        self.assertEqual(contract_file("Acme Supply.pdf"), "cuad/Acme Supply.txt")
        self.assertEqual(contract_file("ACME.PDF"), "cuad/ACME.txt")


class Candidates(unittest.TestCase):
    def setUp(self):
        self.questions = [
            question("cuad/Acme.txt", "Supply Agreement between Acme and Bolt", LAW),
            question("cuad/Zeta.txt", "License Agreement between Zeta and Yarn", LAW),
            question("cuad/Zeta.txt", "License Agreement between Zeta and Yarn", AUDIT),
        ]
        empty = dict.fromkeys(COLUMN_QUESTIONS, 0)
        self.labels = {
            "cuad/Acme.txt": {**empty, "Governing Law": 1},
            "cuad/Zeta.txt": {**empty, "Governing Law": 1, "Audit Rights": 2},
            "cuad/NotInBenchmark.txt": empty,
        }

    def test_titles_are_taken_from_the_benchmark_questions(self):
        self.assertEqual(
            titles(self.questions),
            {
                "cuad/Acme.txt": "Supply Agreement between Acme and Bolt",
                "cuad/Zeta.txt": "License Agreement between Zeta and Yarn",
            },
        )

    def test_one_question_for_each_clause_type_labelled_empty(self):
        found = candidates(self.labels, self.questions)
        self.assertEqual(len(found), 34 + 33)  # Acme has 1 labelled type, Zeta 2
        self.assertEqual({q.contract for q in found}, {"cuad/Acme.txt", "cuad/Zeta.txt"})
        self.assertIn(
            NoAnswerQuestion(
                "Consider the Supply Agreement between Acme and Bolt; " + AUDIT,
                "cuad/Acme.txt",
                "Audit Rights",
            ),
            found,
        )

    def test_a_clause_type_with_a_label_is_never_a_no_answer_question(self):
        found = candidates(self.labels, self.questions)
        self.assertNotIn(("cuad/Zeta.txt", "Audit Rights"), {(q.contract, q.column) for q in found})
        self.assertNotIn(("cuad/Acme.txt", "Governing Law"), {(q.contract, q.column) for q in found})

    def test_a_contract_missing_from_the_labels_gets_no_questions(self):
        del self.labels["cuad/Acme.txt"]
        found = candidates(self.labels, self.questions)
        self.assertEqual({q.contract for q in found}, {"cuad/Zeta.txt"})

    def test_check_counts_disagreements_with_the_benchmark(self):
        self.assertEqual(check(self.labels, self.questions).asked_but_labelled_empty, 0)
        self.labels["cuad/Zeta.txt"]["Audit Rights"] = 0  # asked in the benchmark
        del self.labels["cuad/Acme.txt"]
        result = check(self.labels, self.questions)
        self.assertEqual(
            (result.contracts, result.contracts_without_labels, result.asked_but_labelled_empty),
            (2, 1, 1),
        )


class Draw(unittest.TestCase):
    def setUp(self):
        self.available = [
            NoAnswerQuestion(f"Consider the A; {text}", "cuad/A.txt", column)
            for column, text in list(COLUMN_QUESTIONS.items())[:10]
        ] + [NoAnswerQuestion("Consider the B; q", "cuad/B.txt", "Insurance")]

    def test_draws_the_wanted_number_for_each_contract(self):
        drawn = draw(self.available, {"cuad/A.txt": 3, "cuad/B.txt": 1})
        self.assertEqual([q.contract for q in drawn].count("cuad/A.txt"), 3)
        self.assertEqual([q.contract for q in drawn].count("cuad/B.txt"), 1)
        self.assertEqual(len(set(drawn)), 4)

    def test_a_contract_with_too_few_gives_all_it_has(self):
        drawn = draw(self.available, {"cuad/B.txt": 5, "cuad/C.txt": 2})
        self.assertEqual(drawn, [self.available[-1]])

    def test_the_same_seed_gives_the_same_draw_whatever_the_input_order(self):
        wanted = {"cuad/A.txt": 4, "cuad/B.txt": 1}
        first = draw(self.available, wanted, seed=7)
        self.assertEqual(first, draw(list(reversed(self.available)), wanted, seed=7))
        self.assertNotEqual(first, draw(self.available, wanted, seed=8))


if __name__ == "__main__":
    unittest.main()

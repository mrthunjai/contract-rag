"""Checks for the tuning/test split.

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from contract_search.baseline import WINDOW, random_passages
from contract_search.data import Question, Span
from contract_search.split import (
    choose_test_contracts,
    contracts_in,
    load_test_contracts,
    save_test_contracts,
    split_questions,
)

CONTRACTS = [f"cuad/contract {number:02d}.txt" for number in range(19)] + [
    "cuad/LECLANCHÉ S.A. - acordo de licença.txt"
]


def question_about(contract: str) -> Question:
    return Question(f"Consider {contract}; q?", (Span(contract, 0, 10),))


class ChooseTest(unittest.TestCase):
    def test_takes_the_requested_share(self) -> None:
        chosen = choose_test_contracts(CONTRACTS, test_share=0.3, seed=0)
        self.assertEqual(len(chosen), 6)
        self.assertEqual(len(set(chosen)), 6)
        self.assertTrue(set(chosen) <= set(CONTRACTS))

    def test_same_seed_same_choice_whatever_the_input_order(self) -> None:
        first = choose_test_contracts(CONTRACTS, seed=0)
        second = choose_test_contracts(list(reversed(CONTRACTS)), seed=0)
        self.assertEqual(first, second)

    def test_different_seed_different_choice(self) -> None:
        self.assertNotEqual(
            choose_test_contracts(CONTRACTS, seed=0),
            choose_test_contracts(CONTRACTS, seed=1),
        )


class SaveAndLoadTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "splits" / "test_contracts.txt"

    def test_round_trip_keeps_accented_names(self) -> None:
        chosen = ["cuad/LECLANCHÉ S.A. - acordo de licença.txt", "cuad/contract 03.txt"]
        save_test_contracts(self.path, chosen)
        self.assertEqual(load_test_contracts(self.path), frozenset(chosen))

    def test_an_existing_split_is_never_overwritten(self) -> None:
        save_test_contracts(self.path, ["cuad/contract 01.txt"])
        with self.assertRaises(FileExistsError):
            save_test_contracts(self.path, ["cuad/contract 02.txt"])
        self.assertEqual(
            load_test_contracts(self.path), frozenset(["cuad/contract 01.txt"])
        )


class SplitQuestionsTest(unittest.TestCase):
    def test_every_question_lands_in_exactly_one_group(self) -> None:
        questions = [question_about(contract) for contract in CONTRACTS for _ in "ab"]
        self.assertEqual(contracts_in(questions), sorted(CONTRACTS))
        test_contracts = frozenset(choose_test_contracts(CONTRACTS))
        tuning, test = split_questions(questions, test_contracts)

        self.assertEqual(len(tuning) + len(test), len(questions))
        self.assertEqual(len(test), 2 * len(test_contracts))
        self.assertTrue(set(contracts_in(test)) == set(test_contracts))
        self.assertFalse(set(contracts_in(tuning)) & set(test_contracts))

    def test_a_question_across_both_groups_is_rejected(self) -> None:
        straddling = Question(
            "q", (Span(CONTRACTS[0], 0, 10), Span(CONTRACTS[1], 0, 10))
        )
        with self.assertRaises(ValueError):
            split_questions([straddling], frozenset([CONTRACTS[0]]))


class RandomPassagesTest(unittest.TestCase):
    def test_passages_stay_inside_their_contract(self) -> None:
        lengths = {"cuad/short.txt": 120, "cuad/long.txt": 40_000}
        passages = random_passages(
            random.Random(0), list(lengths), lengths, budget=5_000
        )
        self.assertGreaterEqual(sum(p.length for p in passages), 5_000)
        for passage in passages:
            self.assertGreaterEqual(passage.start, 0)
            self.assertLessEqual(passage.end, lengths[passage.file_path])
            self.assertLessEqual(passage.length, WINDOW)
            self.assertGreater(passage.length, 0)


if __name__ == "__main__":
    unittest.main()

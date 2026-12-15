"""Hand-worked cases for choosing which questions an answer run asks."""

import unittest

from contract_search import chosen_answers
from contract_search.answer_run import (
    ARMS,
    MAIN_MODEL,
    arm_name,
    build_items,
    percent,
    points,
    sample_contracts,
    test_refusal,
)
from contract_search.ask import SONNET
from contract_search.data import Question, Span
from contract_search.no_answer import COLUMN_QUESTIONS
from contract_search.prompt import SIZES, WHOLE

LAW = "What is the governing law for this contract?"
AUDIT = "What are the audit rights under this contract?"


def question(contract: str, text: str, start: int = 0) -> Question:
    return Question(f"Consider the {contract} agreement; {text}", (Span(contract, start, start + 10),))


class SampleContracts(unittest.TestCase):
    def setUp(self):
        self.questions = [question(name, LAW) for name in "ABCDE"] + [question("A", AUDIT)]

    def test_draws_until_enough_questions_are_held(self):
        drawn = sample_contracts(self.questions, 3)
        held = sum(q.contracts[0] in drawn for q in self.questions)
        self.assertGreaterEqual(held, 3)
        without_last = sum(q.contracts[0] in drawn[:-1] for q in self.questions)
        self.assertLess(without_last, 3)

    def test_the_same_seed_gives_the_same_contracts(self):
        self.assertEqual(sample_contracts(self.questions, 3, 5), sample_contracts(self.questions, 3, 5))

    def test_a_smaller_sample_is_the_start_of_a_larger_one(self):
        small, large = sample_contracts(self.questions, 2), sample_contracts(self.questions, 4)
        self.assertEqual(large[: len(small)], small)

    def test_asking_for_more_than_exist_gives_every_contract(self):
        self.assertEqual(sorted(sample_contracts(self.questions, 99)), list("ABCDE"))


class BuildItems(unittest.TestCase):
    def test_each_contract_gets_as_many_no_answer_questions_as_answered_ones(self):
        questions = [question("A", LAW), question("A", AUDIT, 50), question("B", LAW)]
        empty = dict.fromkeys(COLUMN_QUESTIONS, 0)
        labels = {
            "A": {**empty, "Governing Law": 1, "Audit Rights": 1},
            "B": {**empty, "Governing Law": 1},
        }
        items = build_items(questions, labels, ["B", "A"])
        self.assertEqual([item.contract for item in items], ["B", "B", "A", "A", "A", "A"])
        self.assertEqual([bool(item.marked) for item in items], [True, False, True, True, False, False])
        self.assertEqual(items[3].marked, ((50, 60),))
        asked = {item.query for item in items if not item.marked}
        self.assertEqual(len(asked), 3)
        for query in asked:
            self.assertNotIn(LAW, query)
        self.assertTrue(all(q.startswith("Consider the ") for q in asked))


class ArmName(unittest.TestCase):
    def test_names_say_model_effort_and_text(self):
        self.assertEqual(arm_name(SONNET, "low", 2_000), "sonnet-5-5 | effort low | 2,000 characters")
        self.assertEqual(arm_name(SONNET, "high", WHOLE), "sonnet-5-5 | effort high | whole contract")


class Printing(unittest.TestCase):
    def test_a_rate_is_shown_as_a_percentage_with_its_interval(self):
        self.assertEqual(percent((0.412, 0.35, 0.4791)), "41.2% [35.0, 47.9]")
        self.assertEqual(percent(None), "-")

    def test_a_difference_is_shown_in_signed_points(self):
        self.assertEqual(points((-0.031, -0.07, 0.008)), "-3.1 [-7.0, +0.8]")


class TuningArms(unittest.TestCase):
    def test_the_main_model_is_run_at_every_size_and_the_whole_contract(self):
        shown = [size for model, _, size in ARMS["tuning"] if model == MAIN_MODEL]
        self.assertEqual(shown, [*SIZES, WHOLE])

    def test_each_model_uses_one_effort_so_the_rows_are_comparable(self):
        for model in {model for model, _, _ in ARMS["tuning"]}:
            self.assertEqual(len({e for m, e, _ in ARMS["tuning"] if m == model}), 1)


class TestRunGuard(unittest.TestCase):
    def test_a_tuning_run_may_start_with_uncommitted_changes(self):
        self.assertIsNone(test_refusal("tuning", "tuning", False, " M file.py"))
        self.assertIsNone(test_refusal("tuning", "pilot", True, ""))

    def test_the_test_run_may_start_only_clean_and_only_once(self):
        self.assertIsNone(test_refusal("test", "test", False, ""))
        self.assertIn("already exists", test_refusal("test", "test", True, ""))
        self.assertIn("uncommitted", test_refusal("test", "test", False, " M file.py"))

    def test_test_contracts_cannot_be_asked_with_tuning_arms_or_the_reverse(self):
        self.assertIsNotNone(test_refusal("test", "tuning", False, ""))
        self.assertIsNotNone(test_refusal("test", "pilot", False, ""))
        self.assertIsNotNone(test_refusal("tuning", "test", False, ""))

    def test_the_test_arms_are_the_chosen_size_and_the_whole_contract_for_both_models(self):
        self.assertEqual(
            ARMS["test"],
            [
                (chosen_answers.MAIN_MODEL, "low", chosen_answers.SIZE),
                (chosen_answers.MAIN_MODEL, "low", WHOLE),
                (chosen_answers.SECOND_MODEL, "low", chosen_answers.SIZE),
                (chosen_answers.SECOND_MODEL, "low", WHOLE),
            ],
        )
        self.assertEqual(chosen_answers.SIZE, 12_000)


if __name__ == "__main__":
    unittest.main()

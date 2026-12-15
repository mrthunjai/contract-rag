"""Hand-worked cases for choosing which questions an answer run asks."""

import unittest

from contract_search.answer_run import arm_name, build_items, sample_contracts
from contract_search.ask import SONNET
from contract_search.data import Question, Span
from contract_search.no_answer import COLUMN_QUESTIONS
from contract_search.prompt import WHOLE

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


if __name__ == "__main__":
    unittest.main()

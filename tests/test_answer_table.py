"""Hand-worked cases for the rates table and the size-choice rule."""

import unittest

from contract_search.answer_table import (
    Graded,
    choose_size,
    correct_flags,
    differences,
    gap,
    rates,
)
from contract_search.answers import (
    CORRECT,
    CORRECT_REFUSAL,
    MADE_UP,
    UNREADABLE,
    WRONG_REFUSAL,
    WRONG_TEXT,
)


def graded(contract, outcome, right_place=None):
    has_answer = outcome in (CORRECT, WRONG_TEXT, WRONG_REFUSAL)
    if right_place is None:
        right_place = outcome == CORRECT
    return Graded(contract, has_answer, outcome, right_place)


class RatesTable(unittest.TestCase):
    def test_each_rate_is_taken_over_its_own_questions(self):
        answers = [
            graded("A", CORRECT),
            graded("A", WRONG_TEXT, right_place=True),
            graded("B", WRONG_TEXT),
            graded("B", WRONG_REFUSAL),
            graded("A", MADE_UP),
            graded("B", CORRECT_REFUSAL),
            graded("B", CORRECT_REFUSAL),
            graded("B", CORRECT_REFUSAL),
        ]
        table = rates(answers)
        self.assertEqual((table.with_answer, table.without_answer), (4, 4))
        self.assertEqual(table.correct[0], 0.25)  # 1 of 4 with an answer
        self.assertEqual(table.right_place[0], 0.5)  # 2 of 4
        self.assertEqual(table.wrong_refusal[0], 0.25)  # 1 of 4
        self.assertEqual(table.made_up[0], 0.25)  # 1 of 4 without an answer
        self.assertEqual(table.unreadable, 0)

    def test_the_interval_contains_the_rate(self):
        answers = [graded(c, o) for c in "ABCDEF" for o in (CORRECT, WRONG_TEXT, CORRECT)]
        rate, low, high = rates(answers).correct
        self.assertAlmostEqual(rate, 2 / 3)
        self.assertLessEqual(low, rate)
        self.assertGreaterEqual(high, rate)

    def test_an_unreadable_reply_counts_as_neither_kind_of_success(self):
        # The grader marks every unreadable reply the same way; here one of each kind of question.
        answers = [Graded("A", True, UNREADABLE, False), Graded("A", False, UNREADABLE, False)]
        table = rates(answers)
        self.assertEqual((table.correct[0], table.made_up[0], table.unreadable), (0.0, 0.0, 2))

    def test_no_questions_of_a_kind_gives_no_rate(self):
        table = rates([graded("A", CORRECT)])
        self.assertIsNone(table.made_up)
        self.assertEqual(table.correct[0], 1.0)

    def test_correct_flags_keep_only_questions_with_an_answer(self):
        flags, contracts = correct_flags(
            [graded("A", CORRECT), graded("A", MADE_UP), graded("B", WRONG_REFUSAL)]
        )
        self.assertEqual((flags, contracts), ([1.0, 0.0], ["A", "B"]))


class Gap(unittest.TestCase):
    def test_each_rate_is_compared_on_its_own_questions(self):
        first = [graded("A", CORRECT), graded("B", CORRECT), graded("A", MADE_UP), graded("B", CORRECT_REFUSAL)]
        second = [graded("A", CORRECT), graded("B", WRONG_REFUSAL), graded("A", CORRECT_REFUSAL), graded("B", CORRECT_REFUSAL)]
        result = gap(first, second)
        self.assertEqual(result["correct"][0], 0.5)  # 2 of 2 against 1 of 2
        self.assertEqual(result["wrong refusal"][0], -0.5)  # 0 of 2 against 1 of 2
        self.assertEqual(result["made up"][0], 0.5)  # 1 of 2 against 0 of 2

    def test_an_arm_compared_with_itself_differs_by_nothing(self):
        arm = [graded(c, o) for c in "ABC" for o in (CORRECT, WRONG_TEXT, MADE_UP)]
        for value in gap(arm, arm).values():
            self.assertEqual(value, (0.0, 0.0, 0.0))

    def test_arms_over_different_questions_are_refused(self):
        with self.assertRaises(ValueError):
            gap([graded("A", CORRECT)], [graded("B", CORRECT)])


class ChooseSize(unittest.TestCase):
    """Twenty contracts, one question each, so a contract is right or wrong at each size."""

    contracts = [f"c{n:02d}" for n in range(20)]

    def flags(self, right: int) -> list[float]:
        return [1.0] * right + [0.0] * (20 - right)

    def test_equal_sizes_choose_the_smallest(self):
        by_size = {2_000: self.flags(10), 5_000: self.flags(10), 12_000: self.flags(10)}
        self.assertEqual(choose_size(by_size, self.contracts), 2_000)

    def test_a_clearly_worse_small_size_is_passed_over(self):
        # 2,000 gets 2 right, the others 18: the gap of 16 in 20 is far beyond chance.
        by_size = {2_000: self.flags(2), 5_000: self.flags(18), 12_000: self.flags(18)}
        gap, low, high = differences(by_size, self.contracts)[2_000]
        self.assertAlmostEqual(gap, -0.8)
        self.assertLess(high, 0)
        self.assertEqual(choose_size(by_size, self.contracts), 5_000)

    def test_when_every_smaller_size_is_clearly_worse_the_largest_is_chosen(self):
        by_size = {2_000: self.flags(2), 5_000: self.flags(3), 12_000: self.flags(18)}
        self.assertEqual(choose_size(by_size, self.contracts), 12_000)

    def test_a_small_gap_that_may_be_chance_does_not_rule_a_size_out(self):
        # One contract of twenty differs: the interval of the difference reaches zero.
        by_size = {2_000: self.flags(9), 12_000: self.flags(10)}
        _, _, high = differences(by_size, self.contracts)[2_000]
        self.assertGreaterEqual(high, 0)
        self.assertEqual(choose_size(by_size, self.contracts), 2_000)

    def test_a_better_small_size_is_chosen(self):
        by_size = {2_000: self.flags(18), 12_000: self.flags(10)}
        self.assertEqual(choose_size(by_size, self.contracts), 2_000)

    def test_sizes_must_cover_the_same_questions(self):
        with self.assertRaises(ValueError):
            differences({2_000: [1.0], 12_000: [1.0, 0.0]}, ["a", "b"])


if __name__ == "__main__":
    unittest.main()

"""Hand-made cases for the match rule. Each answer here was worked out on paper.

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

from contract_search.data import Question, Span
from contract_search.scoring import (
    keep_within_budget,
    score_question,
    summarise,
)

A = "cuad/a.txt"
B = "cuad/b.txt"

# One marked passage of 100 characters: [1000, 1100) of contract A.
ONE = Question("q", (Span(A, 1000, 1100),))
# Two marked passages of 100 characters each, far apart in contract A.
TWO = Question("q", (Span(A, 1000, 1100), Span(A, 9000, 9100)))


class ScoreQuestionTest(unittest.TestCase):
    def test_whole_answer_retrieved(self) -> None:
        score = score_question(ONE, [Span(A, 900, 1200)], budget=1000)
        self.assertEqual(score.found_chars, 100)
        self.assertEqual(score.recall, 1.0)
        self.assertTrue(score.hit)

    def test_nothing_relevant_retrieved(self) -> None:
        score = score_question(ONE, [Span(A, 0, 500)], budget=1000)
        self.assertEqual(score.recall, 0.0)
        self.assertFalse(score.hit)

    def test_same_offsets_in_the_wrong_contract_score_nothing(self) -> None:
        score = score_question(ONE, [Span(B, 1000, 1100)], budget=1000)
        self.assertEqual(score.recall, 0.0)

    def test_partial_overlap_gets_partial_credit(self) -> None:
        # Passage ends 30 characters into the answer.
        score = score_question(ONE, [Span(A, 800, 1030)], budget=1000)
        self.assertEqual(score.found_chars, 30)
        self.assertAlmostEqual(score.recall, 0.30)
        self.assertFalse(score.hit)

    def test_exactly_half_is_a_hit_and_just_under_is_not(self) -> None:
        self.assertTrue(score_question(ONE, [Span(A, 900, 1050)], budget=1000).hit)
        self.assertFalse(score_question(ONE, [Span(A, 900, 1049)], budget=1000).hit)

    def test_one_of_two_passages_found_is_half(self) -> None:
        score = score_question(TWO, [Span(A, 950, 1150)], budget=1000)
        self.assertEqual(score.marked_chars, 200)
        self.assertEqual(score.recall, 0.5)
        self.assertTrue(score.hit)

    def test_both_passages_found(self) -> None:
        retrieved = [Span(A, 950, 1150), Span(A, 8950, 9150)]
        self.assertEqual(score_question(TWO, retrieved, budget=1000).recall, 1.0)

    def test_budget_cuts_the_passage_that_crosses_it(self) -> None:
        # 80 irrelevant characters first, then the answer. With a budget of 100
        # only the first 20 characters of the answer are kept.
        retrieved = [Span(A, 0, 80), Span(A, 1000, 1100)]
        score = score_question(ONE, retrieved, budget=100)
        self.assertEqual(score.kept_chars, 100)
        self.assertEqual(score.found_chars, 20)

    def test_answer_ranked_after_the_budget_is_spent_scores_nothing(self) -> None:
        retrieved = [Span(A, 0, 500), Span(A, 1000, 1100)]
        self.assertEqual(score_question(ONE, retrieved, budget=500).recall, 0.0)
        self.assertEqual(score_question(ONE, retrieved, budget=600).recall, 1.0)

    def test_overlapping_passages_are_not_counted_twice(self) -> None:
        # The second passage repeats 50 characters of the first, so 150 are kept.
        retrieved = [Span(A, 1000, 1100), Span(A, 1050, 1150)]
        score = score_question(ONE, retrieved, budget=1000)
        self.assertEqual(score.kept_chars, 150)
        self.assertEqual(score.found_chars, 100)

    def test_repeated_text_does_not_use_up_the_budget(self) -> None:
        # The same 100 irrelevant characters three times cost 100, not 300,
        # which leaves room for the answer inside a budget of 200.
        retrieved = [Span(A, 0, 100)] * 3 + [Span(A, 1000, 1100)]
        score = score_question(ONE, retrieved, budget=200)
        self.assertEqual(score.kept_chars, 200)
        self.assertEqual(score.recall, 1.0)

    def test_a_bigger_passage_does_not_win_at_the_same_budget(self) -> None:
        # Both rankings put the answer first; the large passage wastes budget
        # on surrounding text but cannot keep more than the budget allows.
        small = score_question(ONE, [Span(A, 1000, 1100)], budget=100)
        large = score_question(ONE, [Span(A, 0, 5000)], budget=100)
        self.assertEqual(small.recall, 1.0)
        self.assertEqual(large.recall, 0.0)

    def test_bad_input_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            score_question(ONE, [Span(A, 0, 10)], budget=0)
        with self.assertRaises(ValueError):
            score_question(ONE, [Span(A, 10, 10)], budget=100)
        with self.assertRaises(ValueError):
            score_question(Question("q", ()), [Span(A, 0, 10)], budget=100)


class KeepWithinBudgetTest(unittest.TestCase):
    def test_kept_text_is_tracked_per_contract(self) -> None:
        kept = keep_within_budget([Span(A, 0, 50), Span(B, 0, 50)], budget=80)
        self.assertEqual(kept, {A: [(0, 50)], B: [(0, 30)]})

    def test_touching_passages_join_up(self) -> None:
        kept = keep_within_budget([Span(A, 0, 50), Span(A, 50, 90)], budget=500)
        self.assertEqual(kept, {A: [(0, 90)]})


class SummariseTest(unittest.TestCase):
    def test_each_question_counts_once(self) -> None:
        scores = [
            score_question(ONE, [Span(A, 900, 1200)], budget=1000),  # 1.0, hit
            score_question(ONE, [Span(A, 800, 1030)], budget=1000),  # 0.3, miss
            score_question(TWO, [Span(A, 950, 1150)], budget=1000),  # 0.5, hit
            score_question(ONE, [Span(A, 0, 500)], budget=1000),  # 0.0, miss
        ]
        result = summarise(scores)
        self.assertEqual(result.questions, 4)
        self.assertAlmostEqual(result.recall, 0.45)
        self.assertEqual(result.hit_rate, 0.5)

    def test_empty_input_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            summarise([])


if __name__ == "__main__":
    unittest.main()

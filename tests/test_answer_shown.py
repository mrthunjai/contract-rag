"""Hand-worked case for splitting outcomes by whether the answer was shown."""

import unittest

from contract_search.answer_shown import by_shown, row
from contract_search.answers import CORRECT, WRONG_REFUSAL, WRONG_TEXT


class ByShown(unittest.TestCase):
    def test_outcomes_are_counted_in_the_group_their_question_belongs_to(self):
        shown = [True, True, False, True, False]
        outcomes = [CORRECT, WRONG_TEXT, WRONG_REFUSAL, CORRECT, CORRECT]
        table = by_shown(shown, outcomes)
        self.assertEqual(table[True], {CORRECT: 2, WRONG_TEXT: 1})
        self.assertEqual(table[False], {WRONG_REFUSAL: 1, CORRECT: 1})

    def test_one_outcome_is_needed_for_each_question(self):
        with self.assertRaises(ValueError):
            by_shown([True], [])

    def test_a_row_shows_counts_and_shares_of_its_own_group(self):
        line = row("answer dropped, excerpts", by_shown([False] * 4, [CORRECT] + [WRONG_REFUSAL] * 3)[False])
        self.assertIn("     4", line)
        self.assertIn("1 (25.0%)", line)
        self.assertIn("3 (75.0%)", line)

    def test_an_empty_group_prints_dashes(self):
        self.assertIn("-", row("answer dropped, excerpts", by_shown([], [])[False]))


if __name__ == "__main__":
    unittest.main()

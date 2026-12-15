"""Hand-worked cases for keyword search."""

import math
import unittest

from contract_search.keyword import B, K1, KeywordIndex, words


class Words(unittest.TestCase):
    def test_lower_case_and_punctuation_dropped(self):
        self.assertEqual(
            words('The "Licensee" shall pay $5,000.'),
            ["the", "licensee", "shall", "pay", "5", "000"],
        )

    def test_accented_letters_are_kept_and_blank_lines_ignored(self):
        self.assertEqual(
            words("São Paulo ____ Société"), ["são", "paulo", "société"]
        )


class Search(unittest.TestCase):
    def setUp(self):
        self.passages = ["cat sat", "dog sat sat", "bird"]
        self.index = KeywordIndex(self.passages)

    def test_score_matches_the_formula_worked_by_hand(self):
        # "cat" is in 1 of 3 passages: idf = ln(1 + (3 - 1 + 0.5) / (1 + 0.5)).
        # Passage 0 has 2 words and the average is 2, so the length term is 1
        # and the rest of the formula is 1 * (K1 + 1) / (1 + K1) = 1.
        self.assertEqual(K1, 1.2)
        self.assertEqual(B, 0.75)
        [(number, score)] = self.index.search("cat", top=5)
        self.assertEqual(number, 0)
        self.assertAlmostEqual(score, math.log(1 + 2.5 / 1.5))

    def test_repeats_help_but_less_than_in_proportion(self):
        # "sat" once in passage 0 (2 words), twice in passage 1 (3 words).
        results = dict(self.index.search("sat", top=5))
        idf = math.log(1 + (3 - 2 + 0.5) / (2 + 0.5))
        once = idf * 1 * 2.2 / (1 + 1.2 * (0.25 + 0.75 * 2 / 2))
        twice = idf * 2 * 2.2 / (2 + 1.2 * (0.25 + 0.75 * 3 / 2))
        self.assertAlmostEqual(results[0], once)
        self.assertAlmostEqual(results[1], twice)
        self.assertGreater(twice, once)
        self.assertLess(twice, 2 * once)

    def test_rare_word_outweighs_common_word(self):
        index = KeywordIndex(["the fee", "the term", "the indemnity", "the the"])
        best, _ = index.search("the indemnity", top=1)[0]
        self.assertEqual(best, 2)

    def test_scores_of_different_words_add_up(self):
        both = dict(self.index.search("cat sat", top=5))
        cat = dict(self.index.search("cat", top=5))
        sat = dict(self.index.search("sat", top=5))
        self.assertAlmostEqual(both[0], cat[0] + sat[0])

    def test_a_word_repeated_in_the_question_counts_once(self):
        self.assertEqual(
            self.index.search("sat sat sat", top=5), self.index.search("sat", top=5)
        )

    def test_passages_sharing_no_word_are_not_returned(self):
        self.assertEqual(self.index.search("zebra", top=5), [])
        found = [number for number, _ in self.index.search("cat sat", top=5)]
        self.assertNotIn(2, found)

    def test_top_limits_the_number_returned(self):
        self.assertEqual(len(self.index.search("sat", top=1)), 1)

    def test_search_can_be_kept_inside_a_range_of_passages(self):
        found = [n for n, _ in self.index.search("sat", top=5, first=1, last=3)]
        self.assertEqual(found, [1])
        found = [n for n, _ in self.index.search("sat", top=5, first=0, last=1)]
        self.assertEqual(found, [0])

    def test_equal_scores_go_to_the_earlier_passage(self):
        index = KeywordIndex(["fee due", "fee due", "fee due"])
        self.assertEqual([n for n, _ in index.search("fee", top=3)], [0, 1, 2])

    def test_search_ignores_case_and_accents_are_matched_exactly(self):
        index = KeywordIndex(["Configuração do contrato", "Governing Law"])
        self.assertEqual(index.search("CONFIGURAÇÃO", top=1)[0][0], 0)
        self.assertEqual(index.search("governing", top=1)[0][0], 1)


if __name__ == "__main__":
    unittest.main()

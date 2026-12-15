"""Hand-worked cases for choosing misses and finding the passages that hold an answer."""

import unittest

from contract_search.data import Span
from contract_search.misses import holders, pick_misses


class PickMisses(unittest.TestCase):
    def setUp(self):
        # (found, marked) per question. Misses: 0, 2, 3, 5 (under half found).
        self.results = [(0, 100), (50, 100), (49, 100), (1, 10), (10, 10), (0, 7)]

    def test_exactly_half_is_not_a_miss(self):
        self.assertNotIn(1, pick_misses(self.results, count=10))

    def test_asking_for_more_than_exist_returns_them_all_in_order(self):
        self.assertEqual(pick_misses(self.results, count=10), [0, 2, 3, 5])

    def test_the_draw_is_the_same_every_time_for_one_seed(self):
        first = pick_misses(self.results, count=2, seed=4)
        self.assertEqual(first, pick_misses(self.results, count=2, seed=4))
        self.assertEqual(len(first), 2)
        self.assertTrue(set(first) <= {0, 2, 3, 5})

    def test_no_misses_gives_an_empty_list(self):
        self.assertEqual(pick_misses([(10, 10), (5, 10)], count=3), [])


class Holders(unittest.TestCase):
    def setUp(self):
        self.passages = [
            Span("a.txt", 0, 100),
            Span("a.txt", 100, 200),
            Span("a.txt", 200, 300),
            Span("b.txt", 0, 100),
        ]

    def test_a_span_inside_one_passage_is_held_by_it(self):
        self.assertEqual(holders(self.passages, 0, 3, Span("a.txt", 120, 180)), [1])

    def test_a_span_across_a_cut_is_held_by_both_passages(self):
        self.assertEqual(holders(self.passages, 0, 3, Span("a.txt", 90, 110)), [0, 1])

    def test_touching_ends_do_not_count_as_overlap(self):
        self.assertEqual(holders(self.passages, 0, 3, Span("a.txt", 100, 200)), [1])

    def test_only_the_named_range_of_passages_is_searched(self):
        self.assertEqual(holders(self.passages, 0, 3, Span("a.txt", 0, 50)), [0])
        self.assertEqual(holders(self.passages, 3, 4, Span("b.txt", 0, 50)), [3])


if __name__ == "__main__":
    unittest.main()

"""Hand-worked cases for putting passages in the reranker's order."""

import unittest

from contract_search.rerank import DEFAULT, DEPTHS, RERANKERS, reorder


class Reorder(unittest.TestCase):
    def test_first_passages_take_the_reranker_order(self):
        # First search: 40, 41, 42. Reranker likes 42 most, then 40, then 41.
        self.assertEqual(reorder([40, 41, 42], [0.5, -2.0, 3.0], depth=3), [42, 40, 41])

    def test_passages_beyond_the_depth_keep_their_places(self):
        ranking = [40, 41, 42, 43, 44]
        scores = [0.1, 0.9, 0.5, 9.9, 9.9]
        self.assertEqual(reorder(ranking, scores, depth=2), [41, 40, 42, 43, 44])

    def test_depth_zero_changes_nothing(self):
        self.assertEqual(reorder([40, 41, 42], [1.0, 2.0, 3.0], depth=0), [40, 41, 42])

    def test_equal_scores_keep_the_first_search_order(self):
        self.assertEqual(reorder([42, 40, 41], [1.0, 1.0, 1.0], depth=3), [42, 40, 41])

    def test_depth_larger_than_the_ranking_reorders_all_of_it(self):
        self.assertEqual(reorder([40, 41], [0.0, 1.0], depth=50), [41, 40])

    def test_nothing_is_lost_or_repeated(self):
        ranking = [7, 3, 9, 1, 5, 8]
        scores = [0.2, 0.9, -1.0, 0.4, 0.0, 0.3]
        for depth in (0, 1, 4, 6, 10):
            self.assertEqual(sorted(reorder(ranking, scores, depth)), sorted(ranking))

    def test_too_few_scores_are_refused(self):
        with self.assertRaises(ValueError):
            reorder([40, 41, 42], [1.0], depth=3)
        with self.assertRaises(ValueError):
            reorder([40], [1.0], depth=-1)

    def test_empty_ranking_gives_empty_ranking(self):
        self.assertEqual(reorder([], [], depth=10), [])

    def test_depths_tried_are_in_rising_order(self):
        self.assertEqual(list(DEPTHS), sorted(DEPTHS))

    def test_every_reranker_is_pinned_to_an_exact_version(self):
        self.assertIn(DEFAULT, RERANKERS)
        for model, revision in RERANKERS.values():
            self.assertIn("/", model)
            self.assertRegex(revision, r"^[0-9a-f]{40}$")

    def test_the_reranker_trained_on_these_contracts_is_not_offered(self):
        for model, _ in RERANKERS.values():
            self.assertNotIn("cuad", model.lower())


if __name__ == "__main__":
    unittest.main()

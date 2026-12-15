"""Hand-worked cases for combining rankings."""

import unittest

from contract_search.combine import FUSION_K, fuse


class Fuse(unittest.TestCase):
    def test_k_is_the_usual_60(self):
        self.assertEqual(FUSION_K, 60)

    def test_near_the_top_of_both_beats_top_of_one(self):
        # Passage 7: 1st and 8th -> 1/61 + 1/68 = 0.03110
        # Passage 9: 3rd and 2nd -> 1/63 + 1/62 = 0.03200
        keyword = [7, 1, 9, 2, 3, 4, 5, 6]
        embedding = [1, 9, 2, 3, 4, 5, 6, 7]
        fused = fuse([keyword, embedding])
        self.assertLess(fused.index(9), fused.index(7))

    def test_one_ranking_comes_back_unchanged(self):
        self.assertEqual(fuse([[5, 3, 8]]), [5, 3, 8])

    def test_two_identical_rankings_keep_their_order(self):
        self.assertEqual(fuse([[5, 3, 8], [5, 3, 8]]), [5, 3, 8])

    def test_a_passage_in_only_one_ranking_is_kept_but_earns_less(self):
        # 4 is 1st in one list only (1/61). 2 is 2nd in both (2/62).
        self.assertEqual(fuse([[4, 2], [9, 2]])[0], 2)
        self.assertEqual(set(fuse([[4, 2], [9, 2]])), {2, 4, 9})

    def test_equal_points_go_to_the_lower_number(self):
        self.assertEqual(fuse([[8, 3], [3, 8]]), [3, 8])

    def test_no_rankings_give_nothing(self):
        self.assertEqual(fuse([]), [])
        self.assertEqual(fuse([[], []]), [])


if __name__ == "__main__":
    unittest.main()

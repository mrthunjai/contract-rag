"""Hand-worked cases for the 95% interval."""

import unittest

from contract_search.intervals import excludes_zero, interval


class Interval(unittest.TestCase):
    def test_average_is_the_plain_average_over_questions(self):
        # Contract a has three questions, contract b has one: each question counts once.
        average, _, _ = interval([1.0, 1.0, 1.0, 0.0], ["a", "a", "a", "b"])
        self.assertAlmostEqual(average, 0.75)

    def test_identical_values_give_an_interval_of_zero_width(self):
        average, low, high = interval([0.4] * 12, ["a", "b", "c"] * 4)
        self.assertAlmostEqual(average, 0.4)
        self.assertAlmostEqual(low, 0.4)
        self.assertAlmostEqual(high, 0.4)

    def test_a_single_contract_gives_an_interval_of_zero_width(self):
        # Every draw is that one contract again, so nothing can move.
        average, low, high = interval([0.0, 1.0, 1.0, 0.0], ["a"] * 4)
        self.assertAlmostEqual(low, average)
        self.assertAlmostEqual(high, average)

    def test_interval_contains_the_average(self):
        values = [0.1, 0.9, 0.5, 0.3, 0.7, 0.2, 0.8, 0.6]
        average, low, high = interval(values, list("abcdefgh"))
        self.assertLess(low, average)
        self.assertGreater(high, average)

    def test_questions_that_move_together_widen_the_interval(self):
        # Same 40 values. Left: each question is its own contract. Right: the
        # contracts are all-right or all-wrong, as when one contract is hard.
        values = [1.0] * 20 + [0.0] * 20
        _, low_apart, high_apart = interval(values, [str(i) for i in range(40)])
        together = ["a"] * 10 + ["b"] * 10 + ["c"] * 10 + ["d"] * 10
        _, low_together, high_together = interval(values, together)
        self.assertGreater(high_together - low_together, high_apart - low_apart)
        self.assertEqual((low_together, high_together), (0.0, 1.0))

    def test_same_inputs_give_the_same_interval(self):
        values = [0.1, 0.9, 0.5, 0.3, 0.7, 0.2]
        contracts = list("aabbcc")
        self.assertEqual(interval(values, contracts), interval(values, contracts))

    def test_a_gap_seen_in_every_contract_excludes_zero(self):
        gaps = [0.1, 0.2, 0.1, 0.3, 0.2, 0.1]
        _, low, high = interval(gaps, list("abcdef"))
        self.assertTrue(excludes_zero(low, high))

    def test_a_gap_that_flips_between_contracts_does_not_exclude_zero(self):
        gaps = [0.3, -0.3, 0.2, -0.2, 0.1, -0.1]
        _, low, high = interval(gaps, list("abcdef"))
        self.assertFalse(excludes_zero(low, high))

    def test_excludes_zero_reads_both_sides(self):
        self.assertTrue(excludes_zero(0.01, 0.05))
        self.assertTrue(excludes_zero(-0.05, -0.01))
        self.assertFalse(excludes_zero(-0.01, 0.05))
        self.assertFalse(excludes_zero(0.0, 0.05))

    def test_bad_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            interval([], [])
        with self.assertRaises(ValueError):
            interval([0.5, 0.5], ["a"])
        with self.assertRaises(ValueError):
            interval([0.5], ["a"], draws=10)


if __name__ == "__main__":
    unittest.main()

"""Hand-worked cases for embedding search, with a made-up model.

The real model is not used here: these tests replace it with a tiny one that
puts every text on a flat sheet of paper (two numbers), so each score can be
worked out by hand. They need numpy and are skipped without it.
"""

import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # keyword search and its tests work without numpy
    np = None

if np is not None:
    from contract_search.embedding import (
        EmbeddingIndex,
        fingerprint,
        passage_vectors,
    )

# Direction of each text on the sheet: (east, north).
DIRECTIONS = {
    "law east": (1.0, 0.0),
    "fee north": (0.0, 1.0),
    "between": (0.6, 0.8),
    "which law?": (1.0, 0.0),
    "what fee?": (0.0, 1.0),
}


class Counting:
    """A stand-in for the model that also records what it was asked to embed."""

    def __init__(self):
        self.calls = []

    def __call__(self, texts):
        self.calls.append(list(texts))
        return np.array([DIRECTIONS[text] for text in texts], dtype=np.float32)


@unittest.skipIf(np is None, "numpy is not installed")
class Search(unittest.TestCase):
    def setUp(self):
        self.model = Counting()
        self.passages = ["law east", "fee north", "between"]
        self.index = EmbeddingIndex(self.model(self.passages), self.model)

    def test_score_is_the_sum_of_products_worked_by_hand(self):
        found = self.index.search("which law?", top=3)
        self.assertEqual([number for number, _ in found], [0, 2, 1])
        # (1, 0) against (1, 0), (0.6, 0.8) and (0, 1).
        for (_, score), expected in zip(found, [1.0, 0.6, 0.0]):
            self.assertAlmostEqual(score, expected, places=6)

    def test_a_different_question_gives_a_different_order(self):
        found = [number for number, _ in self.index.search("what fee?", top=3)]
        self.assertEqual(found, [1, 2, 0])

    def test_top_limits_the_number_returned(self):
        self.assertEqual(len(self.index.search("which law?", top=1)), 1)

    def test_search_can_be_kept_inside_a_range_of_passages(self):
        found = self.index.search("which law?", top=5, first=1, last=3)
        self.assertEqual([number for number, _ in found], [2, 1])

    def test_an_empty_range_returns_nothing(self):
        self.assertEqual(self.index.search("which law?", top=5, first=2, last=2), [])

    def test_equal_scores_go_to_the_earlier_passage(self):
        index = EmbeddingIndex(self.model(["between", "between", "between"]), self.model)
        found = [number for number, _ in index.search("which law?", top=3)]
        self.assertEqual(found, [0, 1, 2])

    def test_each_question_is_embedded_only_once(self):
        self.model.calls.clear()
        self.index.prepare(["which law?", "what fee?", "which law?"])
        self.index.search("which law?", top=1)
        self.index.search("what fee?", top=1)
        self.assertEqual(self.model.calls, [["what fee?", "which law?"]])


@unittest.skipIf(np is None, "numpy is not installed")
class SavedVectors(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "sub" / "vectors.npz"
        self.model = Counting()

    def test_second_call_with_the_same_passages_reads_the_saved_copy(self):
        texts = ["law east", "fee north"]
        first = passage_vectors(texts, self.model, self.file)
        second = passage_vectors(texts, self.model, self.file)
        self.assertEqual(len(self.model.calls), 1)
        self.assertTrue(np.array_equal(first, second))

    def test_changed_passages_are_embedded_again(self):
        passage_vectors(["law east", "fee north"], self.model, self.file)
        again = passage_vectors(["law east", "between"], self.model, self.file)
        self.assertEqual(len(self.model.calls), 2)
        self.assertTrue(np.allclose(again[1], (0.6, 0.8)))

    def test_fingerprint_tells_apart_texts_joined_differently(self):
        self.assertNotEqual(fingerprint(["ab", "c"]), fingerprint(["a", "bc"]))
        self.assertEqual(fingerprint(["ab", "c"]), fingerprint(["ab", "c"]))


if __name__ == "__main__":
    unittest.main()

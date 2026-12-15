"""Two-step search with every kind of step, on a made-up two-contract corpus.

The embedding model is replaced by a made-up one, so these need numpy but no
download. They are skipped without numpy.
"""

import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

from contract_search.compare import Corpus
from contract_search.data import Question, Span

if np is not None:
    from contract_search.choose import Searcher, hits, recalls
    from contract_search.embedding import EmbeddingIndex

ALPHA = (
    "Supply Agreement between Alpha Widgets and Beta Metals.\n"
    "Alpha Widgets shall pay Beta Metals monthly.\n"
    "Nevada rules decide any dispute.\n"
)
GAMMA = (
    "Licence Agreement between Gamma Software and Delta Bank.\n"
    "Gamma Software grants Delta Bank a licence.\n"
)
WHOLE = (
    "Consider the Supply Agreement between Alpha Widgets and Beta Metals; "
    "Which laws is this governed by?"
)
ACTUAL = "Which laws is this governed by?"


@unittest.skipIf(np is None, "numpy is not installed")
class TwoSteps(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        corpus_dir = Path(folder.name)
        (corpus_dir / "cuad").mkdir()
        (corpus_dir / "cuad" / "alpha.txt").write_text(ALPHA, encoding="utf-8")
        (corpus_dir / "cuad" / "gamma.txt").write_text(GAMMA, encoding="utf-8")
        # Size 60 makes each line its own passage: alpha is 0-2, gamma is 3-4.
        self.corpus = Corpus(
            corpus_dir, ["cuad/alpha.txt", "cuad/gamma.txt"], "sentences", 60
        )
        # A made-up model on a flat sheet. Passage 2 (the Nevada line) shares
        # no word with the actual question, but "means" the same, so it points
        # the same way. For the whole question the made-up model is fooled into
        # pointing at gamma's cover line, passage 3.
        vectors = np.array(
            [(0, 1), (0, 1), (1, 0), (0.6, 0.8), (0.8, 0.6)], dtype=np.float32
        )
        known = {
            ACTUAL: np.array((1, 0), dtype=np.float32),
            WHOLE: np.array((0.6, 0.8), dtype=np.float32),
        }
        self.searcher = Searcher(self.corpus, EmbeddingIndex(vectors, None, known))
        start = ALPHA.index("Nevada")
        sentence = "Nevada rules decide any dispute."
        self.answer = Span("cuad/alpha.txt", start, start + len(sentence))
        self.question = Question(query=WHOLE, spans=(self.answer,))

    def test_passages_are_where_the_test_assumes(self):
        self.assertEqual(self.corpus.ranges["cuad/alpha.txt"], (0, 3))
        self.assertEqual(self.corpus.ranges["cuad/gamma.txt"], (3, 5))
        self.assertEqual(self.corpus.passages[2], self.answer)

    def test_keyword_finds_the_contract_by_its_name(self):
        self.assertEqual(
            self.searcher.find_contract(WHOLE, "keyword"), "cuad/alpha.txt"
        )

    def test_the_made_up_embedding_finds_the_wrong_contract(self):
        self.assertEqual(
            self.searcher.find_contract(WHOLE, "embedding"), "cuad/gamma.txt"
        )

    def test_keyword_inside_cannot_find_an_answer_that_shares_no_word(self):
        found = self.searcher.search(self.question, "keyword", "keyword")
        self.assertNotIn(self.answer, found)

    def test_embedding_inside_finds_it(self):
        found = self.searcher.search(self.question, "keyword", "embedding")
        self.assertEqual(found[0], self.answer)
        self.assertEqual({span.file_path for span in found}, {"cuad/alpha.txt"})

    def test_both_inside_still_returns_it_and_stays_in_the_contract(self):
        found = self.searcher.search(self.question, "keyword", "both")
        self.assertIn(self.answer, found)
        self.assertEqual({span.file_path for span in found}, {"cuad/alpha.txt"})

    def test_a_wrong_contract_in_step_one_loses_the_answer(self):
        found = self.searcher.search(self.question, "embedding", "embedding")
        self.assertEqual({span.file_path for span in found}, {"cuad/gamma.txt"})

    def test_no_contract_found_returns_nothing(self):
        nothing = Question(query="Zzz qqq?", spans=(self.answer,))
        self.assertEqual(self.searcher.search(nothing, "keyword", "keyword"), [])


@unittest.skipIf(np is None, "numpy is not installed")
class PerQuestion(unittest.TestCase):
    def test_recall_and_hit_are_read_at_the_named_budget(self):
        # One question, (found, marked) at budgets 1,000 / 2,000 / 5,000.
        rows = [[(10, 100), (50, 100), (90, 100)], [(0, 40), (19, 40), (40, 40)]]
        self.assertEqual(recalls(rows), [0.5, 19 / 40])
        self.assertEqual(hits(rows), [1.0, 0.0])
        self.assertEqual(recalls(rows, 5_000), [0.9, 1.0])


if __name__ == "__main__":
    unittest.main()

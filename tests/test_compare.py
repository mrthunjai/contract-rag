"""The four ways a question is searched, on a made-up two-contract corpus."""

import tempfile
import unittest
from pathlib import Path

from contract_search.compare import SCOPES, Corpus
from contract_search.data import Question, Span

ALPHA = (
    "Supply Agreement between Alpha Widgets and Beta Metals.\n"
    "Alpha Widgets and Beta Metals agree as follows.\n"
    "Alpha Widgets shall pay Beta Metals monthly.\n"
    "This agreement is governed by the laws of Nevada.\n"
)
GAMMA = (
    "Licence Agreement between Gamma Software and Delta Bank.\n"
    "Gamma Software grants Delta Bank a licence.\n"
    "This agreement is governed by the laws of Ohio.\n"
)


class FourScopes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        corpus_dir = Path(folder.name)
        (corpus_dir / "cuad").mkdir()
        (corpus_dir / "cuad" / "alpha.txt").write_text(ALPHA, encoding="utf-8")
        (corpus_dir / "cuad" / "gamma.txt").write_text(GAMMA, encoding="utf-8")
        # Size 60 with the "sentences" method makes each line its own passage.
        self.corpus = Corpus(
            corpus_dir, ["cuad/alpha.txt", "cuad/gamma.txt"], "sentences", 60
        )
        start = ALPHA.index("This agreement")
        sentence = "This agreement is governed by the laws of Nevada."
        self.answer = Span("cuad/alpha.txt", start, start + len(sentence))
        self.question = Question(
            query=(
                "Consider the Supply Agreement between Alpha Widgets and Beta Metals; "
                "Which laws is this governed by?"
            ),
            spans=(self.answer,),
        )

    def test_each_contract_keeps_its_own_range_of_passages(self):
        self.assertEqual(self.corpus.ranges["cuad/alpha.txt"], (0, 4))
        self.assertEqual(self.corpus.ranges["cuad/gamma.txt"], (4, 7))

    def test_one_step_is_pulled_to_the_passage_that_repeats_the_title(self):
        best = self.corpus.search(self.question, "All contracts, one step")[0]
        self.assertTrue(ALPHA[best.start : best.end].startswith("Supply Agreement"))
        self.assertNotEqual(best, self.answer)

    def test_two_steps_finds_the_contract_then_the_answer_inside_it(self):
        found = self.corpus.search(self.question, "All contracts, two steps")
        self.assertEqual(found[0], self.answer)
        self.assertEqual({span.file_path for span in found}, {"cuad/alpha.txt"})

    def test_right_contract_scopes_never_leave_the_contract(self):
        for scope in SCOPES[2:]:
            found = self.corpus.search(self.question, scope)
            self.assertEqual({span.file_path for span in found}, {"cuad/alpha.txt"})
        best = self.corpus.search(self.question, "Right contract, question only")[0]
        self.assertEqual(best, self.answer)

    def test_a_question_that_matches_nothing_returns_nothing(self):
        # No word of this query is in either contract ("Consider the ..." would
        # match the word "the").
        nothing = Question(query="Zzz qqq?", spans=(self.answer,))
        for scope in SCOPES[:2]:
            self.assertEqual(self.corpus.search(nothing, scope), [])


if __name__ == "__main__":
    unittest.main()

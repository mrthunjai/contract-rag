"""The final run: its run-once safeguards, and the four methods on a made-up corpus."""

import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

from contract_search import chosen
from contract_search.compare import Corpus
from contract_search.data import Question, Span
from contract_search.passages import METHODS as CUTTINGS
from contract_search.rerank import RERANKERS

if np is not None:
    from contract_search.choose import Searcher
    from contract_search.embedding import EmbeddingIndex
    from contract_search.final_run import (
        METHODS,
        difference,
        evaluate,
        refusal,
        result_path,
        summary,
        wrong_split,
    )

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
TITLE = "Supply Agreement between Alpha Widgets and Beta Metals"


class Chosen(unittest.TestCase):
    def test_long_contracts_get_the_deeper_reranking(self):
        self.assertEqual(chosen.depth_for(chosen.LONG_CONTRACT - 1), chosen.DEPTH)
        self.assertEqual(chosen.depth_for(chosen.LONG_CONTRACT), chosen.LONG_DEPTH)
        self.assertGreater(chosen.LONG_DEPTH, chosen.DEPTH)

    def test_the_chosen_setup_names_things_that_exist(self):
        self.assertIn(chosen.CUTTING, CUTTINGS)
        self.assertIn(chosen.FIND, ("keyword", "embedding"))
        self.assertIn(chosen.INSIDE, ("keyword", "embedding", "both"))
        self.assertIn(chosen.RERANKER, RERANKERS)
        self.assertGreater(chosen.SIZE, 0)
        self.assertGreater(chosen.DEPTH, 0)


@unittest.skipIf(np is None, "numpy is not installed")
class RunOnce(unittest.TestCase):
    def test_a_clean_repository_with_no_result_may_run(self):
        self.assertIsNone(refusal(result_exists=False, uncommitted=""))
        self.assertIsNone(refusal(result_exists=False, uncommitted="\n"))

    def test_an_existing_result_stops_a_second_run(self):
        reason = refusal(result_exists=True, uncommitted="")
        self.assertIn("already exists", reason)

    def test_uncommitted_changes_stop_the_run(self):
        reason = refusal(result_exists=False, uncommitted=" M contract_search/chosen.py")
        self.assertIn("uncommitted", reason)

    def test_an_existing_result_is_reported_first(self):
        reason = refusal(result_exists=True, uncommitted="?? new_file.py")
        self.assertIn("already exists", reason)

    def test_the_untuned_sets_are_scored_whole_and_cuad_is_not(self):
        self.assertIsNone(wrong_split("cuad", "test"))
        self.assertIsNone(wrong_split("cuad", "tuning"))
        self.assertIsNone(wrong_split("maud", "all"))
        self.assertIn("--split", wrong_split("cuad", "all"))
        self.assertIn("--split all", wrong_split("maud", "test"))
        self.assertIn("--split all", wrong_split("contractnli", "tuning"))

    def test_each_set_has_its_own_result_and_it_also_runs_once(self):
        self.assertEqual(result_path("cuad", "test"), Path("results/test_run.json"))
        maud = result_path("maud", "all")
        self.assertEqual(maud, Path("results/test_run_maud.json"))
        self.assertNotEqual(maud, result_path("contractnli", "all"))
        self.assertIn(str(maud), refusal(True, "", maud))

    def test_a_remeasure_has_its_own_result_and_leaves_the_first_alone(self):
        again = result_path("maud", "all", remeasured=True)
        self.assertEqual(again, Path("results/test_run_maud_remeasured.json"))
        self.assertNotEqual(again, result_path("maud", "all"))
        self.assertIn(str(again), refusal(True, "", again))
        cuad_again = result_path("cuad", "test", remeasured=True)
        self.assertEqual(cuad_again, Path("results/test_run_remeasured.json"))
        self.assertEqual(result_path("cuad", "test"), Path("results/test_run.json"))


@unittest.skipIf(np is None, "numpy is not installed")
class FourMethods(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        corpus_dir = Path(folder.name)
        (corpus_dir / "cuad").mkdir()
        (corpus_dir / "cuad" / "alpha.txt").write_text(ALPHA, encoding="utf-8")
        (corpus_dir / "cuad" / "gamma.txt").write_text(GAMMA, encoding="utf-8")
        # Each line is its own passage: alpha is 0-2, gamma is 3-4.
        corpus = Corpus(
            corpus_dir, ["cuad/alpha.txt", "cuad/gamma.txt"], "sentences", 60
        )
        # A made-up model on a flat sheet. For the actual question it ranks
        # alpha's passages 1, 0, 2, so the answer (passage 2) comes last. For
        # the title (what step 1 searches with) and the whole question it
        # points at gamma, the wrong contract.
        vectors = np.array(
            [(0.8, 0.6), (1, 0), (0.6, 0.8), (0, 1), (0, 1)], dtype=np.float32
        )
        known = {
            ACTUAL: np.array((1, 0), dtype=np.float32),
            WHOLE: np.array((0, 1), dtype=np.float32),
            TITLE: np.array((0, 1), dtype=np.float32),
        }
        self.searcher = Searcher(corpus, EmbeddingIndex(vectors, None, known))
        start = ALPHA.index("Nevada")
        sentence = "Nevada rules decide any dispute."
        self.answer = Span("cuad/alpha.txt", start, start + len(sentence))
        self.questions = [Question(query=WHOLE, spans=(self.answer,))]
        self.seen_pairs = []

    def likes_nevada(self, pairs):
        """A made-up reranker: the passage that mentions Nevada wins."""
        self.seen_pairs.append(list(pairs))
        return [1.0 if "Nevada" in passage else 0.0 for _, passage in pairs]

    def rows(self, depth=3):
        return evaluate(self.questions, self.searcher, self.likes_nevada, depth)

    def test_there_are_four_methods_and_the_last_is_the_chosen_one_reranked(self):
        self.assertEqual(list(METHODS), ["Keyword", "Embedding", "Combined", "Reranked"])
        self.assertEqual(METHODS["Reranked"], (chosen.FIND, chosen.INSIDE, True))
        self.assertEqual(METHODS["Combined"], (chosen.FIND, chosen.INSIDE, False))

    def test_each_method_gets_one_row_per_question_and_one_cell_per_budget(self):
        rows = self.rows()
        for name in METHODS:
            self.assertEqual(len(rows[name]), 1)
            self.assertEqual(len(rows[name][0]), 3)

    def test_keyword_finds_nothing_because_the_answer_shares_no_word(self):
        self.assertEqual(self.rows()["Keyword"][0][0][0], 0)

    def test_embedding_alone_looks_in_the_wrong_contract(self):
        self.assertEqual(self.rows()["Embedding"][0][0][0], 0)

    def test_combined_finds_the_whole_answer_within_the_budget(self):
        found, marked = self.rows()["Combined"][0][0]
        self.assertEqual((found, marked), (self.answer.length, self.answer.length))

    def test_the_reranker_is_given_the_actual_question_and_the_first_passages(self):
        self.rows(depth=2)
        [pairs] = self.seen_pairs
        self.assertEqual([question for question, _ in pairs], [ACTUAL, ACTUAL])
        self.assertEqual(len(pairs), 2)
        self.assertNotIn("Nevada", "".join(passage for _, passage in pairs))

    def test_the_depth_can_follow_the_contract_length(self):
        lengths = []

        def two(characters):
            lengths.append(characters)
            return 2

        self.rows(depth=two)
        [pairs] = self.seen_pairs
        self.assertEqual(len(pairs), 2)
        # Asked once, with alpha's length (its last passage ends at its end).
        self.assertEqual(lengths, [len(ALPHA.rstrip("\n"))])

    def test_reranking_changes_nothing_beyond_its_depth(self):
        # At depth 2 the answer (third) is out of the reranker's reach.
        self.assertEqual(self.rows(depth=2)["Reranked"], self.rows(depth=2)["Combined"])

    def test_summary_and_difference_have_the_numbers_the_table_needs(self):
        rows = self.rows()
        contracts = ["cuad/alpha.txt"]
        s = summary(rows["Combined"], contracts)
        self.assertEqual(s["recall"], 1.0)
        self.assertEqual(s["hit_rate"], 1.0)
        self.assertEqual(s["recall_interval"], [1.0, 1.0])
        self.assertEqual(set(s["recall_by_budget"]), {"1000", "2000", "5000"})
        d = difference(rows["Combined"], rows["Keyword"], contracts)
        self.assertEqual(d["gap"], 1.0)
        self.assertTrue(d["real"])


if __name__ == "__main__":
    unittest.main()

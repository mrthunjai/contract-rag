"""The work behind the four tools, on a made-up two-contract corpus.

No model is loaded: keyword search stands in for embedding search (the two
have the same shape), and the reranker is a made-up one.
"""

import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from contract_search.choose import Searcher
from contract_search.compare import Corpus
from contract_search import chosen
from contract_search.tools import STRETCH_MAX, Library, Problem, Search, citation

ALPHA = (
    "Supply Agreement between Alpha Widgets and Beta Metals.\n"
    "Alpha Widgets shall pay Beta Metals monthly.\n"
    "This Agreement is governed by   the laws\nof Nevada, without regard to conflicts.\n"
    "Neither party may assign this Agreement.\n"
)
GAMMA = (
    "Licence Agreement between Gamma Software and Delta Bank.\n"
    "Gamma Software grants Delta Bank a licence for São Paulo.\n"
)
A, G = "cuad/alpha.txt", "cuad/gamma.txt"


class NoOpinion:
    """A reranker that scores every passage the same, so the first order is kept."""

    def scores(self, pairs):
        return [0.0] * len(pairs)


class Counts:
    """A reranker with no opinion that notes how many passages it was given."""

    def __init__(self):
        self.sizes = []

    def scores(self, pairs):
        self.sizes.append(len(pairs))
        return [0.0] * len(pairs)


class Prefers:
    """A reranker that puts passages holding one word first."""

    def __init__(self, word):
        self.word = word

    def scores(self, pairs):
        return [1.0 if self.word in passage else 0.0 for _, passage in pairs]


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.corpus_dir = Path(folder.name) / "corpus"
        (self.corpus_dir / "cuad").mkdir(parents=True)
        (self.corpus_dir / A).write_text(ALPHA, encoding="utf-8")
        (self.corpus_dir / G).write_text(GAMMA, encoding="utf-8")
        self.out = Path(folder.name) / "out"
        self.library = Library(self.corpus_dir, [A, G], self.out)

    def search(self, reranker=None):
        corpus = Corpus(self.corpus_dir, [A, G], "sentences", 60)
        return Search(self.library, Searcher(corpus, corpus.index), reranker or NoOpinion())


class ReadSection(Base):
    def test_returns_exactly_the_characters_asked_for(self):
        start = ALPHA.index("Alpha Widgets shall")
        got = self.library.read_section(A, start, start + 19)
        self.assertEqual(got["text"], "Alpha Widgets shall")
        self.assertEqual((got["start"], got["end"]), (start, start + 19))
        self.assertEqual(got["contract_characters"], len(ALPHA))

    def test_an_end_past_the_contract_is_cut_back_and_reported(self):
        got = self.library.read_section(A, 0, len(ALPHA) + 500)
        self.assertEqual(got["end"], len(ALPHA))
        self.assertEqual(got["text"], ALPHA)

    def test_text_that_is_not_plain_english_letters_comes_back_whole(self):
        start = GAMMA.index("São")
        self.assertEqual(self.library.read_section(G, start, start + 9)["text"], "São Paulo")

    def test_an_unknown_id_is_refused_and_says_what_to_do(self):
        # The message once named the tool as "search_contracts". A client may show
        # the tools under longer names, so the wording now says what the tool does.
        with self.assertRaisesRegex(Problem, "search tool"):
            self.library.read_section("cuad/nothing.txt", 0, 10)

    def test_a_path_outside_the_corpus_is_refused(self):
        with self.assertRaises(Problem):
            self.library.read_section("../out/secret.txt", 0, 10)

    def test_a_start_past_the_end_is_refused(self):
        with self.assertRaisesRegex(Problem, "start"):
            self.library.read_section(A, len(ALPHA), len(ALPHA) + 5)

    def test_an_empty_or_backwards_range_is_refused(self):
        with self.assertRaises(Problem):
            self.library.read_section(A, 10, 10)
        with self.assertRaises(Problem):
            self.library.read_section(A, 10, 5)

    def test_too_long_a_stretch_is_refused(self):
        with self.assertRaisesRegex(Problem, "at most"):
            self.library.read_section(A, 0, STRETCH_MAX + 1)


class GetCitation(Base):
    def test_an_exact_quote_is_found_with_its_place(self):
        quote = "Neither party may assign this Agreement."
        got = self.library.get_citation(A, quote)
        start = ALPHA.index(quote)
        self.assertEqual(
            got,
            {
                "found": True,
                "occurrences": 1,
                "start": start,
                "end": start + len(quote),
                "text": quote,
                "citation": f"cuad/alpha.txt, characters {start} to {start + len(quote)}",
            },
        )

    def test_spacing_may_differ_and_the_text_returned_is_the_contracts_own(self):
        got = self.library.get_citation(A, "governed by the laws of Nevada")
        self.assertTrue(got["found"])
        self.assertEqual(got["text"], "governed by   the laws\nof Nevada")
        self.assertEqual(ALPHA[got["start"] : got["end"]], got["text"])

    def test_a_changed_word_is_not_found_and_that_is_not_an_error(self):
        got = self.library.get_citation(A, "governed by the laws of Oregon")
        self.assertEqual(got, {"found": False, "occurrences": 0})

    def test_a_quote_from_the_other_contract_is_not_found(self):
        self.assertFalse(self.library.get_citation(A, "Gamma Software grants Delta Bank")["found"])

    def test_a_quote_that_is_too_short_is_refused(self):
        with self.assertRaisesRegex(Problem, "at least 20"):
            self.library.get_citation(A, "Nevada")
        with self.assertRaises(Problem):
            self.library.get_citation(A, "a       b       c        d")


class TrackedChange(Base):
    def test_writes_a_word_file_and_says_where(self):
        start = ALPHA.index("Neither")
        when = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)
        got = self.library.clause_as_tracked_change(A, start, start + 40, when)
        path = Path(got["path"])
        self.assertTrue(path.is_file())
        self.assertEqual(path.parent, self.out.resolve())
        self.assertEqual(path.name, f"alpha_{start}-{start + 40}.docx")
        self.assertEqual(got["uri"], path.as_uri())
        self.assertEqual(got["citation"], citation(A, start, start + 40))
        self.assertEqual(got["characters"], 40)
        with zipfile.ZipFile(path) as archive:
            document = archive.read("word/document.xml").decode("utf-8")
        self.assertIn("Neither party may assign this Agreement.", document)
        self.assertIn(f"Source: cuad/alpha.txt, characters {start} to {start + 40}", document)

    def test_the_same_clause_twice_is_the_same_file(self):
        when = datetime(2026, 12, 16, tzinfo=timezone.utc)
        first = self.library.clause_as_tracked_change(A, 0, 50, when)
        content = Path(first["path"]).read_bytes()
        second = self.library.clause_as_tracked_change(A, 0, 50, when)
        self.assertEqual(first, second)
        self.assertEqual(Path(second["path"]).read_bytes(), content)
        self.assertEqual(len(list(self.out.iterdir())), 1)

    def test_a_bad_range_writes_nothing(self):
        with self.assertRaises(Problem):
            self.library.clause_as_tracked_change(A, 500, 600)
        self.assertFalse(self.out.exists())

    def test_a_stretch_of_only_white_space_is_refused(self):
        start = ALPHA.index("\n")
        with self.assertRaisesRegex(Problem, "white space"):
            self.library.clause_as_tracked_change(A, start, start + 1)


class SearchContracts(Base):
    def test_an_id_is_used_as_given_even_when_the_question_fits_the_other_contract(self):
        got = self.search().search("Gamma Software licence", contract=G)
        self.assertEqual(got["contract"], G)
        got = self.search().search("Gamma Software licence", contract=A)
        self.assertEqual(got["contract"], A)

    def test_words_that_name_the_contract_find_it(self):
        got = self.search().search(
            "Which law governs?", contract="licence agreement between Gamma Software and Delta Bank"
        )
        self.assertEqual(got["contract"], G)
        self.assertEqual(got["contract_opening"], GAMMA[:200].replace("\n", " ").strip())
        self.assertEqual(got["contract_characters"], len(GAMMA))

    def test_a_contract_picked_from_words_comes_with_the_next_best_one(self):
        got = self.search().search("Which law governs?", contract="agreement between Gamma Software and Delta Bank")
        self.assertEqual(got["contract"], G)
        self.assertEqual(
            got["other_contracts"],
            [{"contract": A, "contract_opening": ALPHA[:200].replace("\n", " ").replace("   ", " ").strip()}],
        )

    def test_an_agreement_held_twice_shows_its_other_copy_first_among_the_rest(self):
        # The case the stage 5 tasks hit: an unsigned form and the signed agreement.
        form = "cuad/gamma_form.txt"
        (self.corpus_dir / form).write_text("FORM OF " + GAMMA, encoding="utf-8")
        self.library = Library(self.corpus_dir, [A, G, form], self.out)
        corpus = Corpus(self.corpus_dir, [A, G, form], "sentences", 60)
        search = Search(self.library, Searcher(corpus, corpus.index), NoOpinion())
        got = search.search("How long is the licence?", contract="licence agreement between Gamma Software and Delta Bank")
        self.assertEqual({got["contract"], got["other_contracts"][0]["contract"]}, {G, form})

    def test_a_contract_given_by_id_comes_with_no_others(self):
        self.assertEqual(self.search().search("Gamma Software licence", contract=A)["other_contracts"], [])

    def test_the_contract_picked_is_the_one_the_measured_step_picks(self):
        corpus = Corpus(self.corpus_dir, [A, G], "sentences", 60)
        searcher = Searcher(corpus, corpus.index)
        search = Search(self.library, searcher, NoOpinion())
        for question in ("What must Alpha Widgets pay Beta Metals monthly?", "licence for São Paulo", "agreement"):
            self.assertEqual(search.search(question)["contract"], searcher.find_contract(question, "keyword"))

    def test_a_named_contract_wins_over_question_words_that_fit_another(self):
        # The question's words all come from alpha; the name is gamma's.
        question = (
            "Is this Agreement governed by the laws of Nevada, without regard to "
            "conflicts, and may neither party assign this Agreement?"
        )
        self.assertEqual(self.search().search(question)["contract"], A)
        got = self.search().search(question, contract="Gamma Software and Delta Bank")
        self.assertEqual(got["contract"], G)

    def test_the_reranker_reads_more_passages_in_a_long_contract(self):
        long = "cuad/long.txt"
        clause = "Each party shall keep the records for seven years. "
        text = "Records Agreement between Epsilon and Zeta.\n" + clause * (
            chosen.LONG_CONTRACT // len(clause) + 1
        )
        (self.corpus_dir / long).write_text(text, encoding="utf-8")
        self.library = Library(self.corpus_dir, [A, G, long], self.out)
        corpus = Corpus(self.corpus_dir, [A, G, long], "sentences", 60)
        counted = Counts()
        searcher = Searcher(corpus, corpus.index)
        search = Search(self.library, searcher, counted)
        search.search("How long are records kept?", contract=long)
        search.search("Is this Agreement governed by the laws of Nevada?", contract=A)
        found_in_alpha = searcher.search_inside(
            "Is this Agreement governed by the laws of Nevada?", A, chosen.INSIDE
        )
        # The long contract: the deeper depth. In short alpha the search finds
        # fewer passages than DEPTH, and the reranker reads all it found.
        self.assertGreater(len(found_in_alpha), 0)
        self.assertEqual(
            counted.sizes, [chosen.LONG_DEPTH, min(chosen.DEPTH, len(found_in_alpha))]
        )

    def test_with_no_contract_given_the_question_alone_picks_it(self):
        got = self.search().search("What must Alpha Widgets pay Beta Metals monthly?")
        self.assertEqual(got["contract"], A)

    def test_excerpts_are_real_stretches_of_the_contract_in_contract_order(self):
        got = self.search().search("governed laws Nevada assign", contract=A, max_characters=500)
        self.assertTrue(got["excerpts"])
        for excerpt in got["excerpts"]:
            self.assertEqual(ALPHA[excerpt["start"] : excerpt["end"]], excerpt["text"])
        starts = [excerpt["start"] for excerpt in got["excerpts"]]
        self.assertEqual(starts, sorted(starts))

    def test_the_allowance_limits_how_much_text_comes_back(self):
        long = "Payment is due in thirty days. " * 100
        (self.corpus_dir / A).write_text(long, encoding="utf-8")
        got = self.search().search("When is payment due?", contract=A, max_characters=500)
        self.assertEqual(sum(e["end"] - e["start"] for e in got["excerpts"]), 500)

    def test_the_reranker_decides_which_passage_is_kept_first(self):
        long = "".join(f"Clause {n}: payment is due in thirty days. " for n in range(40))
        long += "Clause 99: payment in Nevada is due at once. "
        (self.corpus_dir / A).write_text(long, encoding="utf-8")
        got = self.search(Prefers("Clause 7:")).search("payment due", contract=A, max_characters=500)
        self.assertTrue(any("Clause 7:" in excerpt["text"] for excerpt in got["excerpts"]))

    def test_something_that_looks_like_an_id_but_is_not_one_is_refused_not_guessed(self):
        with self.assertRaisesRegex(Problem, "No contract has the id"):
            self.search().search("Which law governs?", contract="cuad/alpha agreement.txt")

    def test_a_question_sharing_no_word_with_any_contract_is_refused(self):
        with self.assertRaisesRegex(Problem, "No contract shares a word"):
            self.search().search("zzzz qqqq")

    def test_an_empty_question_and_a_bad_allowance_are_refused(self):
        with self.assertRaises(Problem):
            self.search().search("   ")
        with self.assertRaises(Problem):
            self.search().search("law", max_characters=100)
        with self.assertRaises(Problem):
            self.search().search("law", max_characters=50_000)


if __name__ == "__main__":
    unittest.main()

"""Pairing PDFs with benchmark contracts, and lining PDF text up with clean text."""

import unicodedata
import unittest

from contract_search.data import Question, Span
from contract_search.pdf_loss import align, map_span, marked_chars, pair_pdfs, pdf_question


class Pairing(unittest.TestCase):
    def test_same_name_pairs_whatever_the_case_of_the_ending(self):
        got = pair_pdfs(["cuad/Acme Supply.txt"], ["Acme Supply.PDF", "Other.pdf"])
        self.assertEqual(got, {"cuad/Acme Supply.txt": "Acme Supply.PDF"})

    def test_accents_stored_two_ways_still_pair(self):
        decomposed = unicodedata.normalize("NFD", "cuad/LECLANCHÉ S.A. AGREEMENT.txt")
        got = pair_pdfs([decomposed], ["LECLANCHÉ S.A. AGREEMENT.pdf"])
        self.assertEqual(got[decomposed], "LECLANCHÉ S.A. AGREEMENT.pdf")

    def test_a_longer_name_pairs_only_when_it_is_the_only_one(self):
        self.assertEqual(
            pair_pdfs(["cuad/Harpoon Development Agreement.txt"], ["Harpoon Development Agreement_Option Agreement.pdf"]),
            {"cuad/Harpoon Development Agreement.txt": "Harpoon Development Agreement_Option Agreement.pdf"},
        )
        self.assertEqual(pair_pdfs(["cuad/A.txt"], ["A one.pdf", "A two.pdf"]), {})


class Lining(unittest.TestCase):
    CLEAN = "1. Term.  The Agreement runs for two years.\n2. Law. Governed by the laws of São Paulo."
    # The PDF text has a page header in the middle and different spacing.
    PDF = "1. Term. The Agreement runs\nfor two years.\nPage 1 of 2\n2. Law. Governed by the laws of São Paulo."

    def test_a_marked_span_moves_to_the_same_words_in_the_pdf_text(self):
        alignment = align(self.CLEAN, self.PDF)
        start = self.CLEAN.index("Governed")
        end = len(self.CLEAN)
        kept, pieces = map_span(alignment, start, end)
        self.assertEqual(kept, end - start)
        self.assertEqual([self.PDF[s:e] for s, e in pieces], ["Governed by the laws of São Paulo."])

    def test_words_the_pdf_text_lacks_do_not_count(self):
        pdf = self.PDF.replace("two years", "2 yrs")
        alignment = align(self.CLEAN, pdf)
        start = self.CLEAN.index("runs")
        end = self.CLEAN.index(".\n2.") + 1
        kept, pieces = map_span(alignment, start, end)
        # "runs" and "for" survive with the space between them; "two years." does not.
        self.assertEqual(kept, len("runs for"))
        self.assertEqual([pdf[s:e] for s, e in pieces], ["runs\nfor"])

    def test_a_question_moves_into_pdf_text_and_counts_what_survives(self):
        start = self.CLEAN.index("Governed")
        question = Question("Consider the agreement; which law governs it?", (Span("cuad/a.txt", start, len(self.CLEAN)),))
        moved, kept = pdf_question(question, {"cuad/a.txt": align(self.CLEAN, self.PDF)})
        self.assertEqual(kept, marked_chars(question))
        self.assertEqual(moved.spans[0].file_path, "cuad/a.txt")

    def test_a_question_whose_pdf_is_missing_has_nothing_to_search(self):
        question = Question("q", (Span("cuad/a.txt", 0, 5),))
        self.assertEqual(pdf_question(question, {}), (None, 0))


if __name__ == "__main__":
    unittest.main()

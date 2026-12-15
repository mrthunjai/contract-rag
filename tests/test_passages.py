"""Hand-worked cases for the two ways of cutting a contract."""

import unittest

from contract_search.passages import (
    FIXED_OVERLAP,
    cut,
    fixed_windows,
    sentence_packs,
    sentence_units,
)


class FixedWindows(unittest.TestCase):
    def test_windows_step_by_size_minus_overlap(self):
        text = "a" * 25
        self.assertEqual(
            fixed_windows(text, size=10, overlap=2),
            [(0, 10), (8, 18), (16, 25)],
        )

    def test_text_shorter_than_one_window_is_one_passage(self):
        self.assertEqual(fixed_windows("short", size=10, overlap=2), [(0, 5)])

    def test_text_that_ends_exactly_on_a_window_adds_no_extra_passage(self):
        self.assertEqual(fixed_windows("a" * 10, size=10, overlap=2), [(0, 10)])

    def test_every_character_is_inside_some_passage(self):
        text = "x" * 1_003
        covered = set()
        for start, end in fixed_windows(text, size=100, overlap=20):
            covered.update(range(start, end))
        self.assertEqual(covered, set(range(len(text))))

    def test_white_space_is_trimmed_and_blank_windows_dropped(self):
        text = "ab  " + " " * 4 + "  cd"
        self.assertEqual(fixed_windows(text, size=4, overlap=0), [(0, 2), (10, 12)])

    def test_empty_text_gives_no_passages(self):
        self.assertEqual(fixed_windows("", size=10, overlap=2), [])

    def test_bad_sizes_are_refused(self):
        with self.assertRaises(ValueError):
            fixed_windows("abc", size=0, overlap=0)
        with self.assertRaises(ValueError):
            fixed_windows("abc", size=5, overlap=5)


class SentencePacks(unittest.TestCase):
    def test_units_end_after_sentence_punctuation_and_line_breaks(self):
        text = "One. Two; three\nFour"
        units = [text[start:end] for start, end in sentence_units(text)]
        self.assertEqual(units, ["One. ", "Two; ", "three\n", "Four"])

    def test_a_number_like_3_2_is_not_a_sentence_end(self):
        text = "See Section 3.2 of it. Next."
        units = [text[start:end] for start, end in sentence_units(text)]
        self.assertEqual(units, ["See Section 3.2 of it. ", "Next."])

    def test_sentences_are_packed_until_the_next_would_not_fit(self):
        text = "Aaaa. Bbbb. Cccc. Dddd."
        packs = [text[start:end] for start, end in sentence_packs(text, size=12)]
        self.assertEqual(packs, ["Aaaa. Bbbb.", "Cccc. Dddd."])

    def test_no_pack_is_longer_than_the_size(self):
        text = "Short one. " * 40 + "y" * 95 + ". " + "Tail here."
        for start, end in sentence_packs(text, size=50):
            self.assertLessEqual(end - start, 50)

    def test_a_sentence_longer_than_the_size_is_cut_every_size_characters(self):
        text = "Hi. " + "z" * 25 + ". Bye."
        packs = [text[start:end] for start, end in sentence_packs(text, size=10)]
        self.assertEqual(packs, ["Hi.", "z" * 10, "z" * 10, "z" * 5 + ".", "Bye."])

    def test_packs_do_not_overlap_and_lose_only_white_space(self):
        text = "First line.\n\n\nSecond line here; and more.\nThird."
        packs = sentence_packs(text, size=20)
        for (_, end), (start, _) in zip(packs, packs[1:]):
            self.assertLessEqual(end, start)
        kept = "".join(text[start:end] for start, end in packs)
        self.assertEqual("".join(kept.split()), "".join(text.split()))


class Cut(unittest.TestCase):
    def test_fixed_uses_the_stated_overlap_share(self):
        text = "a" * 300
        self.assertEqual(
            cut(text, "fixed", 100),
            fixed_windows(text, 100, overlap=int(100 * FIXED_OVERLAP)),
        )

    def test_unknown_method_is_refused(self):
        with self.assertRaises(ValueError):
            cut("abc", "paragraphs", 100)


if __name__ == "__main__":
    unittest.main()

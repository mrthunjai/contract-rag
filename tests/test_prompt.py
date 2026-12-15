"""Hand-worked cases for the text a model is shown."""

import unittest

from contract_search.data import Span
from contract_search.prompt import INSTRUCTIONS, MARKER, REPLY_SCHEMA, excerpts, user_blocks

#       0         1         2         3         4         5
#       012345678901234567890123456789012345678901234567890123456789
TEXT = "AAAAAAAAAA BBBBBBBBBB CCCCCCCCCC DDDDDDDDDD EEEEEEEEEE FFFF"
A, B, C, D, E = (Span("c.txt", start, start + 10) for start in (0, 11, 22, 33, 44))


class Excerpts(unittest.TestCase):
    def test_kept_text_is_shown_in_contract_order_not_ranked_order(self):
        self.assertEqual(excerpts(TEXT, [E, A], 100), f"AAAAAAAAAA\n{MARKER}\nEEEEEEEEEE")

    def test_stretches_next_to_each_other_are_joined_without_a_marker(self):
        ranked = [Span("c.txt", 11, 22), Span("c.txt", 0, 11)]
        self.assertEqual(excerpts(TEXT, ranked, 100), "AAAAAAAAAA BBBBBBBBBB")

    def test_everything_past_the_allowance_is_dropped(self):
        self.assertEqual(excerpts(TEXT, [C, A, E], 20), f"AAAAAAAAAA\n{MARKER}\nCCCCCCCCCC")

    def test_the_passage_that_crosses_the_allowance_is_cut_to_fit(self):
        self.assertEqual(excerpts(TEXT, [C, A], 14), f"AAAA\n{MARKER}\nCCCCCCCCCC")

    def test_overlapping_passages_are_counted_once(self):
        ranked = [Span("c.txt", 0, 10), Span("c.txt", 5, 21), E]
        self.assertEqual(excerpts(TEXT, ranked, 31), f"AAAAAAAAAA BBBBBBBBBB\n{MARKER}\nEEEEEEEEEE")

    def test_no_passages_gives_no_text(self):
        self.assertEqual(excerpts(TEXT, [], 100), "")

    def test_passages_from_two_contracts_are_refused(self):
        with self.assertRaises(ValueError):
            excerpts(TEXT, [A, Span("other.txt", 0, 10)], 100)

    def test_accented_text_is_kept_as_written(self):
        text = "Lei aplicável: São Paulo. Foro: Münich."
        self.assertEqual(excerpts(text, [Span("c.txt", 15, 25)], 100), "São Paulo.")


class UserBlocks(unittest.TestCase):
    def test_the_contract_text_comes_before_the_question(self):
        blocks = user_blocks("Some text.", "Consider the X; Is there a cap?")
        self.assertEqual(blocks[0]["text"], "<contract_text>\nSome text.\n</contract_text>")
        self.assertEqual(blocks[1]["text"], "Question: Consider the X; Is there a cap?")
        self.assertNotIn("cache_control", blocks[0])

    def test_only_the_contract_text_is_marked_for_caching(self):
        blocks = user_blocks("Some text.", "Q?", cache=True)
        self.assertEqual(blocks[0]["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("cache_control", blocks[1])


class FixedParts(unittest.TestCase):
    def test_the_instructions_name_the_marker_and_the_three_parts(self):
        for word in (MARKER, "found", "quotes", "answer", "word for word"):
            self.assertIn(word, INSTRUCTIONS)

    def test_the_reply_shape_matches_what_the_grader_reads(self):
        self.assertEqual(set(REPLY_SCHEMA["required"]), {"found", "quotes", "answer"})
        self.assertIs(REPLY_SCHEMA["additionalProperties"], False)

    def test_found_is_written_last_so_it_follows_the_answer(self):
        self.assertEqual(list(REPLY_SCHEMA["properties"]), ["quotes", "answer", "found"])
        self.assertEqual(REPLY_SCHEMA["required"], ["quotes", "answer", "found"])
        self.assertLess(INSTRUCTIONS.index("\nquotes:"), INSTRUCTIONS.index("\nanswer:"))
        self.assertLess(INSTRUCTIONS.index("\nanswer:"), INSTRUCTIONS.index("\nfound:"))


if __name__ == "__main__":
    unittest.main()

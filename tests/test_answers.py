"""Hand-worked cases for grading an answer by the text it quotes."""

import unittest

from contract_search.answers import (
    CORRECT,
    CORRECT_REFUSAL,
    MADE_UP,
    UNREADABLE,
    WRONG_REFUSAL,
    WRONG_TEXT,
    Answer,
    ContractText,
    grade,
    parse_answer,
    rate,
)

#          0         1         2         3         4         5         6         7
#          0123456789012345678901234567890123456789012345678901234567890123456789012345678
TEXT = "This Agreement is governed by the laws of Ohio.\nNeither party may assign it. End."
LAW = (0, 47)  # "This Agreement is governed by the laws of Ohio."
ASSIGN = (48, 76)  # "Neither party may assign it."


class ParseAnswer(unittest.TestCase):
    def test_reads_the_agreed_shape(self):
        answer = parse_answer('{"found": true, "quotes": ["a b"], "answer": "Ohio"}')
        self.assertEqual(answer, Answer(True, ("a b",), "Ohio"))

    def test_the_short_answer_may_be_missing(self):
        self.assertEqual(parse_answer('{"found": false, "quotes": []}'), Answer(False, ()))

    def test_text_that_is_not_json_is_unreadable(self):
        self.assertIsNone(parse_answer("The governing law is Ohio."))
        self.assertIsNone(parse_answer(None))

    def test_the_wrong_shape_is_unreadable(self):
        self.assertIsNone(parse_answer('["found"]'))
        self.assertIsNone(parse_answer('{"found": "yes", "quotes": []}'))
        self.assertIsNone(parse_answer('{"found": true}'))
        self.assertIsNone(parse_answer('{"found": true, "quotes": [1]}'))
        self.assertIsNone(parse_answer('{"found": true, "quotes": "a b"}'))

    def test_accented_text_survives(self):
        answer = parse_answer('{"found": true, "quotes": ["regido pelas leis de São Paulo"]}')
        self.assertEqual(answer.quotes, ("regido pelas leis de São Paulo",))


class Places(unittest.TestCase):
    def setUp(self):
        self.contract = ContractText(TEXT)

    def test_an_exact_quote_is_found_at_its_position(self):
        self.assertEqual(self.contract.places("Neither party may assign it."), [ASSIGN])

    def test_white_space_differences_do_not_matter(self):
        # The quote runs across the line break and has extra spaces.
        places = self.contract.places("  laws of   Ohio. Neither\n\nparty may assign")
        self.assertEqual(places, [(34, 72)])
        self.assertEqual(TEXT[34:72], "laws of Ohio.\nNeither party may assign")

    def test_changed_wording_is_not_found(self):
        self.assertEqual(self.contract.places("Neither party can assign it."), [])
        self.assertEqual(self.contract.places("neither party may assign it."), [])

    def test_a_quote_under_twenty_characters_earns_nothing(self):
        self.assertEqual(self.contract.places("This Agreement is"), [])  # 17
        self.assertEqual(len(self.contract.places("This Agreement is go")), 1)  # 20

    def test_a_repeated_quote_is_found_in_every_place(self):
        contract = ContractText("Each party shall keep records. x Each party shall keep records.")
        self.assertEqual(contract.places("Each party shall keep records."), [(0, 30), (33, 63)])

    def test_accented_text_keeps_its_positions(self):
        text = "Lei aplicável:\tregido pelas leis de São Paulo, Brasil."
        places = ContractText(text).places("regido pelas leis de São Paulo")
        self.assertEqual([text[start:end] for start, end in places], ["regido pelas leis de São Paulo"])


class Grade(unittest.TestCase):
    def setUp(self):
        self.contract = ContractText(TEXT)

    def test_quoting_all_the_marked_text_is_correct(self):
        answer = Answer(True, ("This Agreement is governed by the laws of Ohio.",))
        score = grade(answer, self.contract, [LAW])
        self.assertEqual(score.outcome, CORRECT)
        self.assertEqual((score.marked_chars, score.quoted_chars, score.shared_chars), (47, 47, 47))
        self.assertEqual((score.recall, score.precision), (1.0, 1.0))

    def test_exactly_half_the_marked_text_is_correct(self):
        # The quote is characters 34 to 61. Marked: 47 to 75, which is 28
        # characters, and 14 of them (47 to 61) are inside the quote.
        answer = Answer(True, ("laws of Ohio.\nNeither party",))
        score = grade(answer, self.contract, [(47, 75)])
        self.assertEqual((score.shared_chars, score.marked_chars), (14, 28))
        self.assertEqual(score.outcome, CORRECT)
        self.assertEqual(score.quoted_chars, 27)

    def test_a_trailing_space_in_a_quote_is_not_quoted_text(self):
        with_space = grade(Answer(True, ("laws of Ohio.\nNeither party ",)), self.contract, [ASSIGN])
        without = grade(Answer(True, ("laws of Ohio.\nNeither party",)), self.contract, [ASSIGN])
        self.assertEqual(with_space, without)

    def test_under_half_the_marked_text_is_wrong_text(self):
        answer = Answer(True, ("laws of Ohio.\nNeither party",))  # (34, 61): 13 marked
        score = grade(answer, self.contract, [ASSIGN])
        self.assertEqual((score.shared_chars, score.outcome), (13, WRONG_TEXT))

    def test_quoting_the_wrong_clause_is_wrong_text(self):
        answer = Answer(True, ("Neither party may assign it.",))
        score = grade(answer, self.contract, [LAW])
        self.assertEqual((score.outcome, score.recall, score.precision), (WRONG_TEXT, 0.0, 0.0))

    def test_a_quote_that_is_not_in_the_contract_earns_nothing(self):
        answer = Answer(True, ("This Agreement is governed by the laws of Texas.",))
        score = grade(answer, self.contract, [LAW])
        self.assertEqual(score.outcome, WRONG_TEXT)
        self.assertEqual((score.quotes, score.quotes_located), (1, 0))
        self.assertIsNone(score.precision)

    def test_saying_found_with_no_quote_is_wrong_text(self):
        self.assertEqual(grade(Answer(True, ()), self.contract, [LAW]).outcome, WRONG_TEXT)

    def test_saying_not_found_when_there_is_an_answer_is_a_wrong_refusal(self):
        answer = Answer(False, ("This Agreement is governed by the laws of Ohio.",))
        self.assertEqual(grade(answer, self.contract, [LAW]).outcome, WRONG_REFUSAL)

    def test_two_quotes_add_up_and_overlap_counts_once(self):
        answer = Answer(
            True,
            (
                "This Agreement is governed by the laws of Ohio.",
                "governed by the laws of Ohio.",
                "Neither party may assign it.",
            ),
        )
        score = grade(answer, self.contract, [LAW, ASSIGN])
        self.assertEqual((score.marked_chars, score.quoted_chars, score.shared_chars), (75, 75, 75))
        self.assertEqual((score.quotes, score.quotes_located), (3, 3))

    def test_a_repeated_quote_is_placed_where_the_marked_text_is(self):
        contract = ContractText("Each party shall keep records. x Each party shall keep records.")
        answer = Answer(True, ("Each party shall keep records.",))
        self.assertEqual(grade(answer, contract, [(33, 63)]).outcome, CORRECT)
        # With no marked text to prefer, the earliest place is used.
        self.assertEqual(grade(answer, contract, []).quoted_chars, 30)


class RightPlace(unittest.TestCase):
    """The lenient column: said found, and quoted at least some marked text."""

    def setUp(self):
        self.contract = ContractText(TEXT)

    def test_a_correct_answer_is_in_the_right_place(self):
        score = grade(Answer(True, ["This Agreement is governed by the laws of Ohio."]), self.contract, [LAW])
        self.assertEqual(score.outcome, CORRECT)
        self.assertTrue(score.right_place)

    def test_a_short_quote_inside_the_marked_text_is_wrong_text_but_right_place(self):
        # 20 of 47 marked characters: under half, but it points at the clause.
        score = grade(Answer(True, ["by the laws of Ohio."]), self.contract, [LAW])
        self.assertEqual((score.outcome, score.shared_chars), (WRONG_TEXT, 20))
        self.assertTrue(score.right_place)

    def test_quoting_a_different_clause_is_not_the_right_place(self):
        score = grade(Answer(True, ["Neither party may assign it."]), self.contract, [LAW])
        self.assertEqual((score.outcome, score.shared_chars), (WRONG_TEXT, 0))
        self.assertFalse(score.right_place)

    def test_a_refusal_is_never_the_right_place(self):
        score = grade(Answer(False, ["This Agreement is governed by the laws of Ohio."]), self.contract, [LAW])
        self.assertEqual(score.outcome, WRONG_REFUSAL)
        self.assertFalse(score.right_place)

    def test_a_question_with_no_answer_has_no_right_place(self):
        score = grade(Answer(True, ["Neither party may assign it."]), self.contract, [])
        self.assertEqual(score.outcome, MADE_UP)
        self.assertFalse(score.right_place)


class NoAnswerQuestions(unittest.TestCase):
    def setUp(self):
        self.contract = ContractText(TEXT)

    def test_saying_not_found_is_a_correct_refusal(self):
        score = grade(Answer(False, ()), self.contract, [])
        self.assertEqual(score.outcome, CORRECT_REFUSAL)
        self.assertIsNone(score.recall)

    def test_saying_found_is_made_up_even_with_a_real_quote(self):
        answer = Answer(True, ("Neither party may assign it.",))
        self.assertEqual(grade(answer, self.contract, []).outcome, MADE_UP)

    def test_an_unreadable_reply_counts_against_the_model_either_way(self):
        self.assertEqual(grade(None, self.contract, []).outcome, UNREADABLE)
        self.assertEqual(grade(None, self.contract, [LAW]).outcome, UNREADABLE)


class Rate(unittest.TestCase):
    def test_share_of_questions_with_an_outcome(self):
        contract = ContractText(TEXT)
        scores = [
            grade(Answer(False, ()), contract, []),
            grade(Answer(True, ()), contract, []),
            grade(Answer(True, ()), contract, []),
            grade(None, contract, []),
        ]
        self.assertEqual(rate(scores, MADE_UP), 0.5)
        self.assertEqual(rate(scores, CORRECT_REFUSAL), 0.25)
        self.assertEqual(rate(scores, UNREADABLE), 0.25)

    def test_no_scores_is_an_error(self):
        with self.assertRaises(ValueError):
            rate([], CORRECT)


if __name__ == "__main__":
    unittest.main()

"""Hand-worked cases for the check of the stage 5 task list."""

import unittest

from contract_search.mcp_tasks import copies, expected, named_twice, problems

TEXT = "Opening words.   This Agreement is governed by the laws of Ohio. Closing words."
TEXTS = {"cuad/a.txt": TEXT}
QUOTE = "This Agreement is governed by the laws of Ohio."
START = TEXT.index(QUOTE)


def task(required, forbidden=(), number=1):
    return {"id": number, "group": "g", "prompt": "p", "required": required, "forbidden": list(forbidden)}


class Problems(unittest.TestCase):
    def test_a_true_task_list_has_no_problems(self):
        call = {
            "tool": "get_citation",
            "contract": "cuad/a.txt",
            "quote": QUOTE,
            "found": True,
            "range": [START, START + len(QUOTE)],
        }
        self.assertEqual(problems([task([call])], TEXTS, set()), [])

    def test_a_test_contract_is_refused(self):
        call = {"tool": "search_contracts", "contract": "cuad/a.txt"}
        self.assertIn("test contract", problems([task([call])], TEXTS, {"cuad/a.txt"})[0])

    def test_a_missing_contract_is_reported(self):
        call = {"tool": "search_contracts", "contract": "cuad/b.txt"}
        self.assertIn("no such contract", problems([task([call])], TEXTS, set())[0])

    def test_a_range_past_the_end_is_reported(self):
        call = {"tool": "read_section", "contract": "cuad/a.txt", "range": [0, len(TEXT) + 1]}
        self.assertIn("outside the contract", problems([task([call])], TEXTS, set())[0])

    def test_a_quote_said_to_be_missing_but_present_is_reported(self):
        call = {"tool": "get_citation", "contract": "cuad/a.txt", "quote": QUOTE, "found": False}
        self.assertIn("quote found is True", problems([task([call])], TEXTS, set())[0])

    def test_a_quote_at_another_place_is_reported(self):
        call = {
            "tool": "get_citation",
            "contract": "cuad/a.txt",
            "quote": QUOTE,
            "found": True,
            "range": [0, 10],
        }
        self.assertIn("quote is at", problems([task([call])], TEXTS, set())[0])

    def test_a_tool_cannot_be_required_and_forbidden(self):
        call = {"tool": "read_section", "contract": "cuad/a.txt", "range": [0, 5]}
        found = problems([task([call], forbidden=["read_section"])], TEXTS, set())
        self.assertIn("both required and forbidden", found[0])

    def test_ids_must_count_up_from_one(self):
        self.assertIn("task ids", problems([task([], number=2)], TEXTS, set())[0])


class Expected(unittest.TestCase):
    def test_no_required_calls_reads_as_no_tool(self):
        self.assertEqual(expected(task([])), "no tool")

    def test_two_calls_are_joined_in_order(self):
        calls = [
            {"tool": "search_contracts", "contract": "cuad/a.txt"},
            {"tool": "get_citation", "contract": "cuad/a.txt", "found": False},
        ]
        self.assertEqual(expected(task(calls)), "search_contracts, then get_citation (not found)")


def sentences(count, word):
    return " ".join(f"Clause {n}: the {word} shall deliver goods number {n} on the agreed day." for n in range(count))


SIGNED = "Licence Agreement dated 21 December 2015 between Açaí Foods and Beta Bank. " + sentences(40, "supplier")
FORM = "FORM OF Licence Agreement dated ____ between Açaí Foods and Beta Bank. " + sentences(40, "supplier")
OTHER = "Lease between Gamma Stores and Delta Land. " + sentences(40, "landlord")
SAME_TEMPLATE = sentences(20, "supplier") + " " + " ".join(f"Schedule {n}: Omega Mills alone decides item {n} of the plan." for n in range(60))
ALL = {"cuad/signed.txt": SIGNED, "cuad/form.txt": FORM, "cuad/other.txt": OTHER, "cuad/template.txt": SAME_TEMPLATE}


class Copies(unittest.TestCase):
    def test_an_unsigned_form_and_the_signed_agreement_are_copies(self):
        self.assertEqual(copies("cuad/signed.txt", ALL), ["cuad/form.txt"])
        self.assertEqual(copies("cuad/form.txt", ALL), ["cuad/signed.txt"])

    def test_a_different_agreement_is_not_a_copy(self):
        self.assertEqual(copies("cuad/other.txt", ALL), [])

    def test_sharing_part_of_a_template_is_not_being_a_copy(self):
        self.assertEqual(copies("cuad/template.txt", ALL), [])

    def test_a_request_in_words_for_an_agreement_held_twice_is_reported(self):
        call = {"tool": "search_contracts", "contract": "cuad/form.txt"}
        asked = {**task([call], number=5), "prompt": "How long does the Açaí Foods licence run?"}
        found = named_twice([asked], ALL)
        self.assertEqual(list(found), [5])
        self.assertIn("cuad/signed.txt", found[5])

    def test_a_request_that_gives_the_id_says_which_copy_it_means(self):
        call = {"tool": "read_section", "contract": "cuad/form.txt", "range": [0, 10]}
        asked = {**task([call]), "prompt": "Show characters 0 to 10 of cuad/form.txt."}
        self.assertEqual(named_twice([asked], ALL), {})

    def test_a_request_in_words_for_an_agreement_held_once_is_fine(self):
        call = {"tool": "search_contracts", "contract": "cuad/other.txt"}
        self.assertEqual(named_twice([task([call])], ALL), {})


if __name__ == "__main__":
    unittest.main()

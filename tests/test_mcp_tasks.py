"""Hand-worked cases for the check of the stage 5 task list."""

import unittest

from contract_search.mcp_tasks import expected, problems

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


if __name__ == "__main__":
    unittest.main()

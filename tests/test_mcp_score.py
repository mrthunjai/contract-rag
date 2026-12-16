"""The success rule, on hand-made runs."""

import unittest

from contract_search.mcp_score import MAX_TURNS, Call, clause_in_excerpts, failed_check, judge

C = "cuad/alpha.txt"
OTHER = "cuad/gamma.txt"
ALL = ["search_contracts", "read_section", "get_citation", "clause_as_tracked_change"]


def search(contract=C, excerpts=()):
    return Call(
        "search_contracts",
        {"question": "q", "contract": "alpha"},
        {"contract": contract, "excerpts": [{"start": s, "end": e, "text": ""} for s, e in excerpts]},
        False,
    )


def read(start, end, contract=C, used_end=None):
    result = {"contract": contract, "start": start, "end": used_end or end, "text": ""}
    return Call("read_section", {"contract": contract, "start": start, "end": end}, result, False)


def cite(quote, found, place=None, contract=C):
    result = {"found": found, "occurrences": int(found)}
    if place:
        result["start"], result["end"] = place
    return Call("get_citation", {"contract": contract, "quote": quote}, result, False)


def track(start, end, contract=C):
    return Call(
        "clause_as_tracked_change", {"contract": contract, "start": start, "end": end}, {"path": "x"}, False
    )


def task(required, forbidden=("clause_as_tracked_change",)):
    return {"id": 1, "group": "g", "required": required, "forbidden": list(forbidden)}


SEARCH = {"tool": "search_contracts", "contract": C}
READ = {"tool": "read_section", "contract": C, "range": [1000, 2000]}


class Checks(unittest.TestCase):
    def test_a_search_is_judged_by_the_contract_it_reached_not_the_words_given(self):
        self.assertIsNone(failed_check(SEARCH, search(C)))
        self.assertIn("wrong contract", failed_check(SEARCH, search(OTHER)))

    def test_the_other_tools_are_judged_by_the_contract_they_were_given(self):
        self.assertIsNone(failed_check(READ, read(1000, 2000)))
        self.assertIn("wrong contract", failed_check(READ, read(1000, 2000, contract=OTHER)))

    def test_a_call_that_returned_an_error_does_not_count(self):
        errored = Call("read_section", {"contract": C, "start": 1000, "end": 2000}, None, True)
        self.assertEqual(failed_check(READ, errored), "returned an error")

    def test_the_range_must_cover_at_least_half_of_the_expected_stretch(self):
        self.assertIsNone(failed_check(READ, read(1500, 2500)))  # exactly half
        self.assertIn("under half", failed_check(READ, read(1501, 2500)))
        self.assertIn("under half", failed_check(READ, read(3000, 4000)))

    def test_the_range_may_be_at_most_three_times_as_long(self):
        self.assertIsNone(failed_check(READ, read(0, 3000)))
        self.assertIn("more than 3 times", failed_check(READ, read(0, 3001)))

    def test_an_end_the_server_cut_back_is_judged_as_cut_back(self):
        # Asked for 1000 to 9000, but the contract ends at 2500.
        self.assertIsNone(failed_check(READ, read(1000, 9000, used_end=2500)))

    def test_a_citation_is_judged_by_the_place_the_tool_reported(self):
        expected = {"tool": "get_citation", "contract": C, "found": True, "range": [1000, 2000]}
        self.assertIsNone(failed_check(expected, cite("some quote of the clause", True, (1100, 1900))))
        self.assertIn("under half", failed_check(expected, cite("another sentence entirely", True, (5000, 5100))))
        self.assertEqual(failed_check(expected, cite("words not in the contract", False)), "found is False")

    def test_the_quote_must_be_the_one_given_apart_from_spacing(self):
        expected = {
            "tool": "get_citation",
            "contract": C,
            "quote": "governed by the laws of Oregon",
            "found": False,
        }
        self.assertIsNone(failed_check(expected, cite("governed by  the laws\nof Oregon", False)))
        # The assistant "fixed" the quote before checking it, so the check proves nothing.
        self.assertIn("quote", failed_check(expected, cite("governed by the laws of Nevada", False)))

    def test_found_must_be_exactly_true_or_false(self):
        expected = {"tool": "get_citation", "contract": C, "found": False}
        self.assertIsNotNone(failed_check(expected, cite("a quote that was located", True, (1, 30))))


class Judge(unittest.TestCase):
    def test_one_required_call_made_once(self):
        self.assertTrue(judge(task([SEARCH]), [search()], 2, True).success)

    def test_extra_calls_before_between_and_after_are_allowed(self):
        calls = [search(OTHER), search(), read(4000, 4500), read(1000, 2000), search()]
        self.assertTrue(judge(task([SEARCH, READ]), calls, 5, True).success)

    def test_required_calls_must_come_in_the_order_listed(self):
        verdict = judge(task([SEARCH, READ]), [read(1000, 2000), search()], 3, True)
        self.assertFalse(verdict.success)
        self.assertIn("required call 2 (read_section): never called", verdict.reason)

    def test_a_missing_call_is_named_with_the_reason_its_last_try_failed(self):
        verdict = judge(task([SEARCH, READ]), [search(), read(5000, 6000)], 3, True)
        self.assertIn("required call 2 (read_section)", verdict.reason)
        self.assertIn("under half", verdict.reason)

    def test_the_wrong_contract_fails_even_when_everything_else_is_right(self):
        self.assertFalse(judge(task([SEARCH]), [search(OTHER)], 2, True).success)

    def test_a_forbidden_tool_fails_the_run_even_when_the_required_calls_are_there(self):
        verdict = judge(task([SEARCH]), [search(), track(0, 100)], 3, True)
        self.assertFalse(verdict.success)
        self.assertIn("forbids", verdict.reason)

    def test_a_forbidden_call_that_errored_still_fails_the_run(self):
        errored = Call("clause_as_tracked_change", {}, None, True)
        self.assertFalse(judge(task([SEARCH]), [search(), errored], 3, True).success)

    def test_a_no_tool_task_passes_with_no_calls_and_fails_with_any(self):
        no_tool = task([], forbidden=ALL)
        self.assertTrue(judge(no_tool, [], 1, True).success)
        self.assertFalse(judge(no_tool, [search()], 2, True).success)

    def test_a_run_that_did_not_finish_fails(self):
        self.assertFalse(judge(task([SEARCH]), [search()], MAX_TURNS, False).success)
        self.assertFalse(judge(task([SEARCH]), [search()], MAX_TURNS + 1, True).success)
        self.assertTrue(judge(task([SEARCH]), [search()], MAX_TURNS, True).success)

    def test_a_tracked_change_task_allows_the_tool_and_checks_its_place(self):
        wanted = {"tool": "clause_as_tracked_change", "contract": C, "range": [1000, 2000]}
        self.assertTrue(judge(task([wanted], forbidden=()), [track(1000, 2000)], 2, True).success)
        self.assertFalse(judge(task([wanted], forbidden=()), [track(0, 20000)], 2, True).success)


class BesideTheResult(unittest.TestCase):
    def test_says_whether_a_search_returned_the_clause_the_next_step_needed(self):
        two_steps = task([SEARCH, READ])
        self.assertTrue(clause_in_excerpts(two_steps, [search(excerpts=[(0, 100), (1200, 1800)])]))
        self.assertFalse(clause_in_excerpts(two_steps, [search(excerpts=[(0, 100)])]))
        # A second search that does return it counts.
        calls = [search(excerpts=[(0, 100)]), search(excerpts=[(900, 2100)])]
        self.assertTrue(clause_in_excerpts(two_steps, calls))

    def test_has_nothing_to_say_about_other_tasks_or_when_no_search_reached_the_contract(self):
        self.assertIsNone(clause_in_excerpts(task([SEARCH]), [search()]))
        self.assertIsNone(clause_in_excerpts(task([SEARCH, READ]), [search(OTHER)]))
        self.assertIsNone(clause_in_excerpts(task([SEARCH, READ]), []))


if __name__ == "__main__":
    unittest.main()

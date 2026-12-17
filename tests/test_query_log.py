"""The query log: one line per tool call, and never what was asked unless told to."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from contract_search.query_log import QueryLog, count, read, summary

WHEN = datetime(2026, 12, 17, 10, 2, 11, tzinfo=timezone.utc)


class Count(unittest.TestCase):
    def test_a_search_counts_its_excerpts(self):
        self.assertEqual(count({"contract": "c", "excerpts": [{}, {}, {}]}), 3)

    def test_a_quote_counts_the_places_it_was_found(self):
        self.assertEqual(count({"found": True, "occurrences": 2}), 2)
        self.assertEqual(count({"found": False, "occurrences": 0}), 0)

    def test_a_stretch_read_or_a_file_written_counts_as_one(self):
        self.assertEqual(count({"contract": "c", "start": 0, "end": 5, "text": "abcde"}), 1)
        self.assertEqual(count({"path": "/x.docx", "uri": "file:///x.docx"}), 1)


class Log(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "out" / "log.jsonl"

    def test_a_call_is_one_line_with_the_tool_the_time_and_the_count(self):
        log = QueryLog(self.path, now=lambda: WHEN)
        got = log.around("search_contracts", {"question": "São Paulo?"}, lambda: {"excerpts": [{}, {}]})
        self.assertEqual(got, {"excerpts": [{}, {}]})
        [line] = read(self.path)
        self.assertEqual(line["time"], "2026-12-17T10:02:11Z")
        self.assertEqual((line["tool"], line["ok"], line["results"]), ("search_contracts", True, 2))
        self.assertNotIn("inputs", line)
        self.assertNotIn("São Paulo", self.path.read_text(encoding="utf-8"))

    def test_a_call_that_fails_is_noted_and_the_failure_still_reaches_the_caller(self):
        log = QueryLog(self.path, now=lambda: WHEN)

        def fails():
            raise ValueError("no such contract")

        with self.assertRaises(ValueError):
            log.around("read_section", {"contract": "x"}, fails)
        [line] = read(self.path)
        self.assertEqual((line["ok"], line["results"]), (False, 0))

    def test_inputs_are_written_when_asked_for_with_their_letters_intact(self):
        log = QueryLog(self.path, with_questions=True, now=lambda: WHEN)
        log.around("search_contracts", {"question": "Größe in São Paulo?"}, lambda: {"excerpts": []})
        self.assertEqual(read(self.path)[0]["inputs"], {"question": "Größe in São Paulo?"})

    def test_with_no_file_nothing_is_written_and_the_tool_still_answers(self):
        self.assertEqual(QueryLog(None).around("read_section", {}, lambda: {"text": "a"}), {"text": "a"})
        self.assertFalse(self.path.exists())

    def test_a_log_that_cannot_be_written_does_not_stop_the_tool(self):
        blocked = Path(self.path.parent.parent) / "file"
        blocked.write_text("not a folder")
        log = QueryLog(blocked / "log.jsonl")
        self.assertEqual(log.around("read_section", {}, lambda: {"text": "a"}), {"text": "a"})

    def test_a_line_cut_short_is_passed_over_when_reading(self):
        log = QueryLog(self.path, now=lambda: WHEN)
        log.around("read_section", {}, lambda: {"text": "a"})
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write('{"time": "2026-12-17T10:0')
        self.assertEqual(len(read(self.path)), 1)


class Summary(unittest.TestCase):
    def test_one_line_per_tool_with_calls_failures_and_typical_figures(self):
        lines = [
            {"time": "2026-12-17T10:00:00Z", "tool": "search_contracts", "ok": True, "results": 28, "ms": 600},
            {"time": "2026-12-17T10:01:00Z", "tool": "search_contracts", "ok": True, "results": 30, "ms": 800},
            {"time": "2026-12-17T10:02:00Z", "tool": "read_section", "ok": False, "results": 0, "ms": 1},
        ]
        text = summary(lines)
        self.assertIn("3 calls", text[0])
        self.assertEqual(text[2].split(), ["read_section", "1", "1", "1", "-"])
        self.assertEqual(text[3].split(), ["search_contracts", "2", "0", "700", "29"])

    def test_an_empty_log_says_so(self):
        self.assertEqual(summary([]), ["No calls logged."])


if __name__ == "__main__":
    unittest.main()

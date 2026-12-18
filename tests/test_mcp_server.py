"""The server as an MCP client sees it: the tool list, results and errors.

A real MCP client is connected to the server inside this process. The search
is a made-up one, so no model is loaded. Skipped when the MCP SDK is not
installed.
"""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

try:
    from mcp import Client
except ImportError:
    Client = None

if Client is not None:
    from contract_search.mcp_server import build, lazily
    from contract_search.tools import Library, Problem

TEXT = (
    "Supply Agreement between Alpha Widgets and Beta Metals.\n"
    "This Agreement is governed by the laws of Nevada.\n"
)
A = "cuad/alpha.txt"


class FakeSearch:
    def __init__(self):
        self.asked = []

    def search(self, question, contract, max_characters, collection=None):
        self.asked.append((question, contract, max_characters, collection))
        if contract == "nothing.txt":
            raise Problem("No contract has the id 'nothing.txt'.")
        return {
            "collection": "benchmark",
            "contract": A,
            "contract_opening": "Supply Agreement",
            "contract_characters": len(TEXT),
            "other_contracts": [{"contract": "cuad/beta.txt", "contract_opening": "Lease"}],
            "excerpts": [{"start": 0, "end": 16, "text": "Supply Agreement"}],
        }


@unittest.skipIf(Client is None, "the MCP SDK is not installed")
class Server(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        corpus = Path(folder.name) / "corpus"
        (corpus / "cuad").mkdir(parents=True)
        (corpus / A).write_text(TEXT, encoding="utf-8")
        self.out = Path(folder.name) / "out"
        self.search = FakeSearch()
        self.server = build(Library(corpus, [A], self.out), lambda: self.search)

    def call(self, name, arguments):
        async def go():
            async with Client(self.server) as client:
                return await client.call_tool(name, arguments)

        return asyncio.run(go())

    def tools(self):
        async def go():
            async with Client(self.server) as client:
                return (await client.list_tools()).tools, client.instructions

        return asyncio.run(go())

    def test_the_five_tools_are_listed_each_with_a_description_and_both_schemas(self):
        tools, instructions = self.tools()
        # Stage 7c (18 Dec 2026) added the fifth, for adding a contract of your own.
        self.assertEqual(
            [tool.name for tool in tools],
            ["search_contracts", "read_section", "get_citation", "clause_as_tracked_change", "add_contract"],
        )
        for tool in tools:
            self.assertTrue(tool.title)
            self.assertGreater(len(tool.description), 80)
            self.assertEqual(tool.input_schema["type"], "object")
            self.assertEqual(tool.output_schema["type"], "object")
            for field in tool.input_schema["properties"].values():
                self.assertTrue(field.get("description"), f"{tool.name} has an input with no description")
        self.assertIn("462", instructions)

    def test_the_wording_never_names_a_tool_by_its_bare_name(self):
        # Claude Code shows the tools as mcp__contract-search__read_section and so on.
        # In the stage 5 run a model copied a bare name and called a tool that was not there.
        tools, instructions = self.tools()
        names = [tool.name for tool in tools]
        for name in names:
            self.assertNotIn(name, instructions)
        for tool in tools:
            self.assertNotIn(tool.name, tool.description)
            # The SDK titles a tool's own schemas with the tool's name; that is
            # not a pointer to another tool, so only the other three are looked for.
            schemas = json.dumps(tool.input_schema) + json.dumps(tool.output_schema)
            for name in names:
                if name != tool.name:
                    self.assertNotIn(name, tool.description + schemas)

    def test_a_search_result_carries_the_next_best_contracts(self):
        result = self.call("search_contracts", {"question": "Which law governs?", "contract": "supply agreement"})
        self.assertEqual(
            result.structured_content["other_contracts"],
            [{"contract": "cuad/beta.txt", "contract_opening": "Lease"}],
        )

    def logged(self, with_questions=False):
        from contract_search.query_log import QueryLog, read

        path = self.out / "log.jsonl"
        self.server = build(
            Library(self.out.parent / "corpus", [A], self.out), lambda: self.search, QueryLog(path, with_questions)
        )
        return lambda: read(path)

    def test_every_tool_call_is_noted_in_the_query_log_without_what_was_asked(self):
        lines = self.logged()
        self.call("search_contracts", {"question": "Qual é a lei aplicável?", "contract": "supply agreement"})
        self.call("read_section", {"contract": A, "start": 0, "end": 16})
        self.call("get_citation", {"contract": A, "quote": "Supply Agreement between"})
        self.call("clause_as_tracked_change", {"contract": A, "start": 0, "end": 16})
        self.call("read_section", {"contract": "cuad/none.txt", "start": 0, "end": 5})
        noted = lines()
        self.assertEqual(
            [(line["tool"], line["ok"], line["results"]) for line in noted],
            [
                ("search_contracts", True, 1),
                ("read_section", True, 1),
                ("get_citation", True, 1),
                ("clause_as_tracked_change", True, 1),
                ("read_section", False, 0),
            ],
        )
        for line in noted:
            self.assertEqual(sorted(line), ["ms", "ok", "results", "time", "tool"])
        written = (self.out / "log.jsonl").read_text(encoding="utf-8")
        for private in ("lei aplicável", "supply agreement", "cuad/", "Supply Agreement between"):
            self.assertNotIn(private, written)

    def test_the_inputs_are_written_only_when_asked_for(self):
        lines = self.logged(with_questions=True)
        self.call("search_contracts", {"question": "Qual é a lei aplicável?", "contract": "supply agreement"})
        self.assertEqual(lines()[0]["inputs"]["question"], "Qual é a lei aplicável?")

    def test_only_the_tools_that_write_files_are_marked_as_changing_something(self):
        tools, _ = self.tools()
        marks = {tool.name: tool.annotations.read_only_hint for tool in tools}
        self.assertEqual(
            marks,
            {
                "search_contracts": True,
                "read_section": True,
                "get_citation": True,
                "clause_as_tracked_change": False,
                # Added in stage 7c: it copies the file into my_contracts/.
                "add_contract": False,
            },
        )
        for tool in tools:
            self.assertFalse(tool.annotations.destructive_hint)
            self.assertFalse(tool.annotations.open_world_hint)

    def test_what_a_search_requires_and_what_it_defaults_to(self):
        tools, _ = self.tools()
        schema = tools[0].input_schema
        self.assertEqual(schema["required"], ["question"])
        self.assertEqual(schema["properties"]["max_characters"]["default"], 12_000)
        self.assertEqual(schema["properties"]["max_characters"]["minimum"], 500)
        self.assertEqual(schema["properties"]["max_characters"]["maximum"], 12_000)
        self.call("search_contracts", {"question": "Which law governs?"})
        # Since stage 7c the search is also told which collection; none given is None.
        self.assertEqual(self.search.asked, [("Which law governs?", None, 12_000, None)])

    def test_a_result_comes_back_as_data_and_as_text(self):
        result = self.call("read_section", {"contract": A, "start": 0, "end": 16})
        self.assertFalse(result.is_error)
        self.assertEqual(result.structured_content["text"], "Supply Agreement")
        self.assertIn("Supply Agreement", result.content[0].text)

    def test_a_quote_that_is_not_there_is_a_normal_result(self):
        result = self.call(
            "get_citation", {"contract": A, "quote": "governed by the laws of Oregon"}
        )
        self.assertFalse(result.is_error)
        self.assertEqual(result.structured_content, {"found": False, "occurrences": 0})

    def test_a_problem_is_an_error_the_assistant_can_read(self):
        result = self.call("read_section", {"contract": "cuad/none.txt", "start": 0, "end": 5})
        self.assertTrue(result.is_error)
        # The message once named the tool as "search_contracts"; it now says what
        # the tool does, because a client may show the tools under longer names.
        self.assertIn("search tool", result.content[0].text)
        result = self.call("search_contracts", {"question": "law", "contract": "nothing.txt"})
        self.assertTrue(result.is_error)
        self.assertIn("No contract has the id", result.content[0].text)

    def test_inputs_outside_the_stated_limits_are_refused_before_the_tool_runs(self):
        result = self.call("search_contracts", {"question": "law", "max_characters": 50_000})
        self.assertTrue(result.is_error)
        self.assertEqual(self.search.asked, [])
        self.assertTrue(self.call("get_citation", {"contract": A, "quote": "short"}).is_error)
        self.assertTrue(self.call("read_section", {"contract": A, "start": -1, "end": 5}).is_error)

    def test_the_tracked_change_returns_a_link_to_a_file_that_exists(self):
        start = TEXT.index("This Agreement")
        result = self.call(
            "clause_as_tracked_change", {"contract": A, "start": start, "end": len(TEXT)}
        )
        self.assertFalse(result.is_error)
        made = result.structured_content
        self.assertTrue(Path(made["path"]).is_file())
        [link] = [block for block in result.content if block.type == "resource_link"]
        self.assertEqual(str(link.uri), made["uri"])
        self.assertTrue(link.name.endswith(".docx"))
        self.assertIn("wordprocessingml", link.mime_type)


@unittest.skipIf(Client is None, "the MCP SDK is not installed")
class Lazily(unittest.TestCase):
    def test_the_search_is_built_once_and_only_when_asked_for(self):
        built = []
        get = lazily(lambda: built.append("built") or "the search")
        self.assertEqual(built, [])
        self.assertEqual(get(), "the search")
        self.assertEqual(get(), "the search")
        self.assertEqual(built, ["built"])


if __name__ == "__main__":
    unittest.main()

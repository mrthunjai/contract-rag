"""The server as an MCP client sees it: the tool list, results and errors.

A real MCP client is connected to the server inside this process. The search
is a made-up one, so no model is loaded. Skipped when the MCP SDK is not
installed.
"""

import asyncio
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

    def search(self, question, contract, max_characters):
        self.asked.append((question, contract, max_characters))
        if contract == "nothing.txt":
            raise Problem("No contract has the id 'nothing.txt'.")
        return {
            "contract": A,
            "contract_opening": "Supply Agreement",
            "contract_characters": len(TEXT),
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

    def test_the_four_tools_are_listed_each_with_a_description_and_both_schemas(self):
        tools, instructions = self.tools()
        self.assertEqual(
            [tool.name for tool in tools],
            ["search_contracts", "read_section", "get_citation", "clause_as_tracked_change"],
        )
        for tool in tools:
            self.assertTrue(tool.title)
            self.assertGreater(len(tool.description), 80)
            self.assertEqual(tool.input_schema["type"], "object")
            self.assertEqual(tool.output_schema["type"], "object")
            for field in tool.input_schema["properties"].values():
                self.assertTrue(field.get("description"), f"{tool.name} has an input with no description")
        self.assertIn("462", instructions)

    def test_only_the_tool_that_writes_a_file_is_marked_as_changing_something(self):
        tools, _ = self.tools()
        marks = {tool.name: tool.annotations.read_only_hint for tool in tools}
        self.assertEqual(
            marks,
            {
                "search_contracts": True,
                "read_section": True,
                "get_citation": True,
                "clause_as_tracked_change": False,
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
        self.assertEqual(self.search.asked, [("Which law governs?", None, 12_000)])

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
        self.assertIn("search_contracts", result.content[0].text)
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

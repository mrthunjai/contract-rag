"""The own client's loop, with a made-up model and a made-up server. No call is paid for."""

import asyncio
import unittest
from types import SimpleNamespace

from contract_search.mcp_ask import EFFORT, MODEL, refusal, result_blocks, run_task, tool_definitions
from contract_search.mcp_score import MAX_TURNS


def text(words):
    return SimpleNamespace(type="text", text=words)


def tool_use(number, name, arguments):
    return SimpleNamespace(type="tool_use", id=f"call_{number}", name=name, input=arguments)


def response(blocks, stop_reason):
    usage = SimpleNamespace(
        input_tokens=100, output_tokens=10, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    return SimpleNamespace(content=blocks, stop_reason=stop_reason, usage=usage)


class FakeModel:
    """Replies with the next scripted response and remembers what it was sent."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.messages = SimpleNamespace(create=self.create)

    async def create(self, **request):
        # The loop appends to one list, so keep a copy of it as it was at this call.
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]


class FakeServer:
    def __init__(self):
        self.called = []

    async def call_tool(self, name, arguments):
        self.called.append((name, arguments))
        if name == "read_section" and arguments.get("contract") == "bad":
            return SimpleNamespace(
                content=[text("Error executing tool read_section: no such id")],
                structured_content=None,
                is_error=True,
            )
        return SimpleNamespace(
            content=[text('{"contract": "cuad/a.txt"}')],
            structured_content={"contract": "cuad/a.txt"},
            is_error=False,
        )


def run(model, server, system="instructions"):
    return asyncio.run(run_task(model, server, [{"name": "search_contracts"}], system, "the request"))


class RunTask(unittest.TestCase):
    def test_an_answer_in_words_needs_one_turn_and_no_calls(self):
        model, server = FakeModel([response([text("Paris.")], "end_turn")]), FakeServer()
        record = run(model, server)
        self.assertEqual(record["calls"], [])
        self.assertEqual((record["turns"], record["finished"], record["reply"]), (1, True, "Paris."))
        self.assertEqual(server.called, [])

    def test_the_model_is_sent_the_request_the_tools_and_nothing_else_of_ours(self):
        model = FakeModel([response([text("ok")], "end_turn")])
        run(model, FakeServer())
        [request] = model.requests
        self.assertEqual(request["model"], MODEL)
        self.assertEqual(request["system"], "instructions")
        self.assertEqual(request["tools"], [{"name": "search_contracts"}])
        self.assertEqual(request["messages"], [{"role": "user", "content": "the request"}])
        self.assertEqual(request["output_config"], {"effort": EFFORT})

    def test_a_server_with_no_instructions_sends_no_system_prompt(self):
        model = FakeModel([response([text("ok")], "end_turn")])
        run(model, FakeServer(), system=None)
        self.assertNotIn("system", model.requests[0])

    def test_a_tool_call_is_made_recorded_and_its_result_sent_back(self):
        asked = response([tool_use(1, "search_contracts", {"question": "law?"})], "tool_use")
        model, server = FakeModel([asked, response([text("Nevada.")], "end_turn")]), FakeServer()
        record = run(model, server)
        self.assertEqual(server.called, [("search_contracts", {"question": "law?"})])
        self.assertEqual(
            record["calls"],
            [
                {
                    "tool": "search_contracts",
                    "input": {"question": "law?"},
                    "result": {"contract": "cuad/a.txt"},
                    "error": False,
                }
            ],
        )
        self.assertEqual((record["turns"], record["finished"], record["reply"]), (2, True, "Nevada."))
        second = model.requests[1]["messages"]
        self.assertEqual(second[1], {"role": "assistant", "content": asked.content})
        [sent_back] = second[2]["content"]
        self.assertEqual(sent_back["tool_use_id"], "call_1")
        self.assertFalse(sent_back["is_error"])
        self.assertEqual(sent_back["content"], [{"type": "text", "text": '{"contract": "cuad/a.txt"}'}])

    def test_two_calls_in_one_turn_are_both_made_and_answered_together(self):
        asked = response(
            [
                tool_use(1, "search_contracts", {"question": "a"}),
                tool_use(2, "search_contracts", {"question": "b"}),
            ],
            "tool_use",
        )
        model = FakeModel([asked, response([text("done")], "end_turn")])
        record = run(model, FakeServer())
        self.assertEqual(len(record["calls"]), 2)
        ids = [block["tool_use_id"] for block in model.requests[1]["messages"][2]["content"]]
        self.assertEqual(ids, ["call_1", "call_2"])

    def test_a_tool_error_is_recorded_and_shown_to_the_model_as_an_error(self):
        asked = response([tool_use(1, "read_section", {"contract": "bad"})], "tool_use")
        model = FakeModel([asked, response([text("sorry")], "end_turn")])
        record = run(model, FakeServer())
        self.assertEqual(record["calls"][0]["error"], True)
        self.assertIsNone(record["calls"][0]["result"])
        self.assertTrue(model.requests[1]["messages"][2]["content"][0]["is_error"])

    def test_a_model_that_never_stops_calling_tools_is_stopped_and_not_finished(self):
        model = FakeModel([response([tool_use(1, "search_contracts", {"question": "a"})], "tool_use")])
        record = run(model, FakeServer())
        self.assertEqual(record["turns"], MAX_TURNS)
        self.assertFalse(record["finished"])
        self.assertEqual(len(model.requests), MAX_TURNS)

    def test_a_refusal_or_a_cut_off_reply_is_not_finished(self):
        for stop_reason in ("refusal", "max_tokens"):
            record = run(FakeModel([response([text("")], stop_reason)]), FakeServer())
            self.assertFalse(record["finished"])
            self.assertEqual(record["stopped"], stop_reason)

    def test_tokens_and_cost_are_added_up_over_the_turns(self):
        asked = response([tool_use(1, "search_contracts", {"question": "a"})], "tool_use")
        record = run(FakeModel([asked, response([text("x")], "end_turn")]), FakeServer())
        self.assertEqual(record["usage"], {"input": 200, "cache_write": 0, "cache_read": 0, "output": 20})
        # 200 tokens read at $2 and 20 written at $10, per million.
        self.assertAlmostEqual(record["cost"], (200 * 2 + 20 * 10) / 1_000_000)


class Shapes(unittest.TestCase):
    def test_a_tool_is_passed_on_with_its_name_description_and_inputs(self):
        tool = SimpleNamespace(name="read_section", description="Reads.", input_schema={"type": "object"})
        self.assertEqual(
            tool_definitions([tool]),
            [{"name": "read_section", "description": "Reads.", "input_schema": {"type": "object"}}],
        )

    def test_a_link_to_a_file_reaches_the_model_as_a_line_of_text(self):
        link = SimpleNamespace(type="resource_link", name="clause.docx", uri="file:///tmp/clause.docx")
        result = SimpleNamespace(content=[text("{}"), link])
        self.assertEqual(
            result_blocks(result),
            [
                {"type": "text", "text": "{}"},
                {"type": "text", "text": "File: clause.docx (file:///tmp/clause.docx)"},
            ],
        )
        self.assertEqual(len(result_blocks(SimpleNamespace(content=[]))), 1)


class RunOnce(unittest.TestCase):
    TOOLS = [{"name": "search_contracts"}]

    def saved(self, runs, tools=None, model=MODEL):
        return {"runs": [{}] * runs, "tools": tools or self.TOOLS, "model": model, "effort": EFFORT}

    def test_a_first_run_is_allowed(self):
        self.assertIsNone(refusal(None, self.TOOLS, 30))

    def test_a_finished_result_is_never_run_again(self):
        self.assertIn("already exists", refusal(self.saved(30), self.TOOLS, 30))

    def test_a_run_that_stopped_half_way_may_be_finished(self):
        self.assertIsNone(refusal(self.saved(12), self.TOOLS, 30))

    def test_but_not_after_the_tools_or_the_model_changed(self):
        changed = [{"name": "search_contracts", "description": "new words"}]
        self.assertIn("changed", refusal(self.saved(12, tools=changed), self.TOOLS, 30))
        self.assertIn("changed", refusal(self.saved(12, model="another"), self.TOOLS, 30))


if __name__ == "__main__":
    unittest.main()

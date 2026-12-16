"""Reading Claude Code's JSON lines into a run record. No Claude Code is started.

The lines below are written by hand from the documented shape of the stream
(code.claude.com/docs/en/agent-sdk/typescript). Skipped when the MCP SDK is
not installed, because the server's name is read from the server module.
"""

import json
import unittest
from pathlib import Path

try:
    import mcp  # noqa: F401
except ImportError:
    mcp = None

if mcp is not None:
    from contract_search.mcp_claude_code import (
        EFFORT,
        ENVIRONMENT,
        MODEL,
        command,
        environment,
        never_reached_the_model,
        read_stream,
        refusal,
        server_config,
    )

C = "cuad/alpha.txt"


def init():
    return {
        "type": "system",
        "subtype": "init",
        "model": "claude-sonnet-5-5",
        "tools": ["mcp__contract-search__search_contracts"],
        "mcp_servers": [{"name": "contract-search", "status": "connected"}],
    }


def assistant(message_id, *blocks):
    return {"type": "assistant", "message": {"id": message_id, "content": list(blocks)}}


def tool_use(call_id, tool, arguments):
    return {"type": "tool_use", "id": call_id, "name": f"mcp__contract-search__{tool}", "input": arguments}


def tool_result(call_id, content, is_error=False, structured=None):
    block = {"type": "tool_result", "tool_use_id": call_id, "content": content, "is_error": is_error}
    event = {"type": "user", "message": {"role": "user", "content": [block]}}
    if structured is not None:
        event["tool_use_result"] = structured
    return event


def result(subtype="success", is_error=False, turns=2, text="Nevada."):
    return {
        "type": "result",
        "subtype": subtype,
        "is_error": is_error,
        "result": text,
        "num_turns": turns,
        "total_cost_usd": 0.01,
        "modelUsage": {"claude-sonnet-5-5": {}},
    }


def read(*events):
    return read_stream(json.dumps(event) for event in events)


@unittest.skipIf(mcp is None, "the MCP SDK is not installed")
class ReadStream(unittest.TestCase):
    def test_a_reply_with_no_tool_call(self):
        record = read(init(), assistant("m1", {"type": "text", "text": "Paris."}), result(turns=1, text="Paris."))
        self.assertEqual(record["calls"], [])
        self.assertEqual((record["turns"], record["finished"], record["reply"]), (1, True, "Paris."))
        self.assertEqual(record["model_reported"], "claude-sonnet-5-5")
        self.assertEqual(record["models_used"], ["claude-sonnet-5-5"])

    def test_a_call_is_recorded_under_the_tools_own_name_with_its_inputs_and_result(self):
        found = {"contract": C, "excerpts": []}
        record = read(
            init(),
            assistant("m1", tool_use("t1", "search_contracts", {"question": "law?"})),
            tool_result("t1", [{"type": "text", "text": json.dumps(found)}]),
            assistant("m2", {"type": "text", "text": "Nevada."}),
            result(),
        )
        self.assertEqual(
            record["calls"],
            [{"tool": "search_contracts", "input": {"question": "law?"}, "result": found, "error": False}],
        )
        self.assertEqual(record["turns"], 2)

    def test_the_result_is_read_whether_it_comes_as_text_a_list_or_beside_the_message(self):
        found = {"found": False, "occurrences": 0}
        for line in (
            tool_result("t1", json.dumps(found)),
            tool_result("t1", [{"type": "text", "text": json.dumps(found)}]),
            tool_result("t1", "not json", structured=found),
            tool_result("t1", "not json", structured={"structuredContent": found}),
        ):
            record = read(assistant("m1", tool_use("t1", "get_citation", {})), line, result())
            self.assertEqual(record["calls"][0]["result"], found)

    def test_a_result_that_is_not_data_is_recorded_as_none_not_guessed(self):
        record = read(assistant("m1", tool_use("t1", "read_section", {})), tool_result("t1", "plain words"), result())
        self.assertIsNone(record["calls"][0]["result"])
        self.assertFalse(record["calls"][0]["error"])

    def test_a_tool_error_is_recorded_as_an_error(self):
        record = read(
            assistant("m1", tool_use("t1", "read_section", {"contract": "x"})),
            tool_result("t1", "Error executing tool read_section: no such id", is_error=True),
            result(),
        )
        self.assertTrue(record["calls"][0]["error"])
        self.assertIsNone(record["calls"][0]["result"])

    def test_a_call_whose_result_never_arrives_counts_as_an_error(self):
        record = read(assistant("m1", tool_use("t1", "read_section", {})))
        self.assertTrue(record["calls"][0]["error"])
        self.assertFalse(record["finished"])
        self.assertEqual(record["stopped"], "no result line")

    def test_one_model_reply_split_over_several_lines_is_one_turn(self):
        record = read(
            assistant("m1", {"type": "thinking", "thinking": ""}),
            assistant("m1", tool_use("t1", "search_contracts", {})),
            assistant("m1", tool_use("t2", "search_contracts", {})),
            tool_result("t1", "{}"),
            tool_result("t2", "{}"),
            assistant("m2", {"type": "text", "text": "done"}),
            result(),
        )
        self.assertEqual(record["turns"], 2)
        self.assertEqual(len(record["calls"]), 2)

    def test_a_tool_that_is_not_this_servers_keeps_its_full_name(self):
        record = read(assistant("m1", {"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}), result())
        self.assertEqual(record["calls"][0]["tool"], "Bash")

    def test_a_run_that_ended_in_an_error_is_not_finished(self):
        self.assertFalse(read(result(subtype="error_max_turns", is_error=True))["finished"])
        self.assertFalse(read(result(subtype="error_during_execution", is_error=True))["finished"])
        self.assertFalse(read(result(subtype="success", is_error=True))["finished"])

    def test_lines_that_are_not_json_are_passed_over(self):
        record = read_stream(["", "a warning printed by something", json.dumps(result(turns=1))])
        self.assertTrue(record["finished"])


@unittest.skipIf(mcp is None, "the MCP SDK is not installed")
class Command(unittest.TestCase):
    def setUp(self):
        self.line = command("claude", "the request", Path("/tmp/server.json"))

    def value(self, flag):
        return self.line[self.line.index(flag) + 1]

    def test_the_request_the_model_and_the_effort_are_passed(self):
        self.assertEqual(self.line[:3], ["claude", "-p", "the request"])
        self.assertEqual(self.value("--model"), MODEL)
        self.assertEqual(self.value("--effort"), EFFORT)

    def test_only_this_servers_tools_can_be_used(self):
        self.assertEqual(self.value("--tools"), "")
        self.assertEqual(self.value("--allowedTools"), "mcp__contract-search__*")
        self.assertEqual(self.value("--permission-mode"), "dontAsk")
        self.assertIn("--strict-mcp-config", self.line)
        self.assertEqual(self.value("--mcp-config"), "/tmp/server.json")

    def test_personal_settings_instruction_files_memory_and_skills_are_left_out(self):
        self.assertNotIn("user", self.value("--setting-sources").split(","))
        self.assertIn("--disable-slash-commands", self.line)
        self.assertEqual(ENVIRONMENT["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")
        self.assertEqual(ENVIRONMENT["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")

    def test_settings_of_a_claude_session_it_was_started_from_are_not_passed_on(self):
        inherited = {
            "PATH": "/usr/bin",
            "HOME": "/Users/someone",
            "CLAUDE_CODE_SIMPLE": "1",
            "CLAUDECODE": "1",
            "ANTHROPIC_BASE_URL": "http://localhost:1",
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0",
        }
        got = environment(inherited)
        self.assertEqual(got["PATH"], "/usr/bin")
        self.assertEqual(got["HOME"], "/Users/someone")
        self.assertNotIn("CLAUDE_CODE_SIMPLE", got)
        self.assertNotIn("CLAUDECODE", got)
        self.assertNotIn("ANTHROPIC_BASE_URL", got)
        # Its own three settings are there, whatever was inherited.
        self.assertEqual(got["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")
        for name, value in ENVIRONMENT.items():
            self.assertEqual(got[name], value)

    def test_the_server_is_started_with_this_projects_own_python(self):
        [(name, server)] = server_config()["mcpServers"].items()
        self.assertEqual(name, "contract-search")
        self.assertEqual(server["args"], ["-m", "contract_search.mcp_server"])


@unittest.skipIf(mcp is None, "the MCP SDK is not installed")
class NotARun(unittest.TestCase):
    def test_a_run_that_failed_to_sign_in_is_not_kept_as_the_tasks_one_run(self):
        record = {**read(init(), result(is_error=True, turns=1, text="Failed to authenticate.")), "exit": 1}
        record["models_used"] = []
        self.assertTrue(never_reached_the_model(record))

    def test_a_run_where_the_model_answered_is_kept_even_if_it_ended_badly(self):
        answered = {**read(assistant("m1", tool_use("t1", "read_section", {})), result(is_error=True)), "exit": 1}
        self.assertFalse(never_reached_the_model(answered))
        self.assertFalse(never_reached_the_model(read(init(), result(turns=1))))


@unittest.skipIf(mcp is None, "the MCP SDK is not installed")
class RunOnce(unittest.TestCase):
    def test_first_run_allowed_finished_run_refused_half_run_may_continue(self):
        self.assertIsNone(refusal(None, 30))
        self.assertIn("already exists", refusal({"runs": [{}] * 30, "model": MODEL, "effort": EFFORT}, 30))
        self.assertIsNone(refusal({"runs": [{}] * 5, "model": MODEL, "effort": EFFORT}, 30))
        self.assertIn("changed", refusal({"runs": [{}] * 5, "model": "other", "effort": EFFORT}, 30))


if __name__ == "__main__":
    unittest.main()

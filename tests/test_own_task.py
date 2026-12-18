"""Stage 7e's pass rules, on made-up Claude Code records."""

import unittest

try:
    from contract_search.own_task import checks, server_config
except ImportError:  # the server needs mcp, which a bare Python lacks
    checks = server_config = None

PATH = "/somewhere/Acordo de Licença.pdf"
ADD = {
    "tool": "add_contract",
    "input": {"path": PATH},
    "error": False,
    "result": {"contract": "mine/Acordo_de_Licença.txt"},
}
SEARCH = {
    "tool": "search_contracts",
    "input": {"question": "governing law"},
    "error": False,
    "result": {"collection": "own", "contract": "mine/Acordo_de_Licença.txt"},
}
REPLY = "Virginia law governs it, and either side may end it with sixty (60) days' written notice."


def record(calls, reply=REPLY, cost=0.12):
    return {"calls": calls, "reply": reply, "cost": cost}


@unittest.skipIf(checks is None, "mcp is not installed")
class PassRules(unittest.TestCase):
    def test_a_good_run_passes_every_rule(self):
        self.assertTrue(all(checks(record([ADD, SEARCH]), PATH).values()))

    def test_a_search_before_adding_does_not_count(self):
        got = checks(record([SEARCH, ADD]), PATH)
        self.assertFalse(got["searched it afterwards"])

    def test_the_benchmark_or_another_file_does_not_count(self):
        bench = {**SEARCH, "result": {"collection": "benchmark", "contract": "cuad/x.txt"}}
        self.assertFalse(checks(record([ADD, bench]), PATH)["searched it afterwards"])
        self.assertFalse(checks(record([ADD, SEARCH]), "/other.pdf")["added the file"])

    def test_a_failed_add_does_not_count(self):
        failed = {**ADD, "error": True, "result": None}
        got = checks(record([failed, SEARCH]), PATH)
        self.assertFalse(got["added the file"])
        self.assertFalse(got["searched it afterwards"])

    def test_the_reply_must_name_both_answers_and_cost_under_a_dollar(self):
        got = checks(record([ADD, SEARCH], reply="Delaware, 30 days", cost=1.5), PATH)
        self.assertFalse(got["says Virginia"])
        self.assertFalse(got["says sixty days"])
        self.assertFalse(got["cost under $1"])
        self.assertFalse(checks(record([ADD, SEARCH], cost=0.0), PATH)["cost under $1"])

    def test_the_server_keeps_everything_in_the_given_folder(self):
        from pathlib import Path

        from contract_search import mcp_claude_code as runner

        folder = Path("/somewhere/empty")
        original = runner.server_config
        runner.server_config = lambda: server_config(folder)  # as main() does
        try:
            config = runner.server_config()
        finally:
            runner.server_config = original
        [server] = config["mcpServers"].values()
        args = server["args"]
        self.assertEqual(args[args.index("--contracts-folder") + 1], str(folder / "my_contracts"))
        self.assertEqual(args[args.index("--log") + 1], str(folder / "log.jsonl"))
        self.assertEqual(args[args.index("--out") + 1], str(folder / "out"))

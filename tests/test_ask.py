"""The model client, tested against a stand-in so that no call is made or paid for."""

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from contract_search.ask import HAIKU, SONNET, Asker, Usage, call_key, cost, read_reply
from contract_search.prompt import ANSWER_TOKENS, INSTRUCTIONS


def response(text='{"found": false, "quotes": [], "answer": "No."}', stop="end_turn", **usage):
    counts = {"input_tokens": 100, "output_tokens": 20, **usage}
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop,
        usage=SimpleNamespace(**counts),
    )


class StandIn:
    """Looks enough like the Anthropic client: records each request, returns a fixed reply."""

    def __init__(self, reply):
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)
        self._reply = reply

    def _create(self, **request):
        self.requests.append(request)
        return self._reply


class Cost(unittest.TestCase):
    def test_each_kind_of_token_has_its_own_price(self):
        million = 1_000_000
        self.assertAlmostEqual(cost(Usage(million, 0, 0, 0), SONNET), 2.00)
        self.assertAlmostEqual(cost(Usage(0, million, 0, 0), SONNET), 2.50)
        self.assertAlmostEqual(cost(Usage(0, 0, million, 0), SONNET), 0.10)
        self.assertAlmostEqual(cost(Usage(0, 0, 0, million), SONNET), 10.00)
        self.assertAlmostEqual(cost(Usage(million, 0, 0, million), HAIKU), 0.60)

    def test_a_worked_example(self):
        # 2,000 read and 300 written on Sonnet: 0.004 + 0.003 dollars.
        self.assertAlmostEqual(cost(Usage(2_000, 0, 0, 300), SONNET), 0.007)

    def test_prompt_tokens_count_everything_read(self):
        self.assertEqual(Usage(10, 200, 3_000, 5).prompt, 3_210)


class ReadReply(unittest.TestCase):
    def test_takes_the_text_block_and_the_token_counts(self):
        reply = read_reply(response(cache_creation_input_tokens=7, cache_read_input_tokens=9))
        self.assertEqual(reply.text, '{"found": false, "quotes": [], "answer": "No."}')
        self.assertEqual(reply.usage, Usage(100, 7, 9, 20))
        self.assertEqual(reply.stop_reason, "end_turn")

    def test_missing_cache_counts_are_zero(self):
        self.assertEqual(read_reply(response()).usage, Usage(100, 0, 0, 20))
        none = response(cache_creation_input_tokens=None, cache_read_input_tokens=None)
        self.assertEqual(read_reply(none).usage, Usage(100, 0, 0, 20))

    def test_a_cut_off_or_refused_reply_has_no_text(self):
        self.assertIsNone(read_reply(response(stop="max_tokens")).text)
        self.assertIsNone(read_reply(response(stop="refusal")).text)


class CallKey(unittest.TestCase):
    def test_changes_with_anything_that_can_change_the_answer(self):
        base = call_key(SONNET, "low", "text", "question")
        self.assertEqual(base, call_key(SONNET, "low", "text", "question"))
        others = [
            call_key(HAIKU, "low", "text", "question"),
            call_key(SONNET, "high", "text", "question"),
            call_key(SONNET, "low", "text.", "question"),
            call_key(SONNET, "low", "text", "question?"),
        ]
        self.assertEqual(len({base, *others}), 5)

    def test_changes_when_the_reply_fields_are_reordered(self):
        from unittest import mock

        from contract_search import ask

        base = call_key(SONNET, "low", "text", "question")
        properties = ask.REPLY_SCHEMA["properties"]
        reordered = {**ask.REPLY_SCHEMA, "properties": dict(reversed(properties.items()))}
        with mock.patch.object(ask, "REPLY_SCHEMA", reordered):
            self.assertNotEqual(call_key(SONNET, "low", "text", "question"), base)


class Ask(unittest.TestCase):
    def test_sends_the_agreed_request(self):
        with tempfile.TemporaryDirectory() as folder:
            client = StandIn(response())
            Asker(client, SONNET, "low", Path(folder) / "calls.jsonl").ask("Texto: São Paulo.", "Q?")
        [request] = client.requests
        self.assertEqual(request["model"], SONNET)
        self.assertEqual(request["max_tokens"], ANSWER_TOKENS)
        self.assertEqual(request["system"], INSTRUCTIONS)
        self.assertEqual(request["thinking"], {"type": "between_tools"})
        self.assertEqual(request["output_config"]["effort"], "low")
        self.assertEqual(request["output_config"]["format"]["type"], "json_schema")
        self.assertIn("São Paulo", request["messages"][0]["content"][0]["text"])
        self.assertNotIn("temperature", request)

    def test_haiku_turns_thinking_off_its_own_way(self):
        with tempfile.TemporaryDirectory() as folder:
            client = StandIn(response())
            Asker(client, HAIKU, "low", Path(folder) / "calls.jsonl").ask("text", "Q?")
        self.assertEqual(client.requests[0]["thinking"], {"type": "disabled"})

    def test_the_same_question_is_never_paid_for_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "answers" / "calls.jsonl"
            client = StandIn(response('{"found": true, "quotes": ["São Paulo"], "answer": "x"}'))
            asker = Asker(client, SONNET, "low", file)
            first = asker.ask("text", "Q?")
            self.assertEqual(asker.ask("text", "Q?"), first)
            self.assertEqual((len(client.requests), asker.new_calls), (1, 1))

            # A new run reads the saved call back, accents intact, and sends nothing.
            later = StandIn(response("should not be used"))
            again = Asker(later, SONNET, "low", file)
            self.assertEqual(again.ask("text", "Q?"), first)
            self.assertEqual((len(later.requests), again.new_calls), (0, 0))
            # A different question, model or effort is a new call.
            again.ask("text", "Other?")
            Asker(later, SONNET, "high", file).ask("text", "Q?")
            self.assertEqual(len(later.requests), 2)

    def test_threads_asking_the_same_thing_share_one_call(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "calls.jsonl"
            client = StandIn(response())
            started, release = threading.Event(), threading.Event()
            plain = client.messages.create

            def slow(**request):
                started.set()
                release.wait(5)
                return plain(**request)

            client.messages.create = slow
            asker = Asker(client, SONNET, "low", file)
            replies = []
            threads = [
                threading.Thread(target=lambda: replies.append(asker.ask("text", "Q?")))
                for _ in range(4)
            ]
            for thread in threads:
                thread.start()
            started.wait(5)
            release.set()
            for thread in threads:
                thread.join(5)
            self.assertEqual((len(client.requests), asker.new_calls, len(replies)), (1, 1, 4))
            self.assertEqual(len(set(replies)), 1)
            self.assertEqual(len(file.read_text(encoding="utf-8").splitlines()), 1)

    def test_a_model_without_prices_is_refused(self):
        with self.assertRaises(ValueError):
            Asker(StandIn(response()), "some-other-model", "low")


if __name__ == "__main__":
    unittest.main()

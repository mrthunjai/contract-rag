"""Ask a model one question and keep what it said and what it cost.

Nothing here decides whether an answer is right: answers.py does that. Every
call is saved to a file as it returns, and an identical call is read back from
that file instead of being paid for twice.

Credentials come from the environment the Anthropic client reads by itself
(a browser sign-in made with `ant auth login`, or ANTHROPIC_API_KEY). No key
is read, stored or printed by this project.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from contract_search.prompt import ANSWER_TOKENS, INSTRUCTIONS, REPLY_SCHEMA, user_blocks

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"

# How each model is told not to think before answering, so that the answer
# allowance is exactly what it may write. The two models spell it differently.
THINKING_OFF = {SONNET: {"type": "between_tools"}, HAIKU: {"type": "disabled"}}

# US dollars per million tokens, list prices as read on 15 December 2026 from
# a table dated 3 November 2026. Writing to the cache is 1.25 times the input
# price. Haiku's cache-read price was not in that table and is assumed to be
# a tenth of its input price.
PRICES = {
    SONNET: {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.10},
    HAIKU: {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
}

CALLS_FILE = Path("cache/answers/calls.jsonl")


@dataclass(frozen=True)
class Usage:
    """Tokens billed for one call."""

    input: int  # not cached
    cache_write: int
    cache_read: int
    output: int

    @property
    def prompt(self) -> int:
        """Every token the model read, however it was billed."""
        return self.input + self.cache_write + self.cache_read


@dataclass(frozen=True)
class Reply:
    """What came back from one call."""

    text: str | None  # the JSON reply; None if the model gave none
    stop_reason: str
    usage: Usage


def cost(usage: Usage, model: str) -> float:
    """What one call cost, in US dollars, at the list prices above."""
    price = PRICES[model]
    return (
        usage.input * price["input"]
        + usage.cache_write * price["cache_write"]
        + usage.cache_read * price["cache_read"]
        + usage.output * price["output"]
    ) / 1_000_000


def call_key(model: str, effort: str, contract_text: str, query: str) -> str:
    """Names one call by everything that can change its answer."""
    parts = [model, effort, THINKING_OFF[model], ANSWER_TOKENS, INSTRUCTIONS, REPLY_SCHEMA]
    # Sorting keys below would hide a change in the order of the reply's fields.
    parts.append(list(REPLY_SCHEMA["properties"]))
    parts += [contract_text, query]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


def read_reply(response: Any) -> Reply:
    """Take the reply text, the stop reason and the token counts from a response."""
    usage = response.usage
    counted = Usage(
        input=usage.input_tokens or 0,
        cache_write=getattr(usage, "cache_creation_input_tokens", 0) or 0,
        cache_read=getattr(usage, "cache_read_input_tokens", 0) or 0,
        output=usage.output_tokens or 0,
    )
    text = None
    # A refusal or a reply cut off at the allowance is not a usable answer.
    if response.stop_reason == "end_turn":
        text = next((block.text for block in response.content if block.type == "text"), None)
    return Reply(text, response.stop_reason or "", counted)


class Asker:
    """Sends questions to one model and remembers every call in a file.

    One Asker may be shared by several threads. Two threads that ask the same
    thing wait for one call instead of paying for two.
    """

    def __init__(self, client: Any, model: str, effort: str, calls_file: Path = CALLS_FILE):
        if model not in PRICES:
            raise ValueError(f"no prices for {model}")
        self.client, self.model, self.effort = client, model, effort
        self.calls_file = calls_file
        self.saved: dict[str, Reply] = {}
        self.new_calls = 0
        self._lock = threading.Lock()
        self._in_flight: dict[str, threading.Lock] = {}
        if calls_file.exists():
            with open(calls_file, encoding="utf-8") as handle:
                for line in handle:
                    record = json.loads(line)
                    self.saved[record["key"]] = Reply(
                        record["text"], record["stop_reason"], Usage(**record["usage"])
                    )

    def ask(self, contract_text: str, query: str, cache: bool = False) -> Reply:
        """One question about one stretch of contract text."""
        key = call_key(self.model, self.effort, contract_text, query)
        with self._lock:
            if key in self.saved:
                return self.saved[key]
            waiting = self._in_flight.setdefault(key, threading.Lock())
        with waiting:
            with self._lock:
                if key in self.saved:  # another thread asked while this one waited
                    return self.saved[key]
            reply = self._call(contract_text, query, cache)
            with self._lock:
                self.calls_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.calls_file, "a", encoding="utf-8") as handle:
                    record = {"key": key, "model": self.model, "effort": self.effort}
                    handle.write(json.dumps({**record, **asdict(reply)}, ensure_ascii=False) + "\n")
                self.saved[key] = reply
                self.new_calls += 1
        return reply

    def _call(self, contract_text: str, query: str, cache: bool) -> Reply:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=ANSWER_TOKENS,
            system=INSTRUCTIONS,
            messages=[{"role": "user", "content": user_blocks(contract_text, query, cache)}],
            thinking=THINKING_OFF[self.model],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": REPLY_SCHEMA},
            },
        )
        return read_reply(response)

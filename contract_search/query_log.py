"""The server's query log: which tool was called, when, and how much came back.

    python3 -m contract_search.query_log            # a summary of the log

Each call to a tool adds one line to out/query_log.jsonl:

    {"time": "2026-12-17T10:02:11Z", "tool": "search_contracts", "ok": true,
     "results": 28, "ms": 640}

`results` is what the call returned, counted: excerpts for a search,
places found for a quote, 1 for a stretch read or a file written, 0 for a
call that failed.

What was asked is not written. A question about a contract can itself be
private ("can we end the agreement with X early?"), and a log that is only
for seeing how the tools are used does not need it. Starting the server with
--log-questions adds each call's inputs, for someone studying their own use.
"""

from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

LOG = Path("out/query_log.jsonl")


def count(result: object) -> int:
    """How much a tool returned, as one number."""
    if not isinstance(result, dict):
        return 0
    if "excerpts" in result:
        return len(result["excerpts"])
    if "occurrences" in result:
        return int(result["occurrences"])
    return 1


class QueryLog:
    """Adds one line per tool call to a file. Safe to use from several threads."""

    def __init__(
        self,
        path: Path | None,
        with_questions: bool = False,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        """`path` None means nothing is written."""
        self._path = path
        self._with_questions = with_questions
        self._now = now
        self._lock = threading.Lock()

    def record(self, tool: str, inputs: dict, ok: bool, results: int, ms: float) -> None:
        if self._path is None:
            return
        line: dict = {
            "time": self._now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tool": tool,
            "ok": ok,
            "results": results,
            "ms": round(ms),
        }
        if self._with_questions:
            line["inputs"] = inputs
        try:
            with self._lock:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            # A log that cannot be written must not stop the tool from answering.
            pass

    def around(self, tool: str, inputs: dict, call: Callable[[], dict]) -> dict:
        """Run `call`, record it whether it works or fails, and return what it returned."""
        started = time.perf_counter()
        try:
            result = call()
        except Exception:
            self.record(tool, inputs, False, 0, 1_000 * (time.perf_counter() - started))
            raise
        self.record(tool, inputs, True, count(result), 1_000 * (time.perf_counter() - started))
        return result


def read(path: Path) -> list[dict]:
    """The lines of a log. A line that is not JSON (a write cut short) is passed over."""
    lines = []
    with open(path, encoding="utf-8") as handle:
        for text in handle:
            try:
                lines.append(json.loads(text))
            except ValueError:
                continue
    return lines


def summary(lines: list[dict]) -> list[str]:
    """One line of text per tool: calls, failures, typical time and typical result count."""
    if not lines:
        return ["No calls logged."]
    tools = sorted({line["tool"] for line in lines})
    width = max(len(tool) for tool in tools)
    out = [f"{len(lines)} calls, {lines[0]['time']} to {lines[-1]['time']}."]
    out.append(f"{'Tool':<{width}}  Calls  Failed  Typical ms  Typical results")
    for tool in tools:
        own = [line for line in lines if line["tool"] == tool]
        worked = [line for line in own if line["ok"]]
        ms = f"{statistics.median(line['ms'] for line in own):.0f}"
        results = f"{statistics.median(line['results'] for line in worked):.0f}" if worked else "-"
        out.append(f"{tool:<{width}}  {len(own):>5}  {len(own) - len(worked):>6}  {ms:>10}  {results:>15}")
    out.append("Typical is the median: half the calls were at or below it.")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--log", type=Path, default=LOG)
    args = parser.parse_args()
    if not args.log.exists():
        raise SystemExit(f"No log at {args.log}. The server writes it when a tool is first called.")
    print("\n".join(summary(read(args.log))))


if __name__ == "__main__":
    main()

"""Stage 5: run the tasks from this project's own MCP client.

    .venv/bin/python -m contract_search.mcp_ask                 # all 30 tasks, once
    .venv/bin/python -m contract_search.mcp_ask --prompt "..."  # one request, printed, not saved

This is the smallest thing that can be called an MCP client with a model in
it. It starts the server, reads its tool list, and then for each task:

1. sends the request and the tool list to the model,
2. if the model asks for tools, calls them on the server and sends back what
   they returned,
3. repeats until the model answers in words, or MAX_TURNS model turns pass.

Every tool call is recorded with its inputs and what came back, which is all
the success rule needs (contract_search/mcp_score.py). The model is given
nothing but the server's own instructions and tool descriptions.

Each call to the model costs money. Sign in first with `ant auth login`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

from contract_search.ask import SONNET, Usage, cost, read_reply
from contract_search.local_paths import NOTE, without_local_folders
from contract_search.mcp_score import MAX_TURNS
from contract_search.mcp_tasks import TASKS

ROOT = Path(__file__).resolve().parent.parent
MODEL = SONNET
# How hard the model works on each turn. "medium" is the documented starting
# point for tool use with this model; it was not tuned here.
EFFORT = "medium"
# Tokens the model may write in one turn, its thinking included.
TURN_TOKENS = 8_000
CLIENT = "own client (Messages API)"
OUT = Path("results/mcp_own.json")


def tool_definitions(tools) -> list[dict]:
    """The server's tool list in the shape the Messages API takes."""
    return [
        {"name": tool.name, "description": tool.description or "", "input_schema": tool.input_schema}
        for tool in tools
    ]


def result_blocks(result) -> list[dict]:
    """What a tool returned, as content the model can read."""
    blocks = []
    for block in result.content:
        if block.type == "text":
            blocks.append({"type": "text", "text": block.text})
        elif block.type == "resource_link":
            blocks.append({"type": "text", "text": f"File: {block.name} ({block.uri})"})
    return blocks or [{"type": "text", "text": "(the tool returned nothing)"}]


async def run_task(model_client: Any, server: Any, tools: list[dict], system: str | None, prompt: str) -> dict:
    """One request in a new conversation. Returns the record the success rule reads."""
    messages: list[dict] = [{"role": "user", "content": prompt}]
    calls: list[dict] = []
    spent = Usage(0, 0, 0, 0)
    turns, finished, stopped, reply = 0, False, "", ""
    while turns < MAX_TURNS:
        request: dict = {
            "model": MODEL,
            "max_tokens": TURN_TOKENS,
            "tools": tools,
            "messages": messages,
            "output_config": {"effort": EFFORT},
        }
        if system:
            request["system"] = system
        response = await model_client.messages.create(**request)
        turns += 1
        used = read_reply(response).usage
        spent = Usage(
            spent.input + used.input,
            spent.cache_write + used.cache_write,
            spent.cache_read + used.cache_read,
            spent.output + used.output,
        )
        stopped = response.stop_reason or ""
        reply = "".join(block.text for block in response.content if block.type == "text")
        if stopped != "tool_use":
            # A refusal or a reply cut off at the allowance is not a finished task.
            finished = stopped == "end_turn"
            break
        # The whole reply goes back unchanged, thinking included: the API requires it.
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            result = await server.call_tool(block.name, block.input)
            failed = bool(result.is_error)
            calls.append(
                {
                    "tool": block.name,
                    "input": block.input,
                    "result": None if failed else result.structured_content,
                    "error": failed,
                }
            )
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_blocks(result),
                    "is_error": failed,
                }
            )
        messages.append({"role": "user", "content": results})
    return {
        "calls": calls,
        "turns": turns,
        "finished": finished,
        "stopped": stopped,
        "reply": reply,
        "usage": {
            "input": spent.input,
            "cache_write": spent.cache_write,
            "cache_read": spent.cache_read,
            "output": spent.output,
        },
        "cost": cost(spent, MODEL),
    }


def refusal(saved: dict | None, tools: list[dict], tasks: int) -> str | None:
    """Why the tasks may not be run; None when they may.

    Each task is run once per client. A run that stopped half way may be
    finished, but only with the tool wording it began with.
    """
    if saved is None:
        return None
    if len(saved["runs"]) >= tasks:
        return (
            "this client's result already exists. The tasks are run once; a second run "
            "would be choosing between results."
        )
    if saved["tools"] != tools or saved["model"] != MODEL or saved["effort"] != EFFORT:
        return "an unfinished run exists, and the tools or the model have changed since it began."
    return None


def _git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


async def main_async(args: argparse.Namespace) -> None:
    import anthropic
    from mcp import Client, StdioServerParameters

    with open(TASKS, encoding="utf-8") as handle:
        tasks = json.load(handle)["tasks"]
    # Read before the result file is created, so the file is not counted as a change.
    commit, uncommitted = _git("rev-parse", "HEAD"), bool(_git("status", "--porcelain"))

    server_program = StdioServerParameters(
        command=sys.executable, args=["-m", "contract_search.mcp_server"], cwd=str(ROOT)
    )
    async with Client(server_program) as server, anthropic.AsyncAnthropic() as model_client:
        tools = tool_definitions((await server.list_tools()).tools)
        system = server.instructions

        if args.prompt is not None:
            record = await run_task(model_client, server, tools, system, args.prompt)
            print(without_local_folders(json.dumps(record, indent=2, ensure_ascii=False)))
            return

        saved = None
        if args.out.exists():
            with open(args.out, encoding="utf-8") as handle:
                saved = json.load(handle)
        if reason := refusal(saved, tools, len(tasks)):
            raise SystemExit(f"Refused: {reason} ({args.out})")
        if saved is None:
            saved = {
                "client": CLIENT,
                "model": MODEL,
                "effort": EFFORT,
                "max_turns": MAX_TURNS,
                "written": date.today().isoformat(),
                "commit": commit,
                "uncommitted_changes": uncommitted,
                "server_instructions": system,
                "paths": NOTE,
                "tools": tools,
                "runs": [],
            }
        done = {run["task"] for run in saved["runs"]}
        for task in tasks:
            if task["id"] in done:
                continue
            record = await run_task(model_client, server, tools, system, task["prompt"])
            saved["runs"].append({"task": task["id"], **record})
            made = ", ".join(call["tool"] for call in record["calls"]) or "no calls"
            print(
                f"task {task['id']:>2} ({task['group']}): {record['turns']} turns, "
                f"${record['cost']:.4f} | {made}",
                flush=True,
            )
            # Saved after every task, so a run that stops half way keeps what it has.
            saved["cost"] = sum(run["cost"] for run in saved["runs"])
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(without_local_folders(json.dumps(saved, indent=1, ensure_ascii=False)))
        print(f"{len(saved['runs'])} tasks, ${saved['cost']:.2f}. Saved to {args.out}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--prompt", help="run this one request instead of the tasks, and save nothing")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()

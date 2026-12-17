"""Stage 5: run the tasks from Claude Code, as a second MCP client.

    .venv/bin/python -m contract_search.mcp_claude_code                 # all 30 tasks, once
    .venv/bin/python -m contract_search.mcp_claude_code --prompt "..."  # one request, printed, not saved

Claude Code has a mode with no screen (`claude -p "request"`): it runs one
request, prints everything that happened as lines of JSON, and exits. This
script starts it once per task, each time as a new conversation, and reads the
tool calls out of those lines into the same record the own client writes
(contract_search/mcp_ask.py), so one success rule judges both.

What is switched off, so that the run does not depend on whose machine it is:
Claude Code's own tools (files, shell, web), every other MCP server, the
personal and project instruction files (CLAUDE.md), saved memory, and skills.
Claude Code's own system prompt stays: that is what makes it a different
client from the own one.

Each run uses the Claude plan the machine is signed in to.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from contract_search.ask import SONNET
from contract_search.local_paths import NOTE, without_local_folders
from contract_search.mcp_score import MAX_TURNS
from contract_search.mcp_server import NAME
from contract_search.mcp_tasks import TASKS

ROOT = Path(__file__).resolve().parent.parent
MODEL = SONNET
EFFORT = "medium"
CLIENT = "Claude Code"
OUT = Path("results/mcp_claude_code.json")
# Claude Code names an MCP tool mcp__<server>__<tool>.
PREFIX = f"mcp__{NAME}__"
# Seconds one task may take before it is stopped.
TIME_LIMIT = 600

# Settings Claude Code reads from the environment (code.claude.com/docs/en/env-vars).
ENVIRONMENT = {
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",  # no CLAUDE.md instruction files
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",  # no saved memory
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",  # no connectors from the signed-in account
}


def environment(inherited: dict[str, str]) -> dict[str, str]:
    """The environment Claude Code is started in.

    A program started from inside another Claude session inherits that
    session's own settings (names beginning CLAUDE or ANTHROPIC_), which
    change how the new one signs in and behaves. They are left out, so a run
    is the same whether it is started from a terminal or from Claude itself.
    """
    kept = {
        name: value
        for name, value in inherited.items()
        if not name.startswith(("CLAUDE", "ANTHROPIC_"))
    }
    return {**kept, **ENVIRONMENT}


def server_config() -> dict:
    """How Claude Code is told to start this project's server."""
    return {
        "mcpServers": {
            NAME: {
                "command": sys.executable,
                "args": ["-m", "contract_search.mcp_server"],
                "env": {"PYTHONPATH": str(ROOT)},
            }
        }
    }


def command(program: str, prompt: str, config_file: Path) -> list[str]:
    """The command line for one request."""
    return [
        program,
        "-p",
        prompt,
        "--model", MODEL,
        "--effort", EFFORT,
        "--mcp-config", str(config_file),
        "--strict-mcp-config",  # only the server in that file
        "--tools", "",  # none of Claude Code's own tools
        "--allowedTools", f"{PREFIX}*",
        "--permission-mode", "dontAsk",  # anything not allowed is refused, not asked about
        "--setting-sources", "project,local",  # not this user's own settings and hooks
        "--disable-slash-commands",  # no skills
        "--no-session-persistence",
        "--output-format", "stream-json",
        "--verbose",
    ]  # fmt: skip


def _result_data(block: dict, event: dict) -> dict | None:
    """What a tool returned, as data, from the line that carries its result."""
    structured = event.get("tool_use_result")
    if isinstance(structured, dict) and "structuredContent" in structured:
        structured = structured["structuredContent"]
    candidates = [structured]
    content = block.get("content")
    if isinstance(content, str):
        candidates.append(content)
    elif isinstance(content, list):
        candidates += [part.get("text") for part in content if isinstance(part, dict)]
    for candidate in candidates:
        if isinstance(candidate, str):
            try:
                candidate = json.loads(candidate)
            except ValueError:
                continue
        if isinstance(candidate, dict):
            return candidate
    return None


def read_stream(lines: Iterable[str]) -> dict:
    """Turn the JSON lines of one request into the record the success rule reads."""
    calls: list[dict] = []
    by_id: dict[str, dict] = {}
    replies: set[str] = set()
    record: dict = {"finished": False, "stopped": "no result line", "reply": ""}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            record["model_reported"] = event.get("model")
            record["sign_in"] = event.get("apiKeySource")
            record["tools_offered"] = event.get("tools")
            record["servers"] = event.get("mcp_servers")
        elif kind == "assistant":
            message = event.get("message", {})
            # One reply from the model can arrive as several lines with the same id.
            replies.add(message.get("id") or f"line {len(replies)}")
            for block in message.get("content", []):
                if block.get("type") == "tool_use":
                    call = {
                        "tool": block.get("name", "").removeprefix(PREFIX),
                        "input": block.get("input") or {},
                        "result": None,
                        "error": True,  # until its result line says otherwise
                    }
                    calls.append(call)
                    by_id[block.get("id")] = call
        elif kind == "user":
            content = event.get("message", {}).get("content", [])
            for block in content if isinstance(content, list) else []:
                if block.get("type") != "tool_result" or block.get("tool_use_id") not in by_id:
                    continue
                call = by_id[block["tool_use_id"]]
                call["error"] = bool(block.get("is_error"))
                call["result"] = None if call["error"] else _result_data(block, event)
        elif kind == "result":
            record["finished"] = event.get("subtype") == "success" and not event.get("is_error")
            record["stopped"] = event.get("subtype", "")
            record["reply"] = event.get("result") or ""
            record["turns_reported"] = event.get("num_turns")
            record["cost"] = event.get("total_cost_usd") or 0.0
            record["models_used"] = sorted(event.get("modelUsage") or {})
    return {"calls": calls, "turns": len(replies), **record}


def run_task(program: str, prompt: str, keep: Path | None = None) -> dict:
    """One request, in an empty folder of its own, as a new conversation.

    `keep` is a file for Claude Code's output exactly as printed. Each task is
    run once, so if this script misreads a line the output is still there to
    read again.
    """
    # The system's temporary folder is outside the home folder, so no instruction
    # file in a folder above this one can be picked up.
    with tempfile.TemporaryDirectory() as folder:
        config_file = Path(folder) / "server.json"
        config_file.write_text(json.dumps(server_config()), encoding="utf-8")
        work = Path(folder) / "work"
        work.mkdir()
        try:
            done = subprocess.run(
                command(program, prompt, config_file),
                cwd=work,
                env=environment(dict(os.environ)),
                capture_output=True,
                text=True,
                timeout=TIME_LIMIT,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired as late:
            output = late.stdout.decode() if isinstance(late.stdout, bytes) else (late.stdout or "")
            _keep(keep, output)
            return {**read_stream(output.splitlines()), "finished": False, "stopped": "time limit"}
    _keep(keep, done.stdout)
    record = read_stream(done.stdout.splitlines())
    if done.returncode != 0:
        record["finished"] = False
        record["exit"] = done.returncode
        record["error_output"] = done.stderr[-2000:]
    return record


def _keep(file: Path | None, output: str) -> None:
    if file is not None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(output, encoding="utf-8")


def never_reached_the_model(record: dict) -> bool:
    """True when Claude Code stopped before any model answered (not signed in, say).

    Such a run says nothing about the tools, so it is not kept as the task's one run.
    """
    return "exit" in record and not record.get("models_used") and not record["calls"]


def refusal(saved: dict | None, tasks: int) -> str | None:
    """Why the tasks may not be run; None when they may. Each task is run once per client."""
    if saved is None:
        return None
    if len(saved["runs"]) >= tasks:
        return (
            "this client's result already exists. The tasks are run once; a second run "
            "would be choosing between results."
        )
    if saved["model"] != MODEL or saved["effort"] != EFFORT:
        return "an unfinished run exists, and the model has changed since it began."
    return None


def _git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--claude", default="claude", help="the Claude Code program to run")
    parser.add_argument("--prompt", help="run this one request instead of the tasks, and save nothing")
    parser.add_argument(
        "--keep",
        type=Path,
        default=ROOT / "out" / "claude_code_output",
        help="folder for Claude Code's output as printed, one file per task (not committed)",
    )
    args = parser.parse_args()

    if args.prompt is not None:
        record = run_task(args.claude, args.prompt, args.keep / "prompt.jsonl")
        print(without_local_folders(json.dumps(record, indent=2, ensure_ascii=False)))
        return

    with open(TASKS, encoding="utf-8") as handle:
        tasks = json.load(handle)["tasks"]
    saved = None
    if args.out.exists():
        with open(args.out, encoding="utf-8") as handle:
            saved = json.load(handle)
    if reason := refusal(saved, len(tasks)):
        raise SystemExit(f"Refused: {reason} ({args.out})")
    if saved is None:
        version = subprocess.run([args.claude, "--version"], capture_output=True, text=True)
        saved = {
            "client": CLIENT,
            "client_version": version.stdout.strip(),
            "model": MODEL,
            "effort": EFFORT,
            "max_turns": MAX_TURNS,
            "written": date.today().isoformat(),
            # Read before the result file is created, so the file is not counted as a change.
            "commit": _git("rev-parse", "HEAD"),
            "uncommitted_changes": bool(_git("status", "--porcelain")),
            "command": command(args.claude, "<the task>", Path("<server.json>")),
            "environment": ENVIRONMENT,
            "paths": NOTE,
            "runs": [],
        }
    done = {run["task"] for run in saved["runs"]}
    for task in tasks:
        if task["id"] in done:
            continue
        record = run_task(args.claude, task["prompt"], args.keep / f"task_{task['id']:02}.jsonl")
        if never_reached_the_model(record):
            raise SystemExit(
                f"Stopped at task {task['id']}: Claude Code never reached the model. "
                f"{record.get('reply') or record.get('error_output', '')}"
            )
        saved["runs"].append({"task": task["id"], **record})
        made = ", ".join(call["tool"] for call in record["calls"]) or "no calls"
        print(f"task {task['id']:>2} ({task['group']}): {record['turns']} turns | {made}", flush=True)
        # Saved after every task, so a run that stops half way keeps what it has.
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(without_local_folders(json.dumps(saved, indent=1, ensure_ascii=False)))
    print(f"{len(saved['runs'])} tasks. Saved to {args.out}.")


if __name__ == "__main__":
    main()

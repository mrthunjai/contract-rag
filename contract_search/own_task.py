"""Stage 7e: an assistant adds a contract on its own and answers from it.

    .venv/bin/python -m contract_search.own_task --claude <Claude Code program> --pdf <file.pdf>

One request to Claude Code, worded as a person would, with only this
project's server available (the same switches as stage 5's runner,
contract_search/mcp_claude_code.py). The server keeps its contracts, log and
Word files in a new empty folder, so a run never touches my_contracts/.

The run passes only if all of these hold (docs/log.md, 18 December 2026):
1. add_contract is called with the given path and succeeds;
2. search_contracts then searches the own collection, in that contract;
3. the reply names Virginia;
4. the reply gives sixty days' notice;
5. it costs less than $1.

The answers are from the public Bravatek reseller agreement in CUAD: governed by
"the laws of the Commonwealth of Virginia", and "Either Party may terminate this
agreement for non-cause with a sixty (60) written notice." Run once; the
result goes to results/own_task.json with local folders hidden.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from contract_search import mcp_claude_code as runner
from contract_search.local_paths import without_local_folders
from contract_search.mcp_server import NAME
from contract_search.own import PREFIX

OUT = Path("results/own_task.json")
# Stage 5's own settings, kept before main() points the runner at server_config.
STAGE_5_CONFIG = runner.server_config
LIMIT_USD = 1.0
REQUEST = (
    "I've put a contract at {path}. Please add it to my contracts, then tell me "
    "which state's law governs it and how much notice either side has to give to "
    "end it without cause. Quote the lines you rely on."
)


def server_config(folder: Path) -> dict:
    """Stage 5's server, with its contracts, log and Word files in `folder`."""
    config = STAGE_5_CONFIG()
    config["mcpServers"][NAME]["args"] += [
        "--contracts-folder", str(folder / "my_contracts"),
        "--log", str(folder / "log.jsonl"),
        "--out", str(folder / "out"),
    ]  # fmt: skip
    return config


def checks(record: dict, path: str) -> dict[str, bool]:
    """The five pass rules, each on its own."""
    calls = record["calls"]
    added = next(
        (
            call
            for call in calls
            if call["tool"] == "add_contract"
            and call["input"].get("path") == path
            and not call["error"]
        ),
        None,
    )
    contract = (added or {}).get("result") or {}
    contract = contract.get("contract", "")
    later = calls[calls.index(added) + 1 :] if added else []
    searched = any(
        call["tool"] == "search_contracts"
        and not call["error"]
        and (call["result"] or {}).get("collection") == "own"
        and (call["result"] or {}).get("contract") == contract
        for call in later
    )
    reply = record.get("reply", "")
    return {
        "added the file": bool(contract.startswith(PREFIX)),
        "searched it afterwards": searched,
        "says Virginia": "virginia" in reply.lower(),
        "says sixty days": bool(re.search(r"\b(sixty|60)\b", reply, re.IGNORECASE)),
        "cost under $1": 0 < record.get("cost", 0) < LIMIT_USD,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--claude", required=True, help="the Claude Code program")
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} already exists; the task is run once.")
    if subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout.strip():
        raise SystemExit("Commit first, so the task and its rules are on record before the run.")

    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        pdf = folder / args.pdf.name
        pdf.write_bytes(args.pdf.read_bytes())
        runner.server_config = lambda: server_config(folder)
        request = REQUEST.format(path=pdf)
        record = runner.run_task(args.claude, request, folder / "output.jsonl")
        log = (folder / "log.jsonl").read_text(encoding="utf-8") if (folder / "log.jsonl").exists() else ""
        passed = checks(record, str(pdf))
        result = {
            "request": request.replace(str(folder), "<new empty folder>"),
            "client_version": subprocess.run(
                [args.claude, "--version"], capture_output=True, text=True
            ).stdout.strip(),
            "model": runner.MODEL,
            "effort": runner.EFFORT,
            "commit": subprocess.run(
                ["git", "rev-parse", "HEAD"], capture_output=True, text=True
            ).stdout.strip(),
            "checks": passed,
            "passed": all(passed.values()),
            "record": record,
            "log_lines": len(log.splitlines()),
            "log_holds_file_name": args.pdf.stem in log or str(folder) in log,
        }
        text = json.dumps(result, indent=2, ensure_ascii=False).replace(
            str(folder), "<new empty folder>"
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(without_local_folders(text), encoding="utf-8")
    print(without_local_folders(json.dumps(passed, indent=2)))
    print("passed:", result["passed"], "| cost: $%.4f" % record.get("cost", 0))
    print("reply:", without_local_folders(record.get("reply", ""))[:1500])


if __name__ == "__main__":
    main()

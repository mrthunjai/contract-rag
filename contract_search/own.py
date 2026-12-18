"""Your own contracts: a second collection, kept apart from the 462 benchmark contracts.

    .venv/bin/python -m contract_search.add_contract path/to/contract.pdf

A contract is added from a PDF, a Word file or a plain-text file
(contract_search/readers.py). Everything is kept in one folder, my_contracts/
inside the project, which git ignores, so nothing in it can be committed:

    my_contracts/contracts.json      what has been added: id, file name, kind, page starts
    my_contracts/originals/<name>    a copy of each file as it was given
    my_contracts/mine/<name>.txt     the text read from it, which is what is searched
    my_contracts/vectors.npz         the passage vectors, remade when a contract is added

Each contract gets an id like the benchmark's, "mine/<name>.txt", so the
tools treat both collections the same way. The benchmark's files are never
touched.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

from contract_search.readers import Unreadable, read_contract

PREFIX = "mine/"
FOLDER = "my_contracts"
INDEX = "contracts.json"


def _safe(name: str) -> str:
    """A file name made only of letters, digits, '.', '_' and '-'."""
    safe = re.sub(r"[^\w.-]+", "_", name).strip("._")
    return safe[:80] or "contract"


def _write_atomically(path: Path, text: str) -> None:
    """Write a whole file or nothing: a crash halfway leaves the old file in place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    with open(partial, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(partial, path)


class OwnContracts:
    """The contracts a person has added, read from and written to one folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._lock = threading.Lock()

    def _entries(self) -> dict[str, dict]:
        path = self.folder / INDEX
        if not path.exists():
            return {}
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def ids(self) -> list[str]:
        """Every contract added, in the order they were added."""
        return list(self._entries())

    def __contains__(self, contract: object) -> bool:
        return isinstance(contract, str) and contract in self._entries()

    def entry(self, contract: str) -> dict:
        return self._entries()[contract]

    def version(self) -> str:
        """Changes whenever a contract is added or removed."""
        return hashlib.sha256(
            json.dumps(self._entries(), sort_keys=True).encode("utf-8")
        ).hexdigest()

    def page_of(self, contract: str, position: int) -> int | None:
        """The page holding a character, for a contract read from a PDF; None otherwise."""
        entry = self._entries().get(contract)
        if not entry or entry["kind"] != "pdf":
            return None
        starts = entry["page_starts"]
        page = 0
        for number, start in enumerate(starts, 1):
            if start <= position:
                page = number
        return page

    def add(self, path: Path, name: str | None = None, when: datetime | None = None) -> dict:
        """Read a file and keep it. The same file added twice keeps its first id.

        Raises Unreadable, with a message for a person, if the file cannot be read.
        """
        path = Path(path).expanduser()
        if not path.is_absolute():
            raise Unreadable(f"{path} is not a full path; give the whole path to the file.")
        read = read_contract(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        with self._lock:
            entries = self._entries()
            for contract, entry in entries.items():
                if entry["sha256"] == digest:
                    return self._summary(contract, entry, read.text, already=True)
            stem = _safe(name or path.stem)
            contract, number = f"{PREFIX}{stem}.txt", 1
            while contract in entries or (self.folder / contract).exists():
                number += 1
                contract = f"{PREFIX}{stem}-{number}.txt"
            original = self.folder / "originals" / f"{Path(contract).stem}{path.suffix.lower()}"
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, original)
            _write_atomically(self.folder / contract, read.text)
            entry = {
                "file": path.name,
                "original": str(original.relative_to(self.folder)),
                "kind": read.kind,
                "page_starts": list(read.page_starts),
                "characters": len(read.text),
                "sha256": digest,
                "added": (when or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            entries[contract] = entry
            _write_atomically(
                self.folder / INDEX, json.dumps(entries, indent=2, ensure_ascii=False) + "\n"
            )
            return self._summary(contract, entry, read.text, already=False)

    def remove(self, contract: str) -> None:
        """Forget a contract and delete the copies kept of it."""
        with self._lock:
            entries = self._entries()
            if contract not in entries:
                raise KeyError(contract)
            entry = entries.pop(contract)
            for kept in (self.folder / contract, self.folder / entry["original"]):
                kept.unlink(missing_ok=True)
            _write_atomically(
                self.folder / INDEX, json.dumps(entries, indent=2, ensure_ascii=False) + "\n"
            )

    @staticmethod
    def _summary(contract: str, entry: dict, text: str, already: bool) -> dict:
        return {
            "contract": contract,
            "already_added": already,
            "kind": entry["kind"],
            "pages": len(entry["page_starts"]) if entry["kind"] == "pdf" else None,
            "contract_characters": entry["characters"],
            "contract_opening": " ".join(text[:200].split()),
        }

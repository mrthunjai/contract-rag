"""Add a contract of your own, list them, or remove one, from the command line.

    .venv/bin/python -m contract_search.add_contract "path/to/Supply Agreement.pdf"
    .venv/bin/python -m contract_search.add_contract path/to/lease.docx --name lease
    .venv/bin/python -m contract_search.add_contract --list
    .venv/bin/python -m contract_search.add_contract --remove mine/lease.txt

PDF (with selectable text), Word (.docx) and plain-text (.txt) files can be
added. A copy and the text read from it are kept in my_contracts/, which git
ignores (contract_search/own.py). Reading a Word or text file needs nothing
installed; a PDF needs pypdf. Searching them needs the full setup in the README.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from contract_search.own import FOLDER, OwnContracts
from contract_search.readers import Unreadable

ROOT = Path(__file__).resolve().parent.parent


def shown(added: dict) -> list[str]:
    """What was added, as lines of text for a person."""
    if added["already_added"]:
        first = f"Already added as {added['contract']}."
    else:
        first = f"Added as {added['contract']}."
    pages = f", {added['pages']} pages" if added["pages"] else ""
    return [
        first,
        f"  {added['kind']}{pages}, {added['contract_characters']:,} characters",
        f"  opens: {added['contract_opening'][:110]}",
    ]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("file", nargs="?", type=Path, help="the PDF, Word or text file to add")
    parser.add_argument("--name", help="a short name for its id (default: the file's name)")
    parser.add_argument("--list", action="store_true", help="list the contracts added")
    parser.add_argument("--remove", metavar="ID", help="remove one, by its id")
    parser.add_argument("--folder", type=Path, default=ROOT / FOLDER, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    own = OwnContracts(args.folder)

    if args.list:
        ids = own.ids()
        if not ids:
            print("No contracts of your own have been added.")
        for contract in ids:
            entry = own.entry(contract)
            print(f"{contract}  ({entry['kind']}, from {entry['file']}, added {entry['added']})")
        return
    if args.remove:
        try:
            own.remove(args.remove)
        except KeyError:
            raise SystemExit(f"No contract of yours has the id {args.remove!r}; see --list.")
        print(f"Removed {args.remove} and the copies kept of it.")
        return
    if args.file is None:
        parser.error("give a file to add, or --list, or --remove ID")
    try:
        added = own.add(args.file.resolve(), args.name)
    except Unreadable as problem:
        raise SystemExit(str(problem)) from problem
    print("\n".join(shown(added)))


if __name__ == "__main__":
    main()

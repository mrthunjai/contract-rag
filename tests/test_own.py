"""Your own contracts: adding them, keeping them apart, page numbers, and privacy."""

import asyncio
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from contract_search.add_contract import main as add_main
from contract_search.choose import Searcher
from contract_search.compare import Corpus
from contract_search.own import OwnContracts
from contract_search.tools import Library, Problem, Search, own_searcher
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_readers import HAS_PYPDF, make_docx, make_pdf  # noqa: E402

try:
    from mcp import Client
except ImportError:
    Client = None

ROOT = Path(__file__).resolve().parent.parent
A = "cuad/alpha.txt"
ALPHA = (
    "Supply Agreement between Alpha Widgets and Beta Metals.\n"
    "This Agreement is governed by the laws of Nevada.\n"
)
LEASE = (
    "Contrato de Arrendamento between Açaí Foods Ltda and Größe Properties, São Paulo.\n"
    "The tenant shall pay rent monthly in advance.\n"
    "This lease is governed by the laws of the State of New York.\n"
)
LINE = "This Agreement shall be governed by the laws of the State of Delaware, without regard to conflicts."


class NoOpinion:
    def scores(self, pairs):
        return [0.0] * len(pairs)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        corpus = self.dir / "corpus"
        (corpus / "cuad").mkdir(parents=True)
        (corpus / A).write_text(ALPHA, encoding="utf-8")
        self.own = OwnContracts(self.dir / "my_contracts")
        self.library = Library(corpus, [A], self.dir / "out", self.own)
        self.lease = self.dir / "Contrato São Paulo.txt"
        self.lease.write_text(LEASE, encoding="utf-8")

    def search(self):
        corpus = Corpus(self.dir / "corpus", [A], "sentences", 60)
        return Search(
            self.library,
            Searcher(corpus, corpus.index),
            NoOpinion(),
            lambda ids: own_searcher(self.own.folder, ids),
        )


class Adding(Base):
    def test_a_text_file_is_added_with_an_id_and_its_text_kept(self):
        added = self.own.add(self.lease)
        self.assertEqual(added["contract"], "mine/Contrato_São_Paulo.txt")
        self.assertFalse(added["already_added"])
        self.assertEqual(added["kind"], "txt")
        self.assertIsNone(added["pages"])
        self.assertIn(added["contract"], self.library)
        self.assertEqual(self.library.text(added["contract"]), LEASE)
        self.assertTrue((self.own.folder / "originals" / "Contrato_São_Paulo.txt").is_file())

    def test_the_same_file_twice_keeps_its_first_id(self):
        first = self.own.add(self.lease)
        again = self.own.add(self.lease)
        self.assertTrue(again["already_added"])
        self.assertEqual(again["contract"], first["contract"])
        self.assertEqual(self.own.ids(), [first["contract"]])

    def test_a_different_file_with_the_same_name_gets_its_own_id(self):
        self.own.add(self.lease)
        other = self.dir / "other" / self.lease.name
        other.parent.mkdir()
        other.write_text(LEASE + "Signed.\n", encoding="utf-8")
        self.assertEqual(self.own.add(other)["contract"], "mine/Contrato_São_Paulo-2.txt")

    def test_a_name_can_be_given(self):
        self.assertEqual(self.own.add(self.lease, "lease 2026")["contract"], "mine/lease_2026.txt")

    def test_a_word_file_is_added(self):
        path = self.dir / "nda.docx"
        make_docx(path, "<w:p><w:r><w:t>Mutual Non-Disclosure Agreement.</w:t></w:r></w:p>")
        added = self.own.add(path)
        self.assertEqual(added["kind"], "docx")
        self.assertEqual(self.library.text(added["contract"]), "Mutual Non-Disclosure Agreement.")

    def test_a_file_that_cannot_be_read_is_refused_with_the_reason_and_nothing_kept(self):
        sheet = self.dir / "prices.xlsx"
        sheet.write_bytes(b"PK")
        with self.assertRaisesRegex(Problem, "only .txt, .docx and .pdf"):
            self.library.add_contract(str(sheet))
        with self.assertRaisesRegex(Problem, "not a full path"):
            self.library.add_contract("Contrato São Paulo.txt")
        with self.assertRaisesRegex(Problem, "no file"):
            self.library.add_contract(str(self.dir / "missing.pdf"))
        self.assertEqual(self.own.ids(), [])
        self.assertFalse((self.own.folder / "originals").exists())

    def test_removing_forgets_the_contract_and_deletes_its_copies(self):
        contract = self.own.add(self.lease)["contract"]
        self.own.remove(contract)
        self.assertEqual(self.own.ids(), [])
        self.assertNotIn(contract, self.library)
        self.assertEqual(list((self.own.folder / "originals").iterdir()), [])
        with self.assertRaisesRegex(Problem, "No contract has the id"):
            self.library.read_section(contract, 0, 10)

    def test_an_id_that_looks_like_yours_but_was_never_added_is_refused(self):
        with self.assertRaisesRegex(Problem, "No contract has the id"):
            self.library.text("mine/nothing.txt")


@unittest.skipUnless(HAS_PYPDF, "needs pypdf")
class Pages(Base):
    def setUp(self):
        super().setUp()
        path = self.dir / "supply.pdf"
        make_pdf(path, [[LINE, LINE, "Section 1. Term of five years."], [LINE, LINE, "Section 2. Payment within thirty days."]])
        self.added = self.library.add_contract(str(path))
        self.contract = self.added["contract"]
        self.text = self.library.text(self.contract)

    def test_a_pdf_is_added_with_its_page_count(self):
        self.assertEqual(self.added["kind"], "pdf")
        self.assertEqual(self.added["pages"], 2)

    def test_a_citation_says_which_page(self):
        cited = self.library.get_citation(self.contract, "Payment within thirty days")
        self.assertEqual(cited["pages"], [2, 2])
        self.assertTrue(cited["citation"].endswith(", page 2"))
        first = self.library.get_citation(self.contract, "Section 1. Term of five years.")
        self.assertTrue(first["citation"].endswith(", page 1"))

    def test_a_stretch_across_the_page_break_gives_both_pages(self):
        start = self.text.index("Section 1")
        end = self.text.index("Section 2") + 5
        self.assertEqual(self.library.read_section(self.contract, start, end)["pages"], [1, 2])

    def test_a_tracked_change_cites_the_page(self):
        start = self.text.index("Section 2")
        made = self.library.clause_as_tracked_change(self.contract, start, len(self.text))
        self.assertTrue(made["citation"].endswith(", page 2"))

    def test_search_excerpts_carry_pages(self):
        result = self.search().search("When is payment due?", self.contract)
        self.assertTrue(result["excerpts"])
        for excerpt in result["excerpts"]:
            self.assertIn("pages", excerpt)

    def test_a_benchmark_contract_has_no_pages(self):
        self.assertNotIn("pages", self.library.read_section(A, 0, 10))
        self.assertNotIn("page", self.library.get_citation(A, "governed by the laws of Nevada")["citation"])

    def test_a_scanned_pdf_is_refused_with_the_reason(self):
        scan = self.dir / "scan.pdf"
        make_pdf(scan, [["p. 1"], ["p. 2"]])
        with self.assertRaisesRegex(Problem, "looks like a scan"):
            self.library.add_contract(str(scan))


class Collections(Base):
    def test_with_none_of_your_own_the_benchmark_is_searched(self):
        result = self.search().search("Which laws is it governed by?")
        self.assertEqual((result["collection"], result["contract"]), ("benchmark", A))

    def test_once_you_add_one_your_own_are_searched_unless_told_otherwise(self):
        search = self.search()
        mine = self.own.add(self.lease)["contract"]
        result = search.search("Which laws is it governed by?")
        self.assertEqual((result["collection"], result["contract"]), ("own", mine))
        self.assertIn("New York", " ".join(e["text"] for e in result["excerpts"]))
        result = search.search("Which laws is it governed by?", collection="benchmark")
        self.assertEqual((result["collection"], result["contract"]), ("benchmark", A))

    def test_an_id_decides_the_collection(self):
        mine = self.own.add(self.lease)["contract"]
        self.assertEqual(self.search().search("rent", A)["collection"], "benchmark")
        self.assertEqual(self.search().search("rent", mine)["collection"], "own")
        with self.assertRaisesRegex(Problem, "is in the own collection"):
            self.search().search("rent", mine, collection="benchmark")

    def test_asking_for_your_own_before_adding_any_says_how(self):
        with self.assertRaisesRegex(Problem, "No contracts of your own"):
            self.search().search("rent", collection="own")
        with self.assertRaisesRegex(Problem, "collection must be"):
            self.search().search("rent", collection="mine")

    def test_a_contract_added_after_the_first_search_is_found_by_the_next(self):
        search = self.search()
        self.own.add(self.lease)
        search.search("rent")
        nda = self.dir / "nda.txt"
        nda.write_text("Mutual Non-Disclosure Agreement between Gamma Labs and Delta Health.\n"
                       "Confidential Information excludes public information.\n", encoding="utf-8")
        added = self.own.add(nda)["contract"]
        result = search.search("What does Confidential Information exclude?", "non-disclosure agreement Gamma Labs")
        self.assertEqual(result["contract"], added)

    def test_the_benchmark_files_are_untouched(self):
        before = (self.dir / "corpus" / A).read_bytes()
        self.own.add(self.lease)
        self.assertEqual((self.dir / "corpus" / A).read_bytes(), before)
        self.assertEqual(sorted(p.name for p in (self.dir / "corpus").rglob("*") if p.is_file()), ["alpha.txt"])


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class NeverCommitted(unittest.TestCase):
    def git(self, *args):
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)

    def test_git_ignores_everything_in_my_contracts(self):
        if self.git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
            self.skipTest("not a git checkout")
        for path in ("my_contracts/contracts.json", "my_contracts/originals/Supply Agreement.pdf",
                     "my_contracts/mine/lease.txt", "my_contracts/vectors.npz"):
            self.assertEqual(self.git("check-ignore", "-q", path).returncode, 0, path)
        self.assertEqual(self.git("ls-files", "my_contracts").stdout, "")


class CommandLine(Base):
    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            add_main([*argv, "--folder", str(self.own.folder)])
        return out.getvalue()

    def test_add_list_and_remove(self):
        self.assertIn("Added as mine/Contrato_São_Paulo.txt.", self.run_main(str(self.lease)))
        self.assertIn("Already added as", self.run_main(str(self.lease)))
        self.assertIn("mine/Contrato_São_Paulo.txt  (txt, from Contrato São Paulo.txt", self.run_main("--list"))
        self.assertIn("Removed", self.run_main("--remove", "mine/Contrato_São_Paulo.txt"))
        self.assertIn("No contracts of your own", self.run_main("--list"))

    def test_an_unreadable_file_stops_with_the_reason(self):
        (self.dir / "notes.odt").write_bytes(b"PK")
        with self.assertRaisesRegex(SystemExit, "only .txt, .docx and .pdf"):
            self.run_main(str(self.dir / "notes.odt"))


@unittest.skipIf(Client is None, "the MCP SDK is not installed")
class ThroughTheServer(Base):
    def setUp(self):
        super().setUp()
        from contract_search.mcp_server import build
        from contract_search.query_log import QueryLog

        self.log = self.dir / "log.jsonl"
        self.server = build(self.library, self.search, QueryLog(self.log, with_questions=True))

    def call(self, name, arguments):
        async def go():
            async with Client(self.server) as client:
                return await client.call_tool(name, arguments)

        return asyncio.run(go())

    def test_a_contract_added_by_the_assistant_is_then_searched(self):
        added = self.call("add_contract", {"path": str(self.lease)})
        self.assertFalse(added.is_error)
        contract = added.structured_content["contract"]
        found = self.call("search_contracts", {"question": "When is rent paid?"})
        self.assertEqual(found.structured_content["collection"], "own")
        self.assertEqual(found.structured_content["contract"], contract)

    def test_a_refusal_reaches_the_assistant_as_a_readable_error(self):
        (self.dir / "notes.odt").write_bytes(b"PK")
        result = self.call("add_contract", {"path": str(self.dir / "notes.odt")})
        self.assertTrue(result.is_error)
        self.assertIn("only .txt, .docx and .pdf", result.content[0].text)

    def test_the_log_never_holds_a_file_name_even_with_inputs_logged(self):
        contract = self.call("add_contract", {"path": str(self.lease), "name": "Açaí lease"}).structured_content["contract"]
        self.call("read_section", {"contract": contract, "start": 0, "end": 20})
        self.call("search_contracts", {"question": "rent", "contract": contract})
        written = self.log.read_text(encoding="utf-8")
        for private in ("Contrato", "São Paulo", "Açaí", "lease", str(self.dir)):
            self.assertNotIn(private, written)
        lines = [json.loads(line) for line in written.splitlines()]
        self.assertEqual([line["tool"] for line in lines], ["add_contract", "read_section", "search_contracts"])
        self.assertEqual(lines[0]["inputs"], {})
        self.assertEqual(lines[1]["inputs"]["contract"], "mine/(your contract)")


if __name__ == "__main__":
    unittest.main()

"""Reading .txt, .docx and .pdf files into text with page starts."""

import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

from contract_search.readers import Read, Unreadable, read_contract, rebuild_paragraphs

HAS_PYPDF = importlib.util.find_spec("pypdf") is not None

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_docx(path: Path, body: str) -> None:
    """A Word file holding `body` (WordprocessingML inside <w:body>)."""
    document = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document.encode("utf-8"))


def make_pdf(path: Path, pages: list[list[str]]) -> None:
    """A PDF with one page per list of lines, in Helvetica. Written by hand, so
    the tests need no PDF-writing package."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    pages_id = len(objects) + 1 + 2 * len(pages) + 0  # placeholder, fixed below
    kids = []
    contents = []
    for lines in pages:
        stream = b"BT /F1 11 Tf 72 720 Td 14 TL "
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream += b"(" + escaped.encode("cp1252") + b") Tj T* "
        stream += b"ET"
        contents.append(add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"))
    pages_id = len(objects) + len(pages) + 1
    for content in contents:
        kids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>" % (pages_id, font, content)
            )
        )
    assert add(
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    ) == pages_id
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref)
    path.write_bytes(out)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)


class Text(Base):
    def test_utf8_text_is_read_with_its_letters(self):
        path = self.dir / "lease.txt"
        path.write_text("Contrato de locação em São Paulo.\r\nGröße: 40 m².\n", encoding="utf-8")
        read = read_contract(path)
        self.assertEqual(read.text, "Contrato de locação em São Paulo.\nGröße: 40 m².\n")
        self.assertEqual((read.page_starts, read.kind), ((0,), "txt"))

    def test_every_kind_of_space_becomes_an_ordinary_space(self):
        # Many PDFs put a non-breaking space between words; it must not vanish.
        path = self.dir / "spaces.txt"
        path.write_text("THIS\u00a0RESELLER\u202fAGREEMENT\u2007of\u3000Tōkyō\fPage 2", encoding="utf-8")
        self.assertEqual(read_contract(path).text, "THIS RESELLER AGREEMENT of Tōkyō\nPage 2")

    def test_text_that_is_not_utf8_is_refused(self):
        path = self.dir / "old.txt"
        path.write_bytes("Café".encode("cp1252"))
        with self.assertRaisesRegex(Unreadable, "not UTF-8"):
            read_contract(path)

    def test_an_empty_file_is_refused(self):
        path = self.dir / "empty.txt"
        path.write_text("  \n")
        with self.assertRaisesRegex(Unreadable, "no text"):
            read_contract(path)

    def test_other_kinds_and_missing_files_are_refused_with_a_reason(self):
        path = self.dir / "contract.rtf"
        path.write_text("x")
        with self.assertRaisesRegex(Unreadable, r"only \.txt, \.docx and \.pdf"):
            read_contract(path)
        with self.assertRaisesRegex(Unreadable, "There is no file"):
            read_contract(self.dir / "missing.pdf")


class Word(Base):
    def test_paragraphs_tabs_and_breaks_become_lines(self):
        path = self.dir / "agreement.docx"
        make_docx(
            path,
            "<w:p><w:r><w:t>1.</w:t><w:tab/><w:t xml:space='preserve'>Term. </w:t></w:r>"
            "<w:r><w:t>Two years.</w:t><w:br/><w:t>Renewable.</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Governed by the laws of Québec.</w:t></w:r></w:p>",
        )
        read = read_contract(path)
        self.assertEqual(read.text, "1.\tTerm. Two years.\nRenewable.\nGoverned by the laws of Québec.")
        self.assertEqual(read.kind, "docx")

    def test_tracked_changes_read_as_if_accepted(self):
        path = self.dir / "redline.docx"
        make_docx(
            path,
            "<w:p><w:r><w:t xml:space='preserve'>Payment within </w:t></w:r>"
            "<w:del w:id='1' w:author='a' w:date='2026-01-01T00:00:00Z'><w:r><w:delText>30</w:delText></w:r></w:del>"
            "<w:ins w:id='2' w:author='a' w:date='2026-01-01T00:00:00Z'><w:r><w:t>45</w:t></w:r></w:ins>"
            "<w:r><w:t xml:space='preserve'> days.</w:t></w:r></w:p>",
        )
        self.assertEqual(read_contract(path).text, "Payment within 45 days.")

    def test_table_cells_are_read_in_order(self):
        path = self.dir / "schedule.docx"
        make_docx(
            path,
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Fee</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>€1,000</w:t></w:r></w:p></w:tc></w:tr></w:tbl>",
        )
        self.assertEqual(read_contract(path).text, "Fee\n€1,000")

    def test_a_file_that_is_not_a_word_file_is_refused(self):
        path = self.dir / "fake.docx"
        path.write_text("not a zip")
        with self.assertRaisesRegex(Unreadable, "not a Word"):
            read_contract(path)

    def test_the_tracked_change_writer_output_reads_back(self):
        from datetime import datetime, timezone

        from contract_search.tracked_change import write_docx

        path = self.dir / "clause.docx"
        write_docx(path, "From: a contract", "The Licensee shall pay royalties.", "cuad/a.txt, 1-30",
                   datetime(2026, 12, 17, tzinfo=timezone.utc))
        self.assertIn("The Licensee shall pay royalties.", read_contract(path).text)


@unittest.skipUnless(HAS_PYPDF, "needs pypdf")
class Pdf(Base):
    LINES = "This Agreement shall be governed by the laws of the State of Delaware, without regard to conflicts."

    def test_pages_are_read_in_order_with_their_starts(self):
        path = self.dir / "two_pages.pdf"
        make_pdf(path, [[self.LINES, self.LINES, "Section 1. Term."], [self.LINES, self.LINES, "Section 2. Payment."]])
        read = read_contract(path)
        self.assertEqual(read.kind, "pdf")
        self.assertEqual(len(read.page_starts), 2)
        second = read.text.index("Section 2")
        self.assertEqual(read.page_of(second), 2)
        self.assertEqual(read.page_of(read.text.index("Section 1")), 1)
        self.assertLess(read.text.index("Section 1"), read.page_starts[1])

    def test_a_pdf_with_almost_no_text_is_refused_as_a_scan(self):
        path = self.dir / "scan.pdf"
        make_pdf(path, [["p. 1"], ["p. 2"]])
        with self.assertRaisesRegex(Unreadable, "looks like a scan"):
            read_contract(path)

    def test_a_file_that_is_not_a_pdf_is_refused(self):
        path = self.dir / "fake.pdf"
        path.write_text("hello")
        with self.assertRaises(Unreadable):
            read_contract(path)


class Paragraphs(unittest.TestCase):
    FULL = "x" * 90  # a full-width printed line

    def test_lines_inside_a_paragraph_are_joined_and_a_short_last_line_ends_it(self):
        page = (
            "The Distributor shall purchase the Products at the prices set out in Exhibit\n"
            "B and shall pay each invoice within thirty (30) days of the date of the invoice\n"
            "received from the Supplier.\n"
            "This Agreement is governed by the laws of the State of Washington, without regard\n"
            "to its rules on conflicts of law.\n"
        )
        self.assertEqual(
            rebuild_paragraphs(page).split("\n"),
            [
                "The Distributor shall purchase the Products at the prices set out in Exhibit B and shall "
                "pay each invoice within thirty (30) days of the date of the invoice received from the Supplier.",
                "This Agreement is governed by the laws of the State of Washington, without regard to its "
                "rules on conflicts of law.",
            ],
        )

    def test_numbered_and_lettered_items_and_headings_start_new_paragraphs(self):
        # Each item's first line is full width, so only the item start breaks it.
        items = ["1.1 Term begins ", "(a) first item ", "(iv) fourth item ", "ARTICLE 5 PAYMENT ", "• a bullet ", "2) second "]
        lines = [self.FULL]
        for item in items:
            lines += [item + self.FULL[len(item):], self.FULL]
        got = rebuild_paragraphs("\n".join(lines)).split("\n")
        self.assertEqual(len(got), 1 + len(items))
        self.assertEqual([p[:6] for p in got[1:]], [item[:6] for item in items])

    def test_a_year_or_amount_at_the_start_of_a_line_does_not_break_the_sentence(self):
        page = f"{self.FULL} dated April 18,\n2017 between the parties and {self.FULL}\n2,500 dollars {self.FULL}\n"
        self.assertEqual(len(rebuild_paragraphs(page).split("\n")), 1)

    def test_blank_lines_end_paragraphs_and_letters_are_kept(self):
        page = f"{self.FULL} São Paulo\n{self.FULL}\n\n{self.FULL} Größe\n{self.FULL}"
        got = rebuild_paragraphs(page).split("\n")
        self.assertEqual(len(got), 2)
        self.assertIn("São Paulo", got[0])
        self.assertIn("Größe", got[1])

    def test_an_empty_page_stays_empty(self):
        self.assertEqual(rebuild_paragraphs("\n \n"), "")


class PageOf(unittest.TestCase):
    def test_positions_map_to_pages_counted_from_one(self):
        read = Read("aaaa\nbbbb\ncccc\n", (0, 5, 10), "pdf")
        self.assertEqual([read.page_of(p) for p in (0, 4, 5, 9, 10, 14)], [1, 1, 2, 2, 3, 3])


if __name__ == "__main__":
    unittest.main()

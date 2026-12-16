"""The Word file: its parts, and that the clause is a tracked insertion."""

import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree

from contract_search.tracked_change import AUTHOR, document_xml, paragraphs, write_docx

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WHEN = datetime(2026, 12, 16, 9, 30, tzinfo=timezone.utc)


def body(clause, source="Clause from a contract", citation="Source: somewhere"):
    return ElementTree.fromstring(document_xml(source, clause, citation, WHEN)).find(f"{W}body")


def text_of(element):
    return "".join(node.text or "" for node in element.iter(f"{W}t"))


class Paragraphs(unittest.TestCase):
    def test_one_paragraph_per_line_with_blank_lines_dropped(self):
        self.assertEqual(paragraphs("  First line. \n\n\nSecond   line.\n"), ["First line.", "Second line."])

    def test_only_white_space_is_no_paragraphs(self):
        self.assertEqual(paragraphs(" \n\t\n"), [])


class Document(unittest.TestCase):
    def test_the_clause_is_inside_a_tracked_insertion_and_nothing_else_is(self):
        found = body("The clause.")
        first, clause, last = found.findall(f"{W}p")
        self.assertEqual(text_of(first), "Clause from a contract")
        self.assertEqual(text_of(last), "Source: somewhere")
        self.assertIsNone(first.find(f".//{W}ins"))
        self.assertIsNone(last.find(f".//{W}ins"))
        [insertion] = clause.findall(f"{W}ins")
        self.assertEqual(text_of(insertion), "The clause.")
        # No clause text sits outside the insertion.
        self.assertEqual(text_of(clause), "The clause.")

    def test_each_paragraph_end_is_tracked_so_rejecting_leaves_no_empty_paragraph(self):
        found = body("One.\nTwo.")
        clause_paragraphs = found.findall(f"{W}p")[1:-1]
        self.assertEqual(len(clause_paragraphs), 2)
        for paragraph in clause_paragraphs:
            self.assertIsNotNone(paragraph.find(f"{W}pPr/{W}rPr/{W}ins"))

    def test_every_tracked_change_has_its_own_id_an_author_and_the_date(self):
        found = body("One.\nTwo.\nThree.")
        changes = list(found.iter(f"{W}ins"))
        self.assertEqual(len(changes), 6)
        ids = [change.get(f"{W}id") for change in changes]
        self.assertEqual(len(set(ids)), 6)
        for change in changes:
            self.assertEqual(change.get(f"{W}author"), AUTHOR)
            self.assertEqual(change.get(f"{W}date"), "2026-12-16T09:30:00Z")

    def test_the_date_is_written_in_utc_whatever_zone_it_was_given_in(self):
        india = timezone(timedelta(hours=5, minutes=30))
        xml = document_xml("s", "c", "t", datetime(2026, 12, 16, 15, 0, tzinfo=india))
        self.assertIn('w:date="2026-12-16T09:30:00Z"', xml)

    def test_characters_that_mean_something_in_xml_come_through_as_text(self):
        clause = 'Fees < $5 & "costs" > 0 for Société Générale, 東京 and São Paulo'
        [insertion] = [node for node in body(clause).iter(f"{W}ins") if len(node)]
        self.assertEqual(text_of(insertion), clause)

    def test_runs_of_spaces_and_tabs_inside_a_paragraph_become_one_space(self):
        found = body("assign or transfer its rights or          obligations\tunder this Agreement")
        [insertion] = [node for node in found.iter(f"{W}ins") if len(node)]
        self.assertEqual(
            text_of(insertion), "assign or transfer its rights or obligations under this Agreement"
        )

    def test_a_character_xml_does_not_allow_is_left_out(self):
        self.assertEqual(text_of(body("Page\x08break\x00here").findall(f"{W}p")[1]), "Pagebreakhere")

    def test_a_clause_with_no_text_is_refused(self):
        with self.assertRaises(ValueError):
            document_xml("s", " \n ", "t", WHEN)


class File(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "new folder" / "clause.docx"

    def test_the_file_is_a_zip_with_the_three_parts_word_needs(self):
        write_docx(self.path, "Clause from a contract", "The clause.", "Source: x", WHEN)
        with zipfile.ZipFile(self.path) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(
                archive.namelist(), ["[Content_Types].xml", "_rels/.rels", "word/document.xml"]
            )
            for name in archive.namelist():
                ElementTree.fromstring(archive.read(name))
            self.assertIn(b'Target="word/document.xml"', archive.read("_rels/.rels"))
            self.assertIn(b"/word/document.xml", archive.read("[Content_Types].xml"))

    def test_writing_the_same_thing_twice_gives_the_same_bytes(self):
        write_docx(self.path, "s", "The clause.", "t", WHEN)
        first = self.path.read_bytes()
        write_docx(self.path, "s", "The clause.", "t", WHEN)
        self.assertEqual(self.path.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()

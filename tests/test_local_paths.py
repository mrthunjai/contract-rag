"""Folder names of the machine a result was made on are not saved with it."""

import unittest
from pathlib import Path

from contract_search.local_paths import without_local_folders

ROOT = Path("/Users/someone/Documents/contract search")
HOME = Path("/Users/someone")


class WithoutLocalFolders(unittest.TestCase):
    def hide(self, text):
        return without_local_folders(text, ROOT, HOME)

    def test_a_file_in_the_project_is_shown_from_the_project_folder(self):
        got = self.hide('{"path": "/Users/someone/Documents/contract search/out/São Paulo.docx"}')
        self.assertEqual(got, '{"path": "<project>/out/São Paulo.docx"}')

    def test_a_link_to_the_file_is_changed_too(self):
        got = self.hide("file:///Users/someone/Documents/contract%20search/out/a.docx")
        self.assertEqual(got, "file://<project>/out/a.docx")

    def test_a_file_elsewhere_in_the_home_folder_is_shown_from_the_home_folder(self):
        self.assertEqual(self.hide("/Users/someone/Library/claude"), "~/Library/claude")

    def test_nothing_of_the_home_folders_name_is_left(self):
        text = "/Users/someone/a /Users/someone/Documents/contract search/b"
        self.assertNotIn("someone", self.hide(text))

    def test_other_text_is_left_alone(self):
        self.assertEqual(self.hide("cuad/a.txt, characters 5 to 9"), "cuad/a.txt, characters 5 to 9")


if __name__ == "__main__":
    unittest.main()

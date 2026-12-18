"""The command-line search and the check of what the full setup needs."""

import tempfile
import unittest
from pathlib import Path

from contract_search.prepare import missing, vectors_file
from contract_search.search import KeepsTheOrder, shown


class Shown(unittest.TestCase):
    def test_a_result_is_printed_with_its_contract_the_next_best_and_each_excerpts_place(self):
        result = {
            "collection": "benchmark",
            "contract": "cuad/a.txt",
            "contract_opening": "Licence Agreement between Açaí Foods and Beta Bank",
            "contract_characters": 5_000,
            "other_contracts": [{"contract": "cuad/b.txt", "contract_opening": "Lease"}],
            "excerpts": [{"start": 1_200, "end": 1_240, "text": "governed by   the laws\nof São Paulo."}],
        }
        lines = shown(result)
        # Since stage 7c the first line says which collection was searched.
        self.assertEqual(lines[0], "Collection: the benchmark")
        self.assertEqual(lines[1], "Contract: cuad/a.txt")
        self.assertIn("Next best: cuad/b.txt", lines)
        self.assertIn("1 excerpts, 40 of the contract's 5,000 characters:", lines)
        self.assertIn("[characters 1,200 to 1,240]", lines)
        self.assertEqual(lines[-1], "governed by the laws of São Paulo.")

    def test_the_stand_in_reranker_moves_nothing(self):
        self.assertEqual(KeepsTheOrder().scores([("q", "a"), ("q", "b")]), [0.0, 0.0])


class Missing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_on_a_new_machine_both_models_and_the_vectors_are_missing(self):
        lacking = missing(self.root)
        self.assertEqual(len(lacking), 3)
        self.assertIn("the saved passage vectors", lacking)

    def test_nothing_is_missing_once_all_three_are_there(self):
        for name in ("models--BAAI--bge-small-en-v1.5", "models--BAAI--bge-reranker-v2-m3"):
            (self.root / "models" / name).mkdir(parents=True)
        vectors_file(self.root).parent.mkdir(parents=True)
        vectors_file(self.root).write_bytes(b"")
        self.assertEqual(missing(self.root), [])


if __name__ == "__main__":
    unittest.main()

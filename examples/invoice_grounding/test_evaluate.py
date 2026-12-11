import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pymupdf as pdf

from evaluate import align, by_label, evaluate, is_unique, score, serialize
from generate import generate


class GroundingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.cases = {r["id"]: r for r in generate(cls.folder)}
        cls.results = list(evaluate(cls.folder))

    def test_denominators(self):
        for method, expected in {
            "known": {"correct": 32, "wrong_cell": 8, "wrong_page": 8},
            "unique_only": {"correct": 24, "no_location": 24},
            "label": {"correct": 48},
        }.items():
            rows = [r for r in self.results if r["method"] == method]
            self.assertCountEqual([r["case"] for r in rows], list(self.cases))
            self.assertEqual(Counter(r["outcome"] for r in rows), expected)
            for row in rows:
                self.assertEqual(row["value"], self.cases[row["case"]]["amount"])

    def test_all_misattributions_land_on_the_quote(self):
        for row in self.results:
            case = self.cases[row["case"]]
            repeated = case["condition"] == "repeated"
            if row["method"] == "unique_only":
                self.assertEqual(row["source_page"] is None, repeated)
            if row["method"] != "known":
                continue
            with self.subTest(case=row["case"]):
                wrong = repeated and case["layout"] != "ledger"
                target = case["quote"] if wrong else case
                self.assertEqual(row["source_page"], target["page"])
                box = pdf.Rect([float(x) for x in row["source_box"].split()])
                self.assertFalse(box.is_empty)
                self.assertTrue(pdf.Rect(target["bbox"]).contains(box))

    def test_missing_and_ambiguous_values(self):
        text, provenance = serialize(self.folder / "es-MX-multipage-repeated-1.pdf")
        self.assertIsNone(align(text, provenance, "999,999.99"))
        self.assertEqual(by_label(text.replace("Total a pagar", "Otra cosa"), provenance), (None, None))
        self.assertEqual(by_label(text + "\n" + text, provenance), (None, None))

    def test_uniqueness_uses_whole_cells(self):
        self.assertTrue(is_unique("| A | 11,000.00 |\n| B | 1,000.00 |", "1,000.00"))

    def test_scoring_rejects_an_empty_box_and_separates_value_errors(self):
        case = self.cases["fr-FR-summary-repeated-1"]
        empty = SimpleNamespace(page_no=1, bbox=(505, 650, 505, 659))
        self.assertEqual(score(case, case["amount"], empty), "wrong_cell")
        self.assertEqual(score(case, None, None), "no_value")
        self.assertEqual(score(case, "0,00", None), "wrong_value")
        self.assertEqual(score(case, case["amount"], None), "no_location")


if __name__ == "__main__":
    unittest.main()

import json
import unittest
from decimal import Decimal, ROUND_HALF_UP
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as pdf

from generate import generate


class InvoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.records = generate(cls.folder)

    def test_manifest_and_factorial_design(self):
        data = (self.folder / "manifest.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(data), self.records)
        self.assertEqual(len({r["id"] for r in self.records}), 48)
        self.assertCountEqual(
            (r["file"] for r in self.records), (p.name for p in self.folder.glob("*.pdf"))
        )
        self.assertCountEqual(
            ((r["language"], r["layout"], r["condition"], r["variant"]) for r in self.records),
            product(("fr-FR", "es-MX"), ("summary", "ledger", "multipage"),
                    ("unique", "repeated"), range(1, 5)),
        )

    def test_source_cells_and_paired_text(self):
        pairs = {}
        for r in self.records:
            with self.subTest(case=r["id"]), pdf.open(self.folder / r["file"]) as doc:
                self.assertEqual(len(doc), 2 if r["layout"] == "multipage" else 1)
                self.assertEqual(r["page"], len(doc))
                quote = r["quote"]
                self.assertEqual(quote["page"], 1)
                lines = [line for p in doc for line in p.get_text().splitlines()]
                for cell in (r, quote):
                    page = doc[cell["page"] - 1]
                    self.assertEqual(page.get_textbox(cell["bbox"]).strip(), cell["amount"])
                    self.assertEqual(lines.count(cell["label"]), 1)
                    self.assertEqual(lines[lines.index(cell["label"]) + 1], cell["amount"])
                repeated = r["condition"] == "repeated"
                self.assertEqual(lines.count(r["amount"]), 2 if repeated else 1)
                self.assertEqual(quote["amount"] == r["amount"], repeated)
                after = lines.index(quote["label"]) > lines.index(r["label"])
                self.assertEqual(after, r["layout"] == "ledger")

                # Only the initial quote may differ within a pair.
                del lines[lines.index(quote["label"]) + 1]
                key = r["language"], r["layout"], r["variant"]
                self.assertEqual(lines, pairs.setdefault(key, lines))

    def test_amount_due_from_printed_line_items(self):
        for r in self.records:
            with self.subTest(case=r["id"]), pdf.open(self.folder / r["file"]) as doc:
                fr = r["language"] == "fr-FR"
                self.assertEqual(r["currency"], "EUR" if fr else "MXN")
                self.assertEqual(r["label"], "Net à payer" if fr else "Total a pagar")

                def parse(value):
                    pattern = r"\d{1,3}(?: \d{3})*,\d{2}" if fr else r"\d{1,3}(?:,\d{3})*\.\d{2}"
                    self.assertRegex(value, "^" + pattern + "$")
                    return Decimal(value.replace(" ", "").replace(",", ".") if fr
                                   else value.replace(",", ""))

                items, totals = [], []
                for page in doc:
                    for block in page.get_text("blocks"):
                        row = block[4].splitlines()
                        if len(row) == 4 and row[1].isdigit():
                            price = parse(row[2]) * int(row[1])
                            self.assertEqual(price, parse(row[3]))
                            items.append(price)
                        elif len(row) == 2 and row[1][0].isdigit() and "/" not in row[1]:
                            if row[0] != r["quote"]["label"]:
                                totals.append(row)
                self.assertEqual(len(items), 16 if len(doc) == 2 else 5)
                self.assertEqual(len(totals), 5)
                index = 0 if r["layout"] == "ledger" else 4
                self.assertEqual(r["cell"], f"B{index + 1}")
                self.assertEqual(totals.pop(index), [r["label"], r["amount"]])
                subtotal, tax, gross, deposit = (parse(row[1]) for row in totals)
                self.assertEqual(subtotal, sum(items))
                rate = Decimal("0.20" if fr else "0.16")
                self.assertEqual(tax, (subtotal * rate).quantize(Decimal("0.01"), ROUND_HALF_UP))
                self.assertEqual(gross, subtotal + tax)
                self.assertEqual(gross - deposit, parse(r["amount"]))
                self.assertEqual((gross - deposit) * 100, r["amount_minor"])


if __name__ == "__main__":
    unittest.main()

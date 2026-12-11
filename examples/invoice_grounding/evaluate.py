"""Compare amount-only alignment with a row-scoped extraction on text PDFs."""

import csv
import json
import re
from collections import Counter
from pathlib import Path

import pymupdf as pdf
from docling_core.types.doc.base import BoundingBox, CoordOrigin, Size
from docling_core.types.doc.document import DoclingDocument, ProvenanceItem, TableCell, TableData
from langextract import resolver
from langextract.core import data
from langextract_docling.provenance_serializer import ProvenanceMarkdownSerializer

AMOUNT = r"\d[\d ,]*[,.]\d{2}"
DUE = re.compile(rf"^\|[ ]*(?:Net à payer|Total a pagar)[ ]*\|[ ]*({AMOUNT})[ ]*\|[ ]*$", re.M)


def financial_rows(page):
    """Read two-column amount rows in page order, ignoring the line-item grid."""
    for block in page.get_text("dict", sort=True)["blocks"]:
        lines = block.get("lines", [])
        if len(lines) != 2:
            continue
        texts = ["".join(s["text"] for s in line["spans"]).strip() for line in lines]
        if re.fullmatch(AMOUNT, texts[1]):
            yield [(text, line["bbox"]) for text, line in zip(texts, lines)]


def box(coords):
    left, top, right, bottom = coords
    return BoundingBox(l=left, t=top, r=right, b=bottom, coord_origin=CoordOrigin.TOPLEFT)


def serialize(path):
    """Use PDF text boxes as Docling cells. No manifest fields enter this step."""
    doc = DoclingDocument(name="invoice")
    with pdf.open(path) as source:
        for number, page in enumerate(source, 1):
            doc.add_page(page_no=number, size=Size(width=page.rect.width, height=page.rect.height))
            rows = list(financial_rows(page))
            if not rows:
                continue
            cells = []
            bounds = pdf.Rect()
            for i, row in enumerate(rows):
                for j, (text, coords) in enumerate(row):
                    bounds |= pdf.Rect(coords)
                    cells.append(TableCell(
                        text=text, bbox=box(coords),
                        start_row_offset_idx=i, end_row_offset_idx=i + 1,
                        start_col_offset_idx=j, end_col_offset_idx=j + 1,
                    ))
            doc.add_table(
                data=TableData(num_rows=len(rows), num_cols=2, table_cells=cells),
                prov=ProvenanceItem(page_no=number, bbox=box(bounds), charspan=(0, 0)),
            )
    return ProvenanceMarkdownSerializer(doc=doc).serialize_with_provenance()


def align(text, provenance, value, offset=0):
    """Return one exact source box, or abstain from citing a location."""
    extraction = data.Extraction(extraction_class="amount_due", extraction_text=value)
    result, = resolver.Resolver().align(
        [extraction], source_text=text, token_offset=0, char_offset=offset,
        enable_fuzzy_alignment=False, accept_match_lesser=False,
    )
    span = result.char_interval
    if span is None or text[span.start_pos - offset:span.end_pos - offset] != value:
        return None
    parts = provenance.narrow(span.start_pos, span.end_pos)
    if len(parts) != 1 or not parts[0].exact or len(parts[0].locations) != 1:
        return None
    location = parts[0].locations[0]
    if location.coord_origin != "TOPLEFT":
        raise ValueError("Unexpected coordinate system")
    return location


def by_label(text, provenance):
    matches = list(DUE.finditer(text))
    if len(matches) != 1:
        return None, None
    row = matches[0]
    return row[1], align(row[0], provenance, row[1], row.start())


def is_unique(text, value):
    return sum(cell.strip() == value for row in text.splitlines() for cell in row.split("|")) == 1


def score(record, value, location):
    if value is None:
        return "no_value"
    if value != record["amount"]:
        return "wrong_value"
    if location is None:
        return "no_location"
    if location.page_no != record["page"]:
        return "wrong_page"
    cited = pdf.Rect(location.bbox)
    if cited.is_empty or not pdf.Rect(record["bbox"]).contains(cited):
        return "wrong_cell"
    return "correct"


def evaluate(folder):
    records = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for record in records:
        text, provenance = serialize(folder / record["file"])
        value = record["amount"]
        location = align(text, provenance, value)
        predictions = {
            "known": (value, location),
            "unique_only": (value, location if is_unique(text, value) else None),
            "label": by_label(text, provenance),
        }
        for method, (prediction, source) in predictions.items():
            yield {
                "case": record["id"], "method": method, "expected": value,
                "page": record["page"], "cell": record["cell"], "value": prediction,
                "source_page": source.page_no if source else None,
                "source_box": " ".join(f"{n:.3f}" for n in source.bbox) if source else None,
                "outcome": score(record, prediction, source),
            }


if __name__ == "__main__":
    root = Path(__file__).parent
    results = list(evaluate(root / "corpus"))
    with (root / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    for method in dict.fromkeys(r["method"] for r in results):
        counts = Counter(r["outcome"] for r in results if r["method"] == method)
        print(method, dict(counts))

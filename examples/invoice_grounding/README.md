# Which cell supports an invoice total?

In `fr-FR-multipage-repeated-1.pdf`, the initial quote on page 1 and
the amount due on page 2 both read `5 581,00`. Given that exact string,
LangExtract aligns it to the quote. The box returned by the Docling
integration fits the matched text exactly. A reviewer looking at the
highlight would still be reading the wrong page.

## Reproduce

Use Python 3.13 in a fresh virtual environment. From this directory run

```sh
python -m pip install -r requirements.txt
python generate.py
python evaluate.py
python -m unittest -v
```

The generator writes 48 synthetic text PDFs and a reference manifest to
`corpus/`. Evaluation writes one row per invoice and method to
[results.csv](results.csv). No API key, OCR or model download is needed
to run the experiment after installing dependencies.

## Results

| Method | Amounts | Right page | Right page and cell | No citation |
|---|---:|---:|---:|---:|
| Known amount, full text | supplied | 40/48 | 32/48 | 0/48 |
| Known amount, cite only if unique | supplied | 24/48 | 24/48 | 24/48 |
| Extract and align on a labelled row | 48/48 | 48/48 | 48/48 | 0/48 |

Page and cell denominators include every correct or supplied value,
including those without a citation. The uniqueness rule gets all 24
citations it emits right. It skips every repeated case.

The comparison uses 24 pairs. Only the initial quote amount changes
within a pair. With one occurrence, the full-text method gets 24/24 cells
right. With two occurrences, the position of the quote matters.

| Repeated amount | Correct cells | Where the other citations land |
|---|---:|---|
| Quote above totals | 0/8 | Quote on the same page |
| Quote below totals | 8/8 | All correct |
| Quote on page 1, totals on page 2 | 0/8 | Quote on page 1 |

## What this measures

Each layout has four variants in French and four in Mexican Spanish.
PyMuPDF reads two-column financial rows from the text layer in page order.
The adapter groups these rows into one Docling table per page, using
the text boxes as cell geometry. It excludes the line-item grid.
`ProvenanceMarkdownSerializer` supplies Markdown and its source map.
The reference cell is in the printed totals table, with a one-based row
number. Coordinates are page points from the top left.

The first two methods supply the reference amount to isolate alignment.
The third reads the value from a single row labelled `Net à payer` or
`Total a pagar`. It abstains on missing or duplicate labels. It passes
the row's character offset to the resolver to preserve document coordinates.
All methods use `Resolver.align` with fuzzy and partial matches disabled.
A citation requires a verbatim match and a single exact location from
`ProvenanceMap.narrow`. Scoring checks the page and requires the nonempty
text box to fit inside the reference amount cell.

These are controlled fixtures with fixed labels. The row rule has access
to those two labels by design. This experiment covers alignment after text
extraction. It does not evaluate a language model, Docling layout detection,
scanned invoices or tables merged across pages. The eight tests check the
paired documents, arithmetic, expected errors and abstentions.

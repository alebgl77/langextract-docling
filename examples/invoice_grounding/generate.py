"""Generate paired, text-only invoices with a known amount due and source cell."""

import json
from itertools import product
from pathlib import Path

import pymupdf as pdf

LANGUAGES = ("fr-FR", "es-MX")
LAYOUTS = ("summary", "ledger", "multipage")
CONDITIONS = ("unique", "repeated")
INK, MUTED, ACCENT = (0.09, 0.16, 0.23), (0.29, 0.38, 0.46), (0.0, 0.39, 0.36)
PAPER, RULE, TINT = (1, 1, 1), (0.83, 0.86, 0.88), (0.93, 0.96, 0.96)
LEFT, RIGHT, SPLIT = 42, 553, 402
FONTS = {name: pdf.Font(name) for name in ("helv", "hebo")}
SERVICES = (
    ("Cadrage", "Planeación"),
    ("Atelier", "Taller"),
    ("Maquette", "Maqueta"),
    ("Intégration", "Integración"),
    ("Recette", "Pruebas"),
    ("Illustration", "Ilustración"),
    ("Rédaction", "Redacción"),
    ("Photographie", "Fotografía"),
    ("Animation", "Animación"),
    ("Montage", "Edición"),
    ("Traduction", "Traducción"),
    ("Relecture", "Revisión"),
    ("Mise en ligne", "Publicación"),
    ("Documentation", "Documentación"),
    ("Formation", "Capacitación"),
    ("Assistance", "Soporte"),
)


def money(cents, language):
    whole, fraction = divmod(cents, 100)
    if language == "fr-FR":
        grouped = f"{whole:,}".replace(",", " ")
        return f"{grouped},{fraction:02}"
    return f"{whole:,}.{fraction:02}"


def text(page, x, y, value, size=11, color=INK, *, bold=False, right=False):
    font = "hebo" if bold else "helv"
    if right:
        x -= FONTS[font].text_length(value, fontsize=size)
    page.insert_text((x, y), value, fontname=font, fontsize=size, color=color)


def band(page, top, height, fill):
    page.draw_rect((LEFT, top, RIGHT, top + height), color=None, fill=fill)


def item_table(page, top, items, language):
    titles = (("Prestation", "Qté", "Prix unitaire", "Montant") if language == "fr-FR"
              else ("Servicio", "Cant.", "Precio unitario", "Importe"))
    band(page, top, 32, INK)
    rows = [titles] + [
        (name, str(qty), money(unit, language), money(qty * unit, language))
        for name, qty, unit in items
    ]
    for i, row in enumerate(rows):
        y = top + 32 * i
        if i:
            page.draw_line((LEFT, y + 32), (RIGHT, y + 32), color=RULE, width=0.6)
        for col, value in enumerate(row):
            x = (LEFT + 12, 294, 417, RIGHT - 12)[col]
            text(page, x, y + 20, value, 10, INK if i else PAPER, right=col > 0)


def amount_row(page, top, label, value, *, highlight=False):
    """Return the bounds of the value cell in points from the top left."""
    fill, color = (ACCENT, PAPER) if highlight else (TINT, INK)
    band(page, top, 36, fill)
    page.draw_line((SPLIT, top), (SPLIT, top + 36), color=PAPER, width=1)
    text(page, LEFT + 12, top + 22, label, 11, color, bold=highlight)
    text(page, RIGHT - 12, top + 22, value, 11, color, right=True, bold=highlight)
    return [SPLIT, top, RIGHT, top + 36]


def invoice(folder, language, layout, condition, variant):
    fr = language == "fr-FR"
    currency, rate = ("EUR", 20) if fr else ("MXN", 16)
    pages = 2 if layout == "multipage" else 1
    items = [
        (name[0 if fr else 1], 1 + (i + variant) % 3, 11425 + 379 * i + 627 * variant)
        for i, name in enumerate(SERVICES[:16 if pages == 2 else 5])
    ]
    subtotal = sum(qty * unit for _, qty, unit in items)
    tax = (subtotal * rate + 50) // 100
    deposit = 10000 + 1575 * variant
    due = subtotal + tax - deposit
    labels = (("Total hors taxes", "TVA 20 %", "Total TTC", "Acompte versé", "Net à payer")
              if fr else ("Subtotal", "IVA 16 %", "Total con IVA", "Anticipo", "Total a pagar"))
    totals = list(zip(labels, (subtotal, tax, subtotal + tax, deposit, due)))
    if layout == "ledger":
        totals.insert(0, totals.pop())

    case = f"{language}-{layout}-{condition}-{variant}"
    quote = {
        "page": 1,
        "label": "Devis initial" if fr else "Cotización inicial",
        "amount": money(due if condition == "repeated" else due + 15789, language),
    }
    with pdf.open() as document:
        for number in range(1, pages + 1):
            page = document.new_page(width=595, height=842)
            band(page, 36, 3, ACCENT)
            text(page, LEFT, 72, "Studio Rive" if fr else "Estudio Río", 18, ACCENT, bold=True)
            text(page, RIGHT, 72, "Facture" if fr else "Factura", 24, bold=True, right=True)
            text(page, LEFT, 110, "Client" if fr else "Cliente", 10, MUTED)
            text(page, LEFT, 130, f"Atelier {variant:02}" if fr else f"Taller {variant:02}", bold=True)
            text(page, 248, 110, "Date" if fr else "Fecha", 10, MUTED)
            text(page, 248, 130, f"{variant + 10}/04/2026")
            text(page, 360, 110, "Devise" if fr else "Moneda", 10, MUTED)
            text(page, 360, 130, currency)
            text(page, RIGHT, 110, "Référence" if fr else "Folio", 10, MUTED, right=True)
            text(page, RIGHT, 130, f"F-26-{LAYOUTS.index(layout) + 1}0{variant}", right=True)

            if layout == "multipage" and number == 1:
                quote["bbox"] = amount_row(page, 175, quote["label"], quote["amount"])
                item_table(page, 246, items[:11], language)
                text(page, LEFT, 670, "Suite page 2" if fr else "Continúa en la página 2", 10, MUTED)
            else:
                if layout != "ledger":
                    item_table(page, 175, items[-5:], language)
                if layout == "summary":
                    quote["bbox"] = amount_row(page, 410, quote["label"], quote["amount"])
                top = 175 if layout == "ledger" else 490
                for i, (label, cents) in enumerate(totals):
                    target = label == labels[-1]
                    box = amount_row(page, top + 37 * i, label, money(cents, language), highlight=target)
                    if target:
                        cell, bbox = f"B{i + 1}", box
                if layout == "ledger":
                    item_table(page, 408, items, language)
                    quote["bbox"] = amount_row(page, 660, quote["label"], quote["amount"])

            page.draw_line((LEFT, 773), (RIGHT, 773), color=RULE)
            footer = "Document fictif sans valeur fiscale" if fr else "Documento ficticio sin valor fiscal"
            text(page, LEFT, 798, footer, 9, MUTED)
            text(page, RIGHT, 798, f"{number} / {pages}", 9, MUTED, right=True)
        document.save(folder / f"{case}.pdf", deflate=True, garbage=4, no_new_id=True)
    return {
        "id": case, "file": f"{case}.pdf", "language": language, "layout": layout,
        "condition": condition, "variant": variant, "currency": currency,
        "amount": money(due, language), "amount_minor": due, "label": labels[-1],
        "page": pages, "cell": cell, "bbox": bbox, "quote": quote,
    }


def generate(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    cases = product(LANGUAGES, LAYOUTS, CONDITIONS, range(1, 5))
    records = [invoice(folder, *case) for case in cases]
    data = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    (folder / "manifest.json").write_bytes(data.encode("utf-8"))
    return records


if __name__ == "__main__":
    generate(Path(__file__).with_name("corpus"))

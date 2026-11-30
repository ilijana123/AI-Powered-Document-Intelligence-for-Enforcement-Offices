"""Render a document's template text to a PDF with a real text layer (the 'clean' tier)."""
from __future__ import annotations

import io
import os
from functools import lru_cache

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from .templates import render_text

_REGULAR = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "C:/Windows/Fonts/arial.ttf"]
_BOLD = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
         "C:/Windows/Fonts/arialbd.ttf"]


def find_font(bold: bool = False) -> str:
    """A TrueType font with Cyrillic coverage. Override with ENFORCEDOCS_FONT / ENFORCEDOCS_FONT_BOLD."""
    env = os.environ.get("ENFORCEDOCS_FONT_BOLD" if bold else "ENFORCEDOCS_FONT")
    for p in ([env] if env else []) + (_BOLD if bold else _REGULAR):
        if p and os.path.exists(p):
            return p
    raise FileNotFoundError("No Cyrillic-capable TTF found; set ENFORCEDOCS_FONT (and ENFORCEDOCS_FONT_BOLD).")


@lru_cache(maxsize=1)
def _register() -> None:
    pdfmetrics.registerFont(TTFont("Body", find_font()))
    pdfmetrics.registerFont(TTFont("Body-Bold", find_font(bold=True)))


def render_pdf(doc_type: str, data: dict) -> bytes:
    _register()
    st = {"body": ParagraphStyle("body", fontName="Body", fontSize=10.5, leading=14),
          "title": ParagraphStyle("title", fontName="Body-Bold", fontSize=15, leading=19, alignment=1, spaceAfter=8),
          "h": ParagraphStyle("h", fontName="Body-Bold", fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=3),
          "key": ParagraphStyle("key", fontName="Body-Bold", fontSize=10, leading=13),
          "bold": ParagraphStyle("bold", fontName="Body-Bold", fontSize=10.5, leading=14),
          "right": ParagraphStyle("right", fontName="Body", fontSize=10.5, leading=14, alignment=2),
          "justify": ParagraphStyle("justify", fontName="Body", fontSize=10.5, leading=14, alignment=4, spaceBefore=3)}
    story = []
    rows: list = []

    def flush():
        nonlocal rows
        if rows:
            t = Table(rows, colWidths=[58 * mm, 112 * mm])
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, "#999999"),
                                   ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
            story.append(t)
            rows = []

    for line in render_text(doc_type, data).splitlines():
        if not line.strip():
            continue
        if line.startswith("@ "):
            label, _, value = line[2:].partition(" | ")
            rows.append([Paragraph(escape(label), st["key"]), Paragraph(escape(value), st["body"])])
            continue
        flush()
        if line.startswith("# "):
            story.append(Paragraph(escape(line[2:]), st["title"]))
        elif line.startswith("* "):
            story.append(Paragraph(escape(line[2:]), st["bold"]))
        elif line.startswith("^ "):
            story.append(Paragraph(escape(line[2:]), st["right"]))
        elif line.startswith("## "):
            story.append(Paragraph(escape(line[3:]), st["h"]))
        elif line.startswith("- "):
            story.append(Paragraph("&bull; " + escape(line[2:]), st["body"]))
        elif line.strip() == "---":
            story.append(Spacer(1, 10 * mm))
        elif line.startswith("!sign"):
            story.append(Paragraph("Извршител / потпис: ________________________", st["body"]))
            story.append(Paragraph(escape(line[5:].strip()), st["body"]))
        else:
            story.append(Paragraph(escape(line), st["justify"] if len(line) > 80 else st["body"]))
    flush()
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm, bottomMargin=20 * mm,
                      invariant=1, title=doc_type).build(story)  # invariant=1: byte-identical output for identical input
    return buf.getvalue()

"""Deterministic synthetic research-paper PDF used for paper-ingestion and evidence tests.

The paper is written for QuantCompile, describes no real study and reports no results. Each page's
content is declared explicitly (no automatic pagination) so that every anchored statement has a
known PDF page index and printed page label. Rendering uses reportlab's invariant mode, the
standard (non-embedded) PDF fonts and uncompressed content streams, so the bytes do not depend on
the clock or on the platform's zlib build.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

GENERATOR_NAME: Final = "quantcompile_fixtures.paper"
GENERATOR_VERSION: Final = 1
MANIFEST_VERSION: Final = 1

Style = Literal[
    "title", "subtitle", "byline", "notice", "heading", "subheading", "body", "equation"
]


@dataclass(frozen=True, slots=True)
class _Font:
    name: str
    size: float
    space_before: float
    indent: float = 0.0


_FONTS: Final[dict[str, _Font]] = {
    "title": _Font("Helvetica-Bold", 17, 0),
    "subtitle": _Font("Helvetica", 12, 6),
    "byline": _Font("Helvetica", 10, 10),
    "notice": _Font("Helvetica-Oblique", 9.5, 14),
    "heading": _Font("Helvetica-Bold", 12, 18),
    "subheading": _Font("Helvetica-Bold", 10.5, 12),
    "body": _Font("Helvetica", 10.5, 8),
    "equation": _Font("Courier", 10.5, 8, indent=24),
}
_PAGE_WIDTH, _PAGE_HEIGHT = A4
_MARGIN: Final = 72.0
_TOP: Final = _PAGE_HEIGHT - 84.0
_BOTTOM: Final = 72.0
_LEADING: Final = 1.35


@dataclass(frozen=True, slots=True)
class Block:
    style: Style
    text: str
    anchor: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SyntheticPaper:
    """A synthetic paper whose content is declared page by page."""

    name: str
    paper_id: str
    title: str
    author: str
    subject: str
    header: str
    first_page_label: int
    pages: tuple[tuple[Block, ...], ...]

    @property
    def pdf_filename(self) -> str:
        return f"{self.name}.pdf"

    @property
    def manifest_filename(self) -> str:
        return f"{self.name}.manifest.json"

    def page_label(self, page_number: int) -> str:
        return str(self.first_page_label + page_number - 1)


@dataclass(frozen=True, slots=True)
class RenderedPaper:
    pdf: bytes
    manifest: bytes


def _draw_page(
    canvas: Canvas, paper: SyntheticPaper, page_number: int, blocks: Sequence[Block]
) -> None:
    canvas.setFont("Helvetica-Oblique", 8)
    canvas.drawString(_MARGIN, _PAGE_HEIGHT - 48, paper.header)
    canvas.setFont("Helvetica", 9)
    canvas.drawCentredString(_PAGE_WIDTH / 2, 40, paper.page_label(page_number))

    y = _TOP
    for index, block in enumerate(blocks):
        font = _FONTS[block.style]
        if index:
            y -= font.space_before
        width = _PAGE_WIDTH - 2 * _MARGIN - font.indent
        if block.style == "equation":
            if stringWidth(block.text, font.name, font.size) > width:
                raise ValueError(f"equation is wider than the text block: {block.text!r}")
            lines = [block.text]
        else:
            lines = simpleSplit(block.text, font.name, font.size, width)
        for line in lines:
            y -= font.size * _LEADING
            if y < _BOTTOM:
                raise ValueError(f"content overflows page {page_number} of {paper.name}")
            canvas.setFont(font.name, font.size)
            canvas.drawString(_MARGIN + font.indent, y, line)


def render_paper_pdf(paper: SyntheticPaper) -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=0)
    canvas.setTitle(paper.title)
    canvas.setAuthor(paper.author)
    canvas.setSubject(paper.subject)
    canvas.setCreator(f"{GENERATOR_NAME} {GENERATOR_VERSION}")
    canvas.addPageLabel(0, style="ARABIC", start=paper.first_page_label)
    for page_number, blocks in enumerate(paper.pages, start=1):
        _draw_page(canvas, paper, page_number, blocks)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def anchors(paper: SyntheticPaper) -> list[dict[str, Any]]:
    """Return every anchored statement with the page on which it is printed."""
    return [
        {
            "id": block.anchor,
            "page": page_number,
            "page_label": paper.page_label(page_number),
            "text": block.text,
        }
        for page_number, blocks in enumerate(paper.pages, start=1)
        for block in blocks
        if block.anchor is not None
    ]


def render_paper(paper: SyntheticPaper) -> RenderedPaper:
    pdf = render_paper_pdf(paper)
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "paper_id": paper.paper_id,
        "title": paper.title,
        "synthetic": True,
        "provenance": (
            "Written for QuantCompile fixtures; not a real study and contains no results."
        ),
        "license": "MIT (QuantCompile repository license)",
        "file": paper.pdf_filename,
        "bytes": len(pdf),
        "sha256": hashlib.sha256(pdf).hexdigest(),
        "pages": len(paper.pages),
        "page_labels": [paper.page_label(n) for n in range(1, len(paper.pages) + 1)],
        "fonts": "PDF standard 14 fonts (not embedded)",
        "generator": {
            "name": GENERATOR_NAME,
            "version": GENERATOR_VERSION,
            "renderer": "reportlab",
            "renderer_version": reportlab.Version,
        },
        "anchors": anchors(paper),
    }
    return RenderedPaper(pdf=pdf, manifest=(json.dumps(manifest, indent=2) + "\n").encode("utf-8"))

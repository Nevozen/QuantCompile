from __future__ import annotations

import io
import json
import secrets
from collections.abc import Callable
from typing import Any

import pypdf
import pytest
from reportlab.pdfgen.canvas import Canvas

from quantcompile_fixtures.catalog import SMA_CROSSOVER_PAPER
from quantcompile_fixtures.paths import PAPERS_DIR
from quantcompile_spikes.paper_extraction import (
    NO_TEXT_LAYER,
    ExtractionLimits,
    ExtractionResult,
    PdfExtractionError,
    extract_with_pdfplumber,
    extract_with_pypdf,
)

Extractor = Callable[[bytes, ExtractionLimits], ExtractionResult]
EXTRACTORS = pytest.mark.parametrize(
    "extract", [extract_with_pypdf, extract_with_pdfplumber], ids=["pypdf", "pdfplumber"]
)
PAPER_BYTES = (PAPERS_DIR / SMA_CROSSOVER_PAPER.pdf_filename).read_bytes()
MANIFEST: dict[str, Any] = json.loads(
    (PAPERS_DIR / SMA_CROSSOVER_PAPER.manifest_filename).read_text(encoding="utf-8")
)
LIMITS = ExtractionLimits()


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _textless_pdf() -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, invariant=1, pageCompression=0)
    canvas.rect(72, 600, 200, 100, fill=1)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _encrypted_pdf() -> bytes:
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(PAPER_BYTES))
    writer.encrypt(user_password=secrets.token_hex(8), algorithm="AES-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@EXTRACTORS
def test_fixture_pages_carry_index_label_and_hash(extract: Extractor) -> None:
    result = extract(PAPER_BYTES, LIMITS)
    assert result.sha256 == MANIFEST["sha256"]
    assert [page.number for page in result.pages] == [1, 2, 3]
    assert [page.label for page in result.pages] == MANIFEST["page_labels"] == ["12", "13", "14"]
    assert all(page.warnings == () for page in result.pages)
    assert not result.needs_ocr


@EXTRACTORS
def test_every_anchor_is_found_on_its_declared_page_only(extract: Extractor) -> None:
    pages = {page.number: _normalize(page.text) for page in extract(PAPER_BYTES, LIMITS).pages}
    for anchor in MANIFEST["anchors"]:
        expected = _normalize(anchor["text"])
        found_on = [number for number, text in pages.items() if expected in text]
        assert found_on == [anchor["page"]], anchor["id"]


@EXTRACTORS
def test_page_text_includes_running_header_and_printed_page_number(extract: Extractor) -> None:
    for page in extract(PAPER_BYTES, LIMITS).pages:
        assert SMA_CROSSOVER_PAPER.header in page.text
        assert page.label is not None
        assert page.label in page.text.split()


@EXTRACTORS
def test_extraction_is_deterministic(extract: Extractor) -> None:
    assert extract(PAPER_BYTES, LIMITS) == extract(PAPER_BYTES, LIMITS)


@EXTRACTORS
def test_page_without_text_layer_is_flagged_for_ocr(extract: Extractor) -> None:
    result = extract(_textless_pdf(), LIMITS)
    assert result.needs_ocr
    assert [page.warnings for page in result.pages] == [(NO_TEXT_LAYER,)]
    assert [page.label for page in result.pages] == [None]


@EXTRACTORS
@pytest.mark.parametrize(
    ("payload", "limits", "code"),
    [
        pytest.param(b"hello", LIMITS, "not_a_pdf", id="not-a-pdf"),
        pytest.param(PAPER_BYTES[: len(PAPER_BYTES) // 2], LIMITS, "corrupt_pdf", id="truncated"),
        pytest.param(b"%PDF-1.4\n" + b"\x00garbage" * 50, LIMITS, "corrupt_pdf", id="garbage"),
        pytest.param(PAPER_BYTES, ExtractionLimits(max_bytes=1_000), "too_large", id="too-large"),
        pytest.param(PAPER_BYTES, ExtractionLimits(max_pages=2), "too_many_pages", id="too-many"),
    ],
)
def test_unusable_input_raises_a_stable_error_code(
    extract: Extractor, payload: bytes, limits: ExtractionLimits, code: str
) -> None:
    with pytest.raises(PdfExtractionError) as raised:
        extract(payload, limits)
    assert raised.value.code == code


@EXTRACTORS
def test_encrypted_pdf_is_rejected(extract: Extractor) -> None:
    with pytest.raises(PdfExtractionError) as raised:
        extract(_encrypted_pdf(), LIMITS)
    assert raised.value.code == "encrypted_pdf"

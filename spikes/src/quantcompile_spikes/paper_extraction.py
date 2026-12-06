"""S0-A spike: page-level PDF text extraction with pypdf and with pdfplumber.

Both extractors receive the PDF bytes, enforce size and page limits, and return per-page text with
the 1-based PDF page index, the printed page label when the document defines ``/PageLabels``, and
warnings. Failures map to stable error codes so callers can show actionable messages. Running the
parser in a separate, time-limited process is out of scope for this spike.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from itertools import islice
from typing import Final, Literal

import pdfplumber
import pypdf
from pdfminer.pdfdocument import PDFEncryptionError, PDFNoPageLabels, PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException
from pypdf.errors import FileNotDecryptedError, PdfReadError

ErrorCode = Literal["not_a_pdf", "too_large", "too_many_pages", "encrypted_pdf", "corrupt_pdf"]
NO_TEXT_LAYER: Final = "no_text_layer"
_HEADER_WINDOW: Final = 1024


@dataclass(frozen=True, slots=True)
class ExtractionLimits:
    max_bytes: int = 50 * 1024 * 1024
    max_pages: int = 1_000


DEFAULT_LIMITS: Final = ExtractionLimits()


class PdfExtractionError(Exception):
    """A PDF that cannot be extracted, with a stable machine-readable ``code``."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: ErrorCode = code


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    number: int
    label: str | None
    text: str
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    extractor: str
    sha256: str
    pages: tuple[ExtractedPage, ...]

    @property
    def needs_ocr(self) -> bool:
        """True when no page has a text layer, as for scanned or image-only documents."""
        return all(NO_TEXT_LAYER in page.warnings for page in self.pages)


def _preflight(data: bytes, limits: ExtractionLimits) -> str:
    if len(data) > limits.max_bytes:
        raise PdfExtractionError(
            "too_large", f"the PDF is {len(data)} bytes; the limit is {limits.max_bytes} bytes"
        )
    if b"%PDF-" not in data[:_HEADER_WINDOW]:
        raise PdfExtractionError("not_a_pdf", "the file has no PDF header")
    return hashlib.sha256(data).hexdigest()


def _check_page_count(count: int, limits: ExtractionLimits) -> None:
    if count > limits.max_pages:
        raise PdfExtractionError(
            "too_many_pages", f"the PDF has {count} pages; the limit is {limits.max_pages}"
        )


def _page(number: int, label: str | None, text: str) -> ExtractedPage:
    warnings = () if text.strip() else (NO_TEXT_LAYER,)
    return ExtractedPage(number=number, label=label, text=text, warnings=warnings)


def extract_with_pypdf(data: bytes, limits: ExtractionLimits = DEFAULT_LIMITS) -> ExtractionResult:
    digest = _preflight(data, limits)
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PdfExtractionError("encrypted_pdf", "encrypted PDFs are not supported")
        count = len(reader.pages)
        _check_page_count(count, limits)
        has_labels = "/PageLabels" in reader.root_object
        labels: list[str | None] = list(reader.page_labels) if has_labels else [None] * count
        pages = tuple(
            _page(index + 1, labels[index], reader.pages[index].extract_text())
            for index in range(count)
        )
    except FileNotDecryptedError as exc:
        raise PdfExtractionError("encrypted_pdf", "encrypted PDFs are not supported") from exc
    except PdfReadError as exc:
        raise PdfExtractionError("corrupt_pdf", f"the PDF could not be parsed: {exc}") from exc
    return ExtractionResult(extractor=f"pypdf {pypdf.__version__}", sha256=digest, pages=pages)


def extract_with_pdfplumber(
    data: bytes, limits: ExtractionLimits = DEFAULT_LIMITS
) -> ExtractionResult:
    digest = _preflight(data, limits)
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            count = len(pdf.pages)
            _check_page_count(count, limits)
            labels: list[str | None]
            try:
                labels = list(islice(pdf.doc.get_page_labels(), count))
            except PDFNoPageLabels:
                labels = [None] * count
            pages = tuple(
                _page(index + 1, labels[index], page.extract_text())
                for index, page in enumerate(pdf.pages)
            )
    except PdfminerException as exc:
        cause = exc.args[0] if exc.args else exc
        if isinstance(cause, PDFPasswordIncorrect | PDFEncryptionError):
            raise PdfExtractionError("encrypted_pdf", "encrypted PDFs are not supported") from exc
        raise PdfExtractionError("corrupt_pdf", f"the PDF could not be parsed: {cause}") from exc
    return ExtractionResult(
        extractor=f"pdfplumber {pdfplumber.__version__}", sha256=digest, pages=pages
    )

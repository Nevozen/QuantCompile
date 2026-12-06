"""Page-level PDF text extraction with pypdf (ADR-0002).

The input is untrusted. Size, header and page-count limits are checked before and during parsing,
and parser failures map to stable error codes. Call this only inside the limited extraction
worker process (:mod:`quantcompile.papers.worker`), never in the API process.
"""

from __future__ import annotations

import hashlib
import io
import unicodedata
from dataclasses import dataclass
from typing import Final, Literal

import pypdf
from pypdf.errors import FileNotDecryptedError, PdfReadError

ErrorCode = Literal["not_a_pdf", "too_large", "too_many_pages", "encrypted_pdf", "corrupt_pdf"]
NO_TEXT_LAYER: Final = "no_text_layer"
HEADER_WINDOW: Final = 1024
MAX_TITLE_LENGTH: Final = 500


@dataclass(frozen=True, slots=True)
class ExtractionLimits:
    max_bytes: int = 50 * 1024 * 1024
    max_pages: int = 1_000


class PdfExtractionError(Exception):
    """A PDF that cannot be extracted, with a stable machine-readable ``code``."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.message = message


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
    title: str | None
    pages: tuple[ExtractedPage, ...]

    @property
    def needs_ocr(self) -> bool:
        """True when no page has a text layer, as for scanned or image-only documents."""
        return all(NO_TEXT_LAYER in page.warnings for page in self.pages)


def has_pdf_header(data: bytes) -> bool:
    return b"%PDF-" in data[:HEADER_WINDOW]


def clean_text(text: str) -> str:
    """Drop NUL and other control characters that PDFs sometimes contain, keeping line breaks."""
    return "".join(
        char for char in text if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cs"}
    )


def _clean_title(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    title = " ".join(clean_text(value).split())[:MAX_TITLE_LENGTH]
    return title or None


def _page(number: int, label: str | None, text: str) -> ExtractedPage:
    cleaned = clean_text(text)
    warnings = () if cleaned.strip() else (NO_TEXT_LAYER,)
    return ExtractedPage(number=number, label=label, text=cleaned, warnings=warnings)


def extract_pdf(data: bytes, limits: ExtractionLimits) -> ExtractionResult:
    if len(data) > limits.max_bytes:
        raise PdfExtractionError(
            "too_large", f"the PDF is {len(data)} bytes; the limit is {limits.max_bytes} bytes"
        )
    if not has_pdf_header(data):
        raise PdfExtractionError("not_a_pdf", "the file has no PDF header")
    digest = hashlib.sha256(data).hexdigest()
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PdfExtractionError("encrypted_pdf", "encrypted PDFs are not supported")
        count = len(reader.pages)
        if count > limits.max_pages:
            raise PdfExtractionError(
                "too_many_pages", f"the PDF has {count} pages; the limit is {limits.max_pages}"
            )
        if count == 0:
            raise PdfExtractionError("corrupt_pdf", "the PDF has no pages")
        # pypdf reports default labels when the catalog has none; only trust real /PageLabels.
        has_labels = "/PageLabels" in reader.root_object
        labels: list[str | None] = list(reader.page_labels) if has_labels else [None] * count
        pages = tuple(
            _page(index + 1, labels[index], reader.pages[index].extract_text())
            for index in range(count)
        )
        title = _clean_title(reader.metadata.title if reader.metadata else None)
    except FileNotDecryptedError as exc:
        raise PdfExtractionError("encrypted_pdf", "encrypted PDFs are not supported") from exc
    except PdfReadError as exc:
        raise PdfExtractionError("corrupt_pdf", f"the PDF could not be parsed: {exc}") from exc
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise PdfExtractionError("corrupt_pdf", "the PDF structure is invalid") from exc
    return ExtractionResult(
        extractor=f"pypdf {pypdf.__version__}", sha256=digest, title=title, pages=pages
    )

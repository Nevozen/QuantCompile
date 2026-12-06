"""Extraction worker: ``python -I -m quantcompile.papers.worker``.

Runs in its own process. It limits its own memory and child processes before it reads the PDF,
extracts page text and writes one JSON document to ``--output``. Exit status 0 means success,
2 means a PDF the extractor rejected (the output names the error code), and anything else is a
crash. The parent enforces the wall-clock timeout and treats the output as untrusted.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from quantcompile.papers.extraction import ExtractionLimits, PdfExtractionError, extract_pdf
from quantcompile.papers.limits import limit_current_process
from quantcompile.storage.artifacts import atomic_write

REJECTED: Final = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quantcompile.papers.worker")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--max-bytes", type=int, required=True)
    parser.add_argument("--max-pages", type=int, required=True)
    parser.add_argument("--memory-bytes", type=int, required=True)
    return parser


def _write(path: Path, payload: dict[str, Any]) -> None:
    atomic_write(path, [json.dumps(payload, ensure_ascii=False).encode("utf-8")])


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    limit_current_process(args.memory_bytes)
    limits = ExtractionLimits(max_bytes=args.max_bytes, max_pages=args.max_pages)
    try:
        with args.input.open("rb") as stream:
            data = stream.read(limits.max_bytes + 1)
        result = extract_pdf(data, limits)
        if result.sha256 != args.sha256:
            raise PdfExtractionError("corrupt_pdf", "the stored PDF no longer matches its hash")
    except PdfExtractionError as exc:
        _write(args.output, {"ok": False, "error": {"code": exc.code, "message": exc.message}})
        return REJECTED
    _write(
        args.output,
        {
            "ok": True,
            "extractor": result.extractor,
            "sha256": result.sha256,
            "title": result.title,
            "needs_ocr": result.needs_ocr,
            "pages": [
                {
                    "number": page.number,
                    "label": page.label,
                    "text": page.text,
                    "warnings": list(page.warnings),
                }
                for page in result.pages
            ],
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

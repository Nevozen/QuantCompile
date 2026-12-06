from __future__ import annotations

import io
import json
import sys
import threading
import time
from pathlib import Path

import pytest
from pypdf import PdfWriter

from quantcompile.papers.extraction import (
    ExtractionLimits,
    PdfExtractionError,
    clean_text,
    extract_pdf,
)
from quantcompile.papers.runner import python_module_command, run_worker
from quantcompile_fixtures.catalog import SMA_CROSSOVER_PAPER
from quantcompile_fixtures.paths import PAPERS_DIR

FIXTURE_PDF = PAPERS_DIR / SMA_CROSSOVER_PAPER.pdf_filename
MANIFEST = json.loads((PAPERS_DIR / "synthetic-sma-crossover.manifest.json").read_text("utf-8"))
LIMITS = ExtractionLimits()


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _blank_pdf(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _encrypted_pdf() -> bytes:
    writer = PdfWriter(clone_from=io.BytesIO(FIXTURE_PDF.read_bytes()))
    writer.encrypt(user_password="secret", algorithm="AES-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_fixture_paper_keeps_pages_labels_and_anchored_text() -> None:
    result = extract_pdf(FIXTURE_PDF.read_bytes(), LIMITS)
    assert result.sha256 == MANIFEST["sha256"]
    assert [page.number for page in result.pages] == [1, 2, 3]
    assert [page.label for page in result.pages] == MANIFEST["page_labels"]
    assert result.title == MANIFEST["title"]
    assert not result.needs_ocr
    for anchor in MANIFEST["anchors"]:
        pages = [p.number for p in result.pages if _normalize(anchor["text"]) in _normalize(p.text)]
        assert pages == [anchor["page"]], anchor["id"]


def test_pdf_without_page_labels_reports_none() -> None:
    result = extract_pdf(_blank_pdf(2), LIMITS)
    assert [page.label for page in result.pages] == [None, None]


def test_pages_without_text_layer_need_ocr() -> None:
    result = extract_pdf(_blank_pdf(2), LIMITS)
    assert result.needs_ocr
    assert all(page.warnings == ("no_text_layer",) for page in result.pages)


@pytest.mark.parametrize(
    ("data", "limits", "code"),
    [
        pytest.param(b"hello", LIMITS, "not_a_pdf", id="not-a-pdf"),
        pytest.param(b"%PDF-1.7\n" + b"x" * 64, ExtractionLimits(max_bytes=32), "too_large"),
        pytest.param(_blank_pdf(3), ExtractionLimits(max_pages=2), "too_many_pages"),
        pytest.param(_encrypted_pdf(), LIMITS, "encrypted_pdf", id="encrypted"),
        pytest.param(FIXTURE_PDF.read_bytes()[:2000], LIMITS, "corrupt_pdf", id="truncated"),
        pytest.param(b"%PDF-1.7\n" + bytes(range(256)) * 8, LIMITS, "corrupt_pdf", id="garbage"),
    ],
)
def test_unusable_pdfs_fail_with_stable_codes(
    data: bytes, limits: ExtractionLimits, code: str
) -> None:
    with pytest.raises(PdfExtractionError) as caught:
        extract_pdf(data, limits)
    assert caught.value.code == code


def test_control_characters_are_removed_but_line_breaks_kept() -> None:
    assert clean_text("a\x00b\x07c\nd\te") == "abc\nd\te"


def _run_worker(tmp_path: Path, pdf: Path, sha256: str) -> tuple[int | None, dict[str, object]]:
    output = tmp_path / "out.json"
    outcome = run_worker(
        python_module_command(
            "quantcompile.papers.worker",
            "--input",
            str(pdf),
            "--output",
            str(output),
            "--sha256",
            sha256,
            "--max-bytes",
            str(LIMITS.max_bytes),
            "--max-pages",
            str(LIMITS.max_pages),
            "--memory-bytes",
            str(512 * 1024 * 1024),
        ),
        timeout=60,
        cancel_event=threading.Event(),
        cwd=tmp_path,
    )
    payload = json.loads(output.read_text("utf-8")) if output.exists() else {}
    return outcome.returncode, payload


def test_worker_process_extracts_the_fixture(tmp_path: Path) -> None:
    returncode, payload = _run_worker(tmp_path, FIXTURE_PDF, MANIFEST["sha256"])
    assert returncode == 0
    assert payload["ok"] is True
    pages = payload["pages"]
    assert isinstance(pages, list)
    assert [page["label"] for page in pages] == ["12", "13", "14"]


def test_worker_rejects_a_blob_that_does_not_match_its_hash(tmp_path: Path) -> None:
    returncode, payload = _run_worker(tmp_path, FIXTURE_PDF, "0" * 64)
    assert returncode == 2
    assert payload["error"] == {
        "code": "corrupt_pdf",
        "message": "the stored PDF no longer matches its hash",
    }


def test_runner_kills_a_worker_that_exceeds_the_timeout(tmp_path: Path) -> None:
    started = time.monotonic()
    outcome = run_worker(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        timeout=0.5,
        cancel_event=threading.Event(),
        cwd=tmp_path,
    )
    assert outcome.timed_out
    assert not outcome.cancelled
    assert time.monotonic() - started < 30


def test_runner_stops_a_worker_when_cancelled(tmp_path: Path) -> None:
    event = threading.Event()
    threading.Timer(0.3, event.set).start()
    outcome = run_worker(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        timeout=60,
        cancel_event=event,
        cwd=tmp_path,
    )
    assert outcome.cancelled
    assert not outcome.timed_out


def test_runner_does_not_pass_secrets_in_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret")
    output = tmp_path / "env.json"
    script = f"import json, os; open({str(output)!r}, 'w').write(json.dumps(dict(os.environ)))"
    outcome = run_worker(
        [sys.executable, "-c", script], timeout=30, cancel_event=threading.Event(), cwd=tmp_path
    )
    assert outcome.returncode == 0
    assert "OPENAI_API_KEY" not in json.loads(output.read_text("utf-8"))


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS does not enforce RLIMIT_AS")
def test_memory_limit_stops_runaway_allocation(tmp_path: Path) -> None:
    script = (
        "from quantcompile.papers.limits import limit_current_process\n"
        "limit_current_process(256 * 1024 * 1024)\n"
        "data = bytearray(1024 * 1024 * 1024)\n"
    )
    outcome = run_worker(
        [sys.executable, "-c", script], timeout=60, cancel_event=threading.Event(), cwd=tmp_path
    )
    assert outcome.returncode != 0
    assert "MemoryError" in outcome.stderr_tail


@pytest.mark.skipif(sys.platform == "darwin", reason="not enforced on macOS")
def test_limited_process_cannot_start_children(tmp_path: Path) -> None:
    script = (
        "import subprocess, sys\n"
        "from quantcompile.papers.limits import limit_current_process\n"
        "limit_current_process(512 * 1024 * 1024)\n"
        "subprocess.run([sys.executable, '-c', 'pass'], check=True)\n"
    )
    outcome = run_worker(
        [sys.executable, "-c", script], timeout=60, cancel_event=threading.Event(), cwd=tmp_path
    )
    assert outcome.returncode != 0

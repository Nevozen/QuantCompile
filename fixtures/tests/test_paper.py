from __future__ import annotations

import hashlib
import json
from dataclasses import replace

import pytest

from quantcompile_fixtures.catalog import SMA_CROSSOVER_PAPER
from quantcompile_fixtures.paper import Block, anchors, render_paper, render_paper_pdf
from quantcompile_fixtures.paths import PAPERS_DIR

COMMITTED_PDF = PAPERS_DIR / SMA_CROSSOVER_PAPER.pdf_filename
COMMITTED_MANIFEST = PAPERS_DIR / SMA_CROSSOVER_PAPER.manifest_filename


def test_rendering_is_deterministic() -> None:
    assert render_paper(SMA_CROSSOVER_PAPER) == render_paper(SMA_CROSSOVER_PAPER)


def test_committed_pdf_matches_its_manifest() -> None:
    pdf = COMMITTED_PDF.read_bytes()
    manifest = json.loads(COMMITTED_MANIFEST.read_text(encoding="utf-8"))
    assert pdf.startswith(b"%PDF-")
    assert manifest["sha256"] == hashlib.sha256(pdf).hexdigest()
    assert manifest["bytes"] == len(pdf)
    assert manifest["pages"] == len(SMA_CROSSOVER_PAPER.pages) == 3
    assert manifest["page_labels"] == ["12", "13", "14"]
    assert manifest["synthetic"] is True


def test_pdf_declares_page_labels_and_no_clock_dependent_date() -> None:
    pdf = render_paper_pdf(SMA_CROSSOVER_PAPER)
    assert b"/PageLabels" in pdf
    assert b"/CreationDate (D:20000101000000" in pdf


def test_anchor_ids_are_unique_and_point_at_their_pages() -> None:
    found = anchors(SMA_CROSSOVER_PAPER)
    ids = [anchor["id"] for anchor in found]
    assert len(ids) == len(set(ids))
    pages = {anchor["id"]: anchor["page"] for anchor in found}
    assert pages["sma_definition"] == pages["windows"] == pages["entry_rule"] == 2
    assert pages["protocol"] == pages["unspecified"] == 3


def test_overflowing_page_is_rejected() -> None:
    crowded = replace(SMA_CROSSOVER_PAPER, pages=((Block("body", "word " * 2_000),),))
    with pytest.raises(ValueError, match="overflows page 1"):
        render_paper_pdf(crowded)


def test_equation_wider_than_the_text_block_is_rejected() -> None:
    wide = replace(SMA_CROSSOVER_PAPER, pages=((Block("equation", "x" * 200),),))
    with pytest.raises(ValueError, match="wider than the text block"):
        render_paper_pdf(wide)

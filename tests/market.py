"""Opt-in offline browser check with a local text PDF and a long one-minute Parquet."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from offline import CLI, application, approve, button, environment, follow
from playwright.sync_api import Page, expect, sync_playwright


def paper(page: Page, pdf: Path) -> None:
    button(page, "New project")
    page.get_by_label("Name", exact=True).fill("Local paper check")
    button(page, "Create project")
    follow(page, "Papers")
    start = time.perf_counter()
    page.get_by_label("PDF file").set_input_files(pdf)
    with page.expect_response("**/pages", timeout=150_000) as loaded:
        page.get_by_text("Text extracted", exact=True).click(timeout=140_000)
    pages = loaded.value.json()["items"]
    characters = sum(item["characters"] for item in pages)
    assert characters > 0
    picker = page.get_by_role("navigation", name="Pages").get_by_role("button")
    expect(picker).to_have_count(len(pages))
    selected = max(pages, key=lambda p: p["characters"])
    number = selected["number"]
    if number != 1:
        with page.expect_response(f"**/pages/{number}") as loaded_text:
            picker.nth(number - 1).click()
        assert len(loaded_text.value.json()["text"]) == selected["characters"]
    page.get_by_role("heading", name=f"PDF page {number} of {len(pages)}").wait_for()
    text = page.get_by_label("Extracted page text").text_content()
    assert text
    assert len(text) == selected["characters"]
    print(f"PDF: {len(pages)} pages, {characters} characters in {time.perf_counter() - start:.2f}s")
    # Check the actual page without committing a quote or approving a research claim.
    excerpt = " ".join(text.split())[:120]
    page.get_by_role("tab", name="Analysis").click()
    page.get_by_label("Research objective: status").select_option("inferred")
    page.get_by_label("Research objective: text").fill("Local excerpt check only.")
    button(page, "Add evidence for research objective")
    page.get_by_label("Research objective evidence 1: PDF page").fill(str(selected["number"]))
    quote = page.get_by_label("Research objective evidence 1: excerpt")
    quote.fill(f"{excerpt} [deliberately different]")
    button(page, "Save as revision 1")
    page.get_by_text("the excerpt does not appear on PDF page", exact=False).wait_for()
    expect(page.get_by_role("button", name="Approve revision 1")).to_be_disabled()
    quote.fill(excerpt)
    button(page, "Save as revision 2")
    page.get_by_text("Valid, and every excerpt was found on its page.").wait_for()
    follow(page, "Projects")


def market(page: Page, source: Path) -> int:
    # The example's citations refer to its own paper, not to the PDF under test.
    button(page, "Open the example project")
    follow(page, "Datasets")
    button(page, "Import Parquet")
    page.get_by_label("Parquet file").set_input_files(source)
    expect(page.get_by_label("Timeframe", exact=True)).to_have_value("1m")
    for label, value in (
        ("Venue", "test"),
        ("Source", "Local check"),
        ("License notes", "Private"),
    ):
        page.get_by_label(label, exact=True).fill(value)
    start = time.perf_counter()
    with page.expect_response(
        lambda r: r.request.method == "POST" and r.url.endswith("/datasets"), timeout=100_000
    ) as imported:
        button(page, "Import dataset")
    assert imported.value.status == 201, imported.value.status
    detail = imported.value.json()
    version, report = detail["version"], detail["report"]
    rows = int(report["rows"])
    assert rows > 100_000
    page.get_by_text(f"{rows:,} bars", exact=True).wait_for()
    gaps = report["gaps"]
    if gaps:
        missing = sum(item["missing_bars"] for item in gaps)
        page.get_by_text(f"Missing bars: {missing:,} / Gaps: {len(gaps)}").wait_for()
        for gap in gaps[:10]:
            page.get_by_text(f"{gap['first_missing']}: {gap['missing_bars']} missing").wait_for()
    with source.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == version["csv_sha256"]
    print(f"Parquet: {rows} bars in {time.perf_counter() - start:.2f}s; gaps: {report['gaps']}")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1440, "height": 960})
    follow(page, "Specifications")
    page.get_by_role("link", name=re.compile("Synthetic SMA")).click()
    button(page, "Adapt to a dataset")
    page.get_by_label("Dataset version").select_option(version["id"])
    page.get_by_label("Asset class").select_option("crypto_spot")
    button(page, "Apply to draft")
    for assumption in page.get_by_role("checkbox").all():
        assumption.check()
    review_sma(page)
    page.get_by_label("Dataset version").select_option(version["id"])
    button(page, "Review inputs")
    page.get_by_text(f"{rows:,} observed bars", exact=False).wait_for()
    return rows


def review_sma(page: Page) -> None:
    button(page, "Save as revision 2")
    button(page, "Approve revision 2")
    approve(page)
    follow(page, "Review strategy code")
    button(page, "Load SMA example")
    button(page, "Save as v1")
    button(page, "Approve code")
    approve(page)
    follow(page, "Configure backtest")


def inspect(page: Page, rows: int) -> None:
    page.get_by_role("heading", name="Engine metrics").wait_for(timeout=600_000)
    expect(page.get_by_role("slider").first).to_have_attribute("max", str(rows - 1))
    page.get_by_label("Bar index").fill(str(rows // 2))
    button(page, "Inspect bar")
    page.get_by_text(f"Bar {rows // 2} / Cash").wait_for()
    button(page, "Next")
    page.get_by_text("26 to 50 of").wait_for()
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name=re.compile(r"^warnings \(")).click()
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1440, "height": 960})


def cancel_repeat(page: Page) -> None:
    button(page, "Review for another run")
    button(page, "Review inputs")
    approve(page)
    page.get_by_text(re.compile(r"^Computed .+ of .+ bars$")).wait_for(timeout=90_000)
    button(page, "Cancel run")
    page.get_by_role("heading", name="cancelled").wait_for()
    assert not page.get_by_role("heading", name="Engine metrics").count()


def replay(page: Page, work: Path, source: Path) -> None:
    button(page, "Review for another run")
    button(page, "Last 7 days")
    end = datetime.fromisoformat(page.get_by_label("End (UTC)").input_value())
    split = end - timedelta(days=1)
    page.get_by_label("Validate with a chronological holdout").check()
    page.get_by_label("Holdout starts (UTC)").fill(split.isoformat())
    page.get_by_label("Hypothesis").fill("Test the example after earlier full-window exposure")
    button(page, "Review inputs")
    page.get_by_text("Exploratory only").wait_for()
    approve(page)
    page.get_by_role("heading", name="Engine metrics").wait_for(timeout=120_000)
    page.get_by_text("No paper metric was supplied").wait_for()
    page.get_by_text("Export research package", exact=True).click()
    with page.expect_download() as download:
        button(page, "Download research ZIP")
    package = work / "range.zip"
    download.value.save_as(package)
    with ZipFile(package) as archive:
        assert "research-package/dataset.csv" not in archive.namelist()
        report = json.loads(archive.read("research-package/validation.json"))
        assert not report["comparison"]["comparable"]
        assert [case["scenario"] for case in report["outcomes"]] == [
            "development",
            "holdout",
            "frictionless",
            "stress",
        ]
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    page.get_by_text(digest, exact=True).wait_for()
    result = subprocess.run(  # noqa: S603 - installed verifier; never executes the ZIP
        [*CLI, "verify", str(package), "--sha256", digest, "--replay", "--parquet", str(source)],
        env=environment(work),
        cwd=work,
        capture_output=True,
        text=True,
        timeout=200,
    )
    assert result.returncode == 0, result.stderr
    assert "Portfolio replay matched." in result.stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("parquet", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        work = Path(directory)
        source = args.parquet.resolve()
        browser = playwright.chromium.launch()
        with application(browser, work) as page:
            paper(page, args.pdf.resolve())
            rows = market(page, source)
            paths: list[str] = []
            page.on("request", lambda r: paths.append(urlsplit(r.url).path))
            start = time.perf_counter()
            with page.expect_response("**/overview", timeout=600_000) as view:
                approve(page)
            assert view.value.json()["bars"] == rows
            size = int(view.value.headers["content-length"])
            assert size < 64 * 1024
            print(f"Full history: {time.perf_counter() - start:.2f}s to overview, {size} bytes")
            page.get_by_text("buy", exact=True).first.wait_for()
            assert not any(path.endswith("/ledger") for path in paths)
            inspect(page, rows)
            assert not any(path.endswith("/results") for path in paths)
            cancel_repeat(page)
        with application(browser, work) as page:
            page.get_by_role("link", name=re.compile("Example: synthetic SMA")).click()
            follow(page, "Backtests")
            history = page.get_by_role("navigation", name="Backtest history")
            history.get_by_role("button", name=re.compile("cancelled")).wait_for()
            history.get_by_role("button", name=re.compile("succeeded")).click()
            page.get_by_role("heading", name="Engine metrics").wait_for()
            replay(page, work, source)
        browser.close()
        print("PASS: evidence, inspection, paging, cancellation, restart and holdout replay")


if __name__ == "__main__":
    main()

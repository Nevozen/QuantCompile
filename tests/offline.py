"""Release gate against a non-editable API installation and the production browser bundle."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".quantcompile/release-runtime"
PYTHON = RUNTIME / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
CLI = [str(PYTHON), "-I", "-m", "quantcompile.cli"]
UI = ROOT / "apps/web/dist"
PDF = ROOT / "fixtures/papers/synthetic-sma-crossover.pdf"
CSV = ROOT / "fixtures/datasets/synthetic/syn-usd-1d.csv"
SPEC = ROOT / "fixtures/specifications/synthetic-sma-crossover.spec.json"
REVIEWER = "Offline gate reviewer"


def environment(work: Path) -> dict[str, str]:
    system = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
    return {
        **{k: v for k, v in os.environ.items() if k.upper() in system},
        "HOME": str(work),
        "USERPROFILE": str(work),
        "DOCKER_HOST": "tcp://127.0.0.1:1",
        "QUANTCOMPILE_DATA_DIR": str(work / "unused"),
    }


@contextmanager
def application(
    browser: Browser, work: Path, *, cli: Sequence[str] = CLI, ui: Path = UI
) -> Iterator[Page]:
    command = [
        *cli,
        "serve",
        "--port",
        "0",
        "--no-browser",
        "--ui-dir",
        str(ui),
        "--data-dir",
        str(work / "local study"),
    ]
    errors: list[str] = []
    with subprocess.Popen(  # noqa: S603 - installed interpreter and fixed application entry point
        command,
        cwd=work,
        env=environment(work),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    ) as server:
        try:
            assert server.stderr
            link = next((s[5:].strip() for s in server.stderr if s.startswith("Open ")), "")
            origin = link.split("/#")[0]
            assert urlsplit(origin).hostname == "127.0.0.1"
            assert urlsplit(origin).port, "Rebuild the non-editable package from current sources"
            assert "#token=" in link

            def local_only(route: Route) -> None:
                if route.request.url.startswith(origin + "/"):
                    route.continue_()
                else:
                    errors.append("Unexpected outbound browser request")
                    route.abort()

            with browser.new_context(
                viewport={"width": 1440, "height": 960}, locale="en-US", service_workers="block"
            ) as context:
                context.route("**/*", local_only)
                page = context.new_page()
                page.set_default_timeout(30000)
                page.on("pageerror", lambda _: errors.append("Unexpected browser error"))
                try:
                    page.goto(link)
                except Exception:
                    raise AssertionError("Cannot start the local UI") from None
                page.get_by_role("heading", name="Projects", exact=True).wait_for()
                assert not urlsplit(page.url).fragment
                yield page
                assert not errors, errors
        finally:
            server.terminate()
            server.wait(timeout=15)


def button(page: Page, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).first.click()


def follow(page: Page, name: str) -> None:
    page.get_by_role("link", name=name, exact=True).first.click()


def approve(page: Page) -> None:
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Approved by").fill(REVIEWER)
    dialog.get_by_role("button", name="Approve", exact=True).click()
    dialog.wait_for(state="hidden")


def import_study(page: Page) -> None:
    button(page, "New project")
    page.get_by_label("Name", exact=True).fill("Manual study")
    button(page, "Create project")
    follow(page, "Papers")
    page.locator('input[type="file"]').set_input_files(PDF)
    page.get_by_text("Text extracted", exact=True).click()
    page.get_by_role("button", name="Page 2").click()
    expect(page.get_by_label("Extracted page text")).to_contain_text("SMA(20, t)")
    follow(page, "Datasets")
    button(page, "Import CSV")
    page.get_by_label("CSV file").set_input_files(CSV)
    for label, value in (
        ("Symbol", "SYN/USD"),
        ("Venue", "synthetic"),
        ("Source", "QuantCompile fixture"),
        ("License notes", "MIT"),
    ):
        page.get_by_label(label, exact=True).fill(value)
    button(page, "Import dataset")
    page.get_by_text("731 bars", exact=True).wait_for()
    follow(page, "Specifications")
    button(page, "New specification")
    page.get_by_label("Name", exact=True).fill("SMA crossover")
    button(page, "Create specification")
    editor = page.get_by_label("Specification JSON")
    template = json.loads(editor.input_value())
    spec = json.loads(SPEC.read_bytes())
    assert template["source"]["pdf_sha256"] == spec["source"]["pdf_sha256"]
    spec["source"]["paper_id"] = template["source"]["paper_id"]
    editor.fill(json.dumps(spec))


def propose(page: Page, task: str) -> None:
    follow(page, "Agent review")
    page.get_by_label("Task", exact=True).select_option(value=task)
    button(page, "Start offline task")
    page.get_by_label("Reviewed by").fill(REVIEWER)
    button(page, "Stage draft")
    follow(page, "Review saved draft")


def validate(page: Page, *, assisted: bool) -> None:
    if assisted:
        button(page, "Open the example project")
        propose(page, "analysis")
        page.get_by_text("Revision 1").first.wait_for()
        propose(page, "specification")
    else:
        import_study(page)
    assumptions = page.get_by_role("checkbox")
    expect(assumptions).to_have_count(2)
    assumptions.first.check()
    assumptions.last.check()
    button(page, "Save as revision 2")
    button(page, "Approve revision 2")
    approve(page)
    page.get_by_role("link", name="Review strategy code").wait_for()
    if assisted:
        propose(page, "code")
    else:
        follow(page, "Review strategy code")
        button(page, "Load SMA example")
        button(page, "Save as v1")
    page.get_by_role("button", name="Approve code").wait_for()
    assert not page.get_by_role("link", name="Configure backtest").count()
    button(page, "Approve code")
    approve(page)
    follow(page, "Configure backtest")
    page.get_by_label("Validate with a chronological holdout").check()
    page.get_by_label("Holdout starts (UTC)").fill("2021-01-01T00:00")
    page.get_by_label("Hypothesis").fill("Does the crossover beat buy and hold in 2021?")
    button(page, "Review inputs")
    # The second project imports the same series after a restart. Its test is not fresh.
    page.get_by_text("Exploratory only" if assisted else "No earlier overlapping").wait_for()
    approve(page)
    page.get_by_role("heading", name="Engine metrics").wait_for()
    expect(page.get_by_role("row", name="Holdout")).to_contain_text("25.86%")
    expect(page.get_by_role("row", name="Holdout")).to_contain_text("29.02%")
    page.get_by_text("No paper metric was supplied").wait_for()
    page.set_viewport_size({"width": 390, "height": 844})
    button(page, "Stress")
    page.get_by_role("heading", name="Engine metrics").wait_for()
    expect(page.get_by_role("row", name="Stress")).to_contain_text("25.29%")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")


def export(page: Page, target: Path, *, include: bool) -> str:
    page.get_by_text("Export research package", exact=True).click()
    bars = page.get_by_label("Include all normalized OHLCV bars")
    expect(bars).not_to_be_checked()
    if include:
        bars.check()
        expect(page.get_by_role("button", name="Download research ZIP")).to_be_disabled()
        page.get_by_label("I have permission to redistribute this dataset").check()
    with page.expect_download() as download:
        button(page, "Download research ZIP")
    download.value.save_as(target)
    raw = target.read_bytes()
    assert REVIEWER.encode() not in raw
    assert b"%PDF-" not in raw
    with ZipFile(target) as archive:
        assert ("research-package/dataset.csv" in archive.namelist()) is include
        evidence = json.loads(archive.read("research-package/validation.json"))
        assert len(evidence["outcomes"]) == 4
        assert not evidence["comparison"]["comparable"]
    fingerprint = hashlib.sha256(raw).hexdigest()
    page.get_by_text(fingerprint, exact=True).wait_for()
    return fingerprint


def main() -> None:
    assert PYTHON.is_file(), "Install the release runtime first (docs/release.md)"
    notices = (UI / "third-party-notices.txt").read_text(encoding="utf-8")
    for name in ("react-dom", "Lucide", "Feather", "Tanner Linsley", "Tailwind Labs"):
        assert name in notices
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        work = Path(directory)
        browser = playwright.chromium.launch()
        for assisted in (False, True):
            target = work / "offline study.zip"
            with application(browser, work) as page:
                validate(page, assisted=assisted)
                fingerprint = export(page, target, include=assisted)
                if not assisted:
                    button(page, "Review for another run")
                    button(page, "Review inputs")
                    page.get_by_text("Exploratory only").wait_for()
                    button(page, "Record a rejection instead")
                    button(page, "Reject")
                    page.get_by_role("heading", name="rejected").wait_for()
            result = subprocess.run(  # noqa: S603 - replays only the installed example
                [
                    *CLI,
                    "verify",
                    str(target),
                    "--sha256",
                    fingerprint,
                    "--replay",
                    *([] if assisted else ["--csv", str(CSV)]),
                ],
                env=environment(work),
                cwd=work,
                capture_output=True,
                text=True,
                timeout=200,
            )
            assert result.returncode == 0, result.stderr
            assert "Portfolio replay matched." in result.stdout
            assert not (work / "unused").exists()
            print("PASS:", "fixture proposals" if assisted else "manual import", "to replay")
        with application(browser, work) as page:
            page.get_by_role("link", name="Manual study").click()
            follow(page, "Experiments")
            page.get_by_role("button", name=" as A").first.click()
            page.get_by_role("button", name=" as B").last.click()
            page.get_by_text("At least one attempt").wait_for()
            print("PASS: completed and rejected attempts retained after restart")
        browser.close()


if __name__ == "__main__":
    main()

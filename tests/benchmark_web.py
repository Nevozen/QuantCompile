"""Measure opening a completed 100k-bar run in local production builds, without providers."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
from pathlib import Path

from market import review_sma
from offline import ROOT, application, approve, button, follow
from playwright.sync_api import Browser, Page, sync_playwright


def run_csv(page: Page, source: Path) -> str:
    button(page, "Open the example project")
    follow(page, "Datasets")
    button(page, "Import CSV")
    page.get_by_label("CSV file").set_input_files(source)
    for label, value in (
        ("Symbol", "TEST"),
        ("Venue", "test"),
        ("Source", "Local benchmark"),
        ("License notes", "Private"),
        ("Timestamp", "time"),
    ):
        page.get_by_label(label, exact=True).fill(value)
    page.get_by_label("Timeframe", exact=True).select_option("1m")
    button(page, "Import dataset")
    page.get_by_text("100,000 bars", exact=True).wait_for()
    follow(page, "Specifications")
    page.get_by_role("link", name=re.compile("Synthetic SMA")).click()
    # Use the same editor on both builds, including before the adaptation shortcut.
    editor = page.get_by_label("Specification JSON")
    doc = json.loads(editor.input_value())
    doc["research_mode"] = "adaptation"
    doc["market"].update(asset_class="crypto_spot", symbols=["TEST"], venue="test", timeframe="1m")
    for assumption in doc["assumptions"]:
        assumption["status"] = "approved"
    editor.fill(json.dumps(doc))
    review_sma(page)
    button(page, "Review inputs")
    approve(page)
    page.get_by_role("heading", name="Engine metrics").wait_for(timeout=120_000)
    page.get_by_text("buy", exact=True).first.wait_for()
    details = page.locator("details").filter(has_text="Run manifest and hashes")
    manifest = json.loads(details.locator("pre").text_content() or "")["manifest"]
    assert manifest["bars"] == 100_000
    return str(manifest["results_sha256"])


def measure(browser: Browser, checkout: Path, source: Path) -> str:
    python = (
        checkout / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    )
    cli = (str(python), "-I", "-m", "quantcompile.cli")
    ui = checkout / "apps/web/dist"
    with (
        tempfile.TemporaryDirectory() as directory,
        application(browser, Path(directory), cli=cli, ui=ui) as page,
    ):
        digest = run_csv(page, source)
        cdp = page.context.new_cdp_session(page)
        samples: list[tuple[float, int, float]] = []
        for _ in range(5):
            follow(page, "Backtests")
            page.get_by_role("heading", name="Configure a backtest").wait_for()
            page.evaluate("""() => {
                performance.clearResourceTimings();
                window.readyAt = 0;
                const hasText = (tag, text) =>
                    [...document.querySelectorAll(tag)].some(x => x.textContent === text);
                const observer = new MutationObserver(() => {
                    if (document.querySelector('input[type=range]') &&
                        hasText('h2', 'Engine metrics') && hasText('td', 'buy')) {
                        window.readyAt = performance.now();
                        observer.disconnect();
                    }
                });
                observer.observe(document.body, {childList: true, subtree: true});
            }""")
            history = page.get_by_role("navigation", name="Backtest history")
            history.get_by_role("button").first.click()
            page.get_by_text("buy", exact=True).first.wait_for()
            elapsed, size = page.evaluate(r"""() => {
                const rows = performance.getEntriesByType('resource')
                    .filter(x => /\/(results|overview|ledger)(\?|$)/.test(x.name));
                return [window.readyAt - rows[0].startTime,
                        rows.reduce((s, x) => s + x.encodedBodySize, 0)];
            }""")
            assert elapsed > 0
            assert size > 0
            cdp.send("HeapProfiler.collectGarbage")
            heap = cdp.send("Runtime.getHeapUsage")["usedSize"] / 1024**2
            samples.append((round(elapsed, 2), size, round(heap, 2)))
        print("Reopens (ms, body bytes, live JS MiB):", samples)
        print("Medians:", [statistics.median(column) for column in zip(*samples, strict=True)])
        return digest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--baseline", type=Path, help="Trusted checkout with .venv and built UI")
    args = parser.parse_args()
    source = args.csv.resolve()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        before = measure(browser, args.baseline.resolve(), source) if args.baseline else None
        after = measure(browser, ROOT, source)
        if before:
            assert before == after, "Canonical result hashes differ"
        print("Result SHA-256:", after)
        browser.close()


if __name__ == "__main__":
    main()

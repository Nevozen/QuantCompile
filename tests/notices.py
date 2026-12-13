"""Check the installed version and collect wheel notices outside the source tree."""

from __future__ import annotations

import json
import sys
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".quantcompile"
SITE = (
    OUT
    / "release-runtime"
    / ("Lib/site-packages" if sys.platform == "win32" else "lib/python3.13/site-packages")
)


def check_build() -> None:
    # An unchanged project version can otherwise hide a stale, cached local wheel.
    for package in ("services/api", "packages/contracts"):
        source = ROOT / package / "src"
        for item in source.rglob("*"):
            if item.is_file() and "__pycache__" not in item.parts and item.suffix != ".pyc":
                relative = item.relative_to(source)
                assert (SITE / relative).read_bytes() == item.read_bytes(), relative


def main() -> None:
    check_build()
    sbom = (OUT / "api.cdx.json").read_text(encoding="utf-8")
    assert "file://" not in sbom
    assert ROOT.as_posix() not in sbom
    graph = json.loads(sbom)
    specs = [graph["metadata"]["component"], *graph["components"]]
    expected = {item["name"]: item["version"] for item in specs}
    # The lock covers more platforms than the installed wheels.
    expected.pop("httpx2-jsfetch")  # Emscripten only
    if sys.platform != "win32":
        expected.pop("pywin32")
    packages = sorted(distributions(path=[str(SITE)]), key=lambda d: d.name.lower())
    actual = {d.name.lower().replace("_", "-"): d.version for d in packages}
    assert actual == expected, "Runtime differs from the API-only dependency graph"
    sections = ["QuantCompile\n", (ROOT / "LICENSE").read_text(encoding="utf-8")]
    for package in packages:
        if package.name.startswith("quantcompile-"):
            continue
        files = [
            f
            for f in package.files or []
            if f.name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))
        ]
        assert files, f"No license material for {package.name}"
        sections.append(
            f"\n## {package.name} {package.version}\n"
            f"https://pypi.org/project/{package.name}/{package.version}/"
        )
        for file in sorted(files):
            assert Path(file.locate()).resolve().is_relative_to(SITE.resolve())
            sections.extend((f"\n### {file}\n", file.read_text(encoding="utf-8")))
    output = "\n".join(sections)
    assert "NOTICE.txt" in output
    assert str(ROOT) not in output
    (OUT / "python-notices.txt").write_text(output, encoding="utf-8", newline="\n")
    print(f"PASS: installed sources, dependency graph and notices ({len(packages)} packages)")


if __name__ == "__main__":
    main()

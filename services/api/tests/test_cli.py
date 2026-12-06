from __future__ import annotations

import json
from pathlib import Path

import pytest

from quantcompile.api.app import openapi_document
from quantcompile.cli import main

OPENAPI_PATH = (
    Path(__file__).resolve().parents[3] / "packages" / "contracts" / "openapi" / "api-v1.json"
)


def test_committed_openapi_document_is_current() -> None:
    committed = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert committed == openapi_document(), "run: uv run quantcompile openapi --output " + str(
        OPENAPI_PATH
    )


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com"])  # noqa: S104
def test_serve_refuses_non_loopback_hosts(host: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["serve", "--host", host, "--no-browser"])
    assert "loopback" in capsys.readouterr().err

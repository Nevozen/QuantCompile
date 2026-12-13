from __future__ import annotations

import json
import socket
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


@pytest.mark.parametrize("origin", ["https://example.com", "http://localhost:5173/extra"])
def test_launch_link_never_targets_a_foreign_or_path_origin(origin: str) -> None:
    with pytest.raises(SystemExit):
        main(["serve", "--dev-ui-origin", origin, "--no-browser"])


def test_busy_port_fails_before_opening_data_or_issuing_the_link(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "closed"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = str(listener.getsockname()[1])
        assert main(["serve", "--port", port, "--no-browser", "--data-dir", str(data)]) == 1
    output = capsys.readouterr().err
    assert "port" in output
    assert "#token=" not in output
    assert not data.exists()

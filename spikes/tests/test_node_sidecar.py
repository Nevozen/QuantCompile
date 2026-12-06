"""S0-C: the Python backend supervises a Node sidecar over JSON Lines on stdio."""

from __future__ import annotations

import json
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

NODE = shutil.which("node")
BRIDGE = Path(__file__).resolve().parents[1] / "agent-bridge-probe" / "bridge.mjs"
pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node.js")


class Sidecar:
    def __init__(self) -> None:
        assert NODE is not None
        self.process = subprocess.Popen(
            [NODE, str(BRIDGE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.replies: queue.Queue[dict[str, Any] | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.replies.put(json.loads(line))
        self.replies.put(None)

    def send(self, raw: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(raw + "\n")
        self.process.stdin.flush()

    def call(self, request_id: int, method: str, **params: Any) -> None:
        self.send(json.dumps({"id": request_id, "method": method, "params": params}))

    def reply(self, timeout: float = 10.0) -> dict[str, Any] | None:
        return self.replies.get(timeout=timeout)


@pytest.fixture
def sidecar() -> Iterator[Sidecar]:
    child = Sidecar()
    yield child
    child.process.kill()
    child.process.wait(timeout=10)
    for stream in (child.process.stdin, child.process.stdout):
        if stream is not None:
            stream.close()


def test_request_response_round_trip(sidecar: Sidecar) -> None:
    sidecar.call(1, "ping")
    pong = sidecar.reply()
    assert pong is not None
    assert pong["id"] == 1
    assert pong["result"]["pong"] is True
    sidecar.call(2, "echo", text="Sharpe ≥ 1? ünïcode")
    assert sidecar.reply() == {"id": 2, "result": {"echo": {"text": "Sharpe ≥ 1? ünïcode"}}}


def test_long_request_is_cancelled_promptly(sidecar: Sidecar) -> None:
    started = time.monotonic()
    sidecar.call(1, "sleep", ms=30_000)
    sidecar.call(2, "cancel", id=1)
    replies = [sidecar.reply(), sidecar.reply()]
    assert {"id": 2, "result": {"cancelled": True}} in replies
    assert {"id": 1, "error": {"code": "cancelled", "message": "request 1 cancelled"}} in replies
    assert time.monotonic() - started < 5


def test_errors_are_structured(sidecar: Sidecar) -> None:
    sidecar.call(1, "rm_rf")
    assert sidecar.reply() == {"id": 1, "error": {"code": "unknown_method", "message": "rm_rf"}}
    sidecar.send("{not json")
    assert sidecar.reply() == {
        "id": None,
        "error": {"code": "parse_error", "message": "invalid JSON"},
    }


def test_shutdown_and_stdin_close_end_the_process(sidecar: Sidecar) -> None:
    sidecar.call(1, "shutdown")
    assert sidecar.reply() == {"id": 1, "result": {"stopping": True}}
    assert sidecar.process.wait(timeout=10) == 0
    other = Sidecar()
    assert other.process.stdin is not None
    other.process.stdin.close()
    assert other.process.wait(timeout=10) == 0
    if other.process.stdout is not None:
        other.process.stdout.close()


def test_crash_is_detected_by_end_of_stream(sidecar: Sidecar) -> None:
    sidecar.process.kill()
    assert sidecar.reply() is None
    assert sidecar.process.wait(timeout=10) != 0

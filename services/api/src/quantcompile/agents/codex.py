"""Codex 0.172.0 app-server interoperability, without sign-in, model turns or user config."""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import IO, Any, Literal

from pydantic import BaseModel

from quantcompile import __version__

CLI_VERSION = "0.172.0"
SERVER = "quantcompile"


class CodexCheck(BaseModel):
    status: Literal["not_installed", "unsupported", "error", "protocol_ready"]
    supported_version: str = CLI_VERSION


class ProtocolError(Exception):
    pass


def _read(stream: IO[bytes], messages: queue.Queue[dict[str, Any] | None]) -> None:
    try:
        budget = 4 * 1024 * 1024
        for _ in range(256):
            line = stream.readline(budget + 1)
            budget -= len(line)
            if not line or budget < 0:
                break
            data = json.loads(line)
            if not isinstance(data, dict):
                break
            messages.put(data)
    except (ValueError, OSError, RecursionError):
        pass
    finally:
        messages.put(None)


class CodexMcp:
    """Pinned app-server methods only. Never service a server-initiated approval request."""

    def __init__(self, writer: IO[bytes], reader: IO[bytes]) -> None:
        self._writer = writer
        self._messages: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._cursor = 0
        self._reader = threading.Thread(target=_read, args=(reader, self._messages), daemon=True)
        self._reader.start()
        self._thread_id = ""

    def _send(self, body: dict[str, Any]) -> None:
        self._writer.write(json.dumps(body).encode() + b"\n")
        self._writer.flush()

    def _request(
        self,
        method: Literal["initialize", "thread/start", "mcpServer/tool/call"],
        params: dict[str, Any],
    ) -> dict[str, Any]:
        self._cursor += 1
        self._send({"id": self._cursor, "method": method, "params": params})
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            message = self._messages.get(timeout=max(0, deadline - time.monotonic()))
            if message is None or "error" in message:
                raise ProtocolError
            if "method" in message:
                if "id" in message:
                    raise ProtocolError
                continue
            result = message.get("result")
            if message.get("id") != self._cursor or not isinstance(result, dict):
                raise ProtocolError
            return result
        raise ProtocolError

    def initialize(self, directory: str) -> None:
        self._request(
            "initialize",
            {
                "clientInfo": {
                    "name": "quantcompile",
                    "title": "QuantCompile",
                    "version": __version__,
                }
            },
        )
        self._send({"method": "initialized"})
        started = self._request(
            "thread/start",
            {
                "cwd": directory,
                "sandbox": "read-only",
                "approvalPolicy": "untrusted",
                "ephemeral": True,
            },
        )
        thread = started.get("thread")
        if not isinstance(thread, dict) or not isinstance(thread.get("id"), str):
            raise ProtocolError
        self._thread_id = thread["id"]

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        response = self._request(
            "mcpServer/tool/call",
            {"threadId": self._thread_id, "server": SERVER, "tool": tool, "arguments": arguments},
        )
        result = response.get("structuredContent")
        if response.get("isError") or not isinstance(result, dict):
            raise ProtocolError
        return result


def mcp_args(port: int) -> list[str]:
    return ["-I", "-m", "quantcompile.agents.stdio", "--port", str(port)]


@contextmanager
def local_adapter(cli: str, port: int) -> Iterator[CodexMcp]:
    """An empty temporary profile with exactly one MCP registration and no inherited auth."""
    with tempfile.TemporaryDirectory() as directory:
        keep = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        env.update(CODEX_HOME=directory, HOME=directory, USERPROFILE=directory)
        version = subprocess.run(  # noqa: S603 - discovered Codex CLI, fixed arguments
            [cli, "--version"], cwd=directory, env=env, capture_output=True, timeout=6, check=False
        )
        if version.returncode or version.stdout.strip() != f"codex-cli {CLI_VERSION}".encode():
            raise ValueError("unsupported version")
        config = (
            f"[mcp_servers.{SERVER}]\ncommand = {json.dumps(sys.executable, ensure_ascii=False)}\n"
            f"args = {json.dumps(mcp_args(port))}\n"
        )
        (Path(directory) / "config.toml").write_text(config, encoding="utf-8")
        with subprocess.Popen(  # noqa: S603 - fixed app-server command, no shell
            [cli, "app-server", "--stdio"],
            cwd=directory,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                if not process.stdin or not process.stdout:
                    raise ProtocolError
                adapter = CodexMcp(process.stdin, process.stdout)
                adapter.initialize(directory)
                yield adapter
            finally:
                if process.stdin:
                    with suppress(OSError):
                        process.stdin.close()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


def check(port: int) -> CodexCheck:
    cli = shutil.which("codex")
    if not cli:
        return CodexCheck(status="not_installed")
    try:
        with local_adapter(cli, port) as adapter:
            response = adapter.call("get_pairing_code")
            if response.get("port") != port or not response.get("fingerprint"):
                raise ProtocolError
    except ValueError:
        return CodexCheck(status="unsupported")
    except (ProtocolError, OSError, subprocess.TimeoutExpired, queue.Empty):
        return CodexCheck(status="error")
    return CodexCheck(status="protocol_ready")

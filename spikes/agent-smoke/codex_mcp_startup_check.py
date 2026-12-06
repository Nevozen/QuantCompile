"""S0-C manual check: Codex app-server starts the QuantCompile MCP server on request.

The user's Codex configuration is not modified; ``-c`` overrides apply to this process only.
Prints the startup statuses Codex reports for the ``quantcompile`` server.
"""

from __future__ import annotations

import json
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any


def main() -> int:
    codex = shutil.which("codex")
    if codex is None:
        raise SystemExit("codex is not installed")
    workspace = tempfile.mkdtemp(prefix="qc-codex-mcp-")
    command = [
        codex,
        "app-server",
        "-c",
        f'mcp_servers.quantcompile.command="{sys.executable.replace(chr(92), "/")}"',
        "-c",
        'mcp_servers.quantcompile.args=["-m","quantcompile_spikes.mcp_server","--project-id","sample-sma-crossover"]',
    ]
    process = subprocess.Popen(
        command,
        cwd=workspace,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )
    assert process.stdin is not None
    assert process.stdout is not None
    messages: queue.Queue[dict[str, Any]] = queue.Queue()
    stdout = process.stdout
    threading.Thread(
        target=lambda: [messages.put(json.loads(line)) for line in stdout if line.strip()],
        daemon=True,
    ).start()
    for message in (
        {
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "quantcompile_spike", "version": "0.1.0"}},
        },
        {"method": "initialized"},
        {
            "id": 2,
            "method": "thread/start",
            "params": {
                "cwd": workspace,
                "sandbox": "read-only",
                "approvalPolicy": "untrusted",
                "ephemeral": True,
            },
        },
    ):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
    statuses: list[dict[str, Any]] = []
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not any(
        s.get("status") in {"ready", "failed"} for s in statuses
    ):
        try:
            message = messages.get(timeout=5)
        except queue.Empty:
            continue
        params = message.get("params", {})
        if (
            message.get("method") == "mcpServer/startupStatus/updated"
            and params.get("name") == "quantcompile"
        ):
            statuses.append({key: params.get(key) for key in ("name", "status", "error")})
    process.terminate()
    process.wait(timeout=30)
    shutil.rmtree(workspace, ignore_errors=True)
    json.dump({"quantcompile_startup_statuses": statuses}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

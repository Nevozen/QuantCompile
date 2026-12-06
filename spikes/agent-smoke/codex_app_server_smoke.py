"""S0-C manual smoke test of the official Codex app-server over stdio (not run in CI).

Uses the user's own Codex installation and sign-in; this script never reads credential files.
It runs three turns in an empty temporary directory with a read-only sandbox: a plain reply, a
shell command that must trigger an approval request (declined here), and a long reply that is
interrupted. It prints a sanitized summary: no account identifiers, tokens or thread ids.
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
from collections import Counter
from typing import Any

TURN_TIMEOUT = 240.0


class AppServer:
    def __init__(self, cwd: str) -> None:
        codex = shutil.which("codex")
        if codex is None:
            raise SystemExit("codex is not installed")
        self.process = subprocess.Popen(
            [codex, "app-server"],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self.methods: Counter[str] = Counter()
        self._next_id = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            if line.strip():
                self.messages.put(json.loads(line))

    def send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        self.send({"id": request_id, "method": method, "params": params})
        while True:
            message = self.next_message(60)
            if message.get("id") == request_id and "method" not in message:
                if "error" in message:
                    raise RuntimeError(f"{method} failed: {message['error']}")
                return dict(message["result"])

    def next_message(self, timeout: float) -> dict[str, Any]:
        message = self.messages.get(timeout=timeout)
        if "method" in message:
            self.methods[message["method"]] += 1
        return message

    def close(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=30)


def run_turn(
    server: AppServer, thread_id: str, text: str, *, interrupt: bool = False, patience: float = 90.0
) -> dict[str, Any]:
    turn = server.request(
        "turn/start", {"threadId": thread_id, "input": [{"type": "text", "text": text}]}
    )["turn"]
    observed: dict[str, Any] = {"approval_requests": [], "interrupt_sent": False, "errors": []}
    reply: list[str] = []
    started = time.monotonic()
    deadline = started + TURN_TIMEOUT
    while time.monotonic() < deadline:
        if not observed["interrupt_sent"] and time.monotonic() - started > patience:
            server.request("turn/interrupt", {"threadId": thread_id, "turnId": turn["id"]})
            observed["interrupt_sent"] = "after_no_completion"
        try:
            message = server.next_message(5)
        except queue.Empty:
            continue
        method = message.get("method", "")
        params = message.get("params", {})
        if method == "error":
            info = params.get("error", {})
            observed["errors"].append(
                {
                    "kind": sorted(info.get("codexErrorInfo") or {}),
                    "will_retry": params.get("willRetry"),
                }
            )
        if method.endswith("requestApproval") and "id" in message:
            observed["approval_requests"].append(
                {"method": method, "command": params.get("command"), "decision_sent": "decline"}
            )
            server.send({"id": message["id"], "result": {"decision": "decline"}})
        elif method == "item/agentMessage/delta":
            reply.append(params.get("delta", ""))
            if interrupt and not observed["interrupt_sent"]:
                server.request("turn/interrupt", {"threadId": thread_id, "turnId": turn["id"]})
                observed["interrupt_sent"] = True
        elif method == "turn/completed":
            observed["status"] = params["turn"]["status"]
            observed["reply"] = "".join(reply)[:200]
            return observed
    raise TimeoutError("turn did not complete")


def main() -> int:
    workspace = tempfile.mkdtemp(prefix="qc-codex-smoke-")
    server = AppServer(workspace)
    started = time.monotonic()
    try:
        init = server.request(
            "initialize",
            {
                "clientInfo": {
                    "name": "quantcompile_spike",
                    "title": "QuantCompile S0-C spike",
                    "version": "0.1.0",
                }
            },
        )
        server.send({"method": "initialized"})
        account = server.request("account/read", {})
        thread = server.request(
            "thread/start",
            {
                "cwd": workspace,
                "sandbox": "read-only",
                "approvalPolicy": "untrusted",
                "ephemeral": True,
            },
        )["thread"]
        plain = run_turn(server, thread["id"], "Reply with exactly QC-SMOKE-OK and nothing else.")
        summary: dict[str, Any] = {
            "initialize_result_keys": sorted(init),
            "account": {
                "type": (account.get("account") or {}).get("type"),
                "requires_openai_auth": account.get("requiresOpenaiAuth"),
            },
            "plain_turn": plain,
            "inference_available": plain.get("status") == "completed",
        }
        if summary["inference_available"]:
            summary["approval_turn"] = run_turn(
                server,
                thread["id"],
                "Run the shell command `echo qc-approval-probe` and tell me its output.",
            )
            summary["interrupted_turn"] = run_turn(
                server, thread["id"], "Count from 1 to 300, one number per line.", interrupt=True
            )
        summary["notification_methods"] = dict(sorted(server.methods.items()))
        summary["elapsed_seconds"] = round(time.monotonic() - started, 1)
        json.dump(summary, sys.stdout, indent=2)
        sys.stdout.write("\n")
    finally:
        server.close()
        shutil.rmtree(workspace, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

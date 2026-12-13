"""Supervise the fixture sidecar. Only validated events can cross into the application."""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from quantcompile.jobs.manager import JobContext, JobFailedError
from quantcompile_contracts.specification import canonical_json, parse_specification

SCRIPT = Path(__file__).with_name("bridge.mts").resolve()
LIMIT = 256 * 1024
TIMEOUT = 20
Task = Literal["analysis", "specification", "code", "diagnosis", "explanation"]
PROGRESS = {
    "analysis": "Mapping sample excerpts to the research record.",
    "specification": "Preparing the sample specification with pending cost assumptions.",
    "code": "Preparing the trailing SMA example. No strategy code has run.",
    "diagnosis": "Checking the recorded attempt and its warnings.",
    "explanation": "Linking the two engine portfolios over the same window.",
}


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1]
    id: str
    event: Literal["session_started", "message_delta", "artifact_proposed", "completed", "failed"]
    artifact: Any = None


def _receive(
    process: subprocess.Popen[bytes], request: bytes, messages: queue.Queue[bytes | None]
) -> None:
    try:
        if not process.stdin or not process.stdout:
            return
        process.stdin.write(request + b"\n")
        process.stdin.close()
        remaining = LIMIT
        for _ in range(32):
            line = process.stdout.readline(remaining + 1)
            if not line:
                return
            remaining -= len(line)
            if remaining < 0 or not line.endswith(b"\n"):
                break
            messages.put(line)
        messages.put(b"")
    except (OSError, ValueError):
        messages.put(b"")
    finally:
        messages.put(None)


def _exchange(
    process: subprocess.Popen[bytes],
    context: JobContext,
    request: bytes,
    report: Callable[[str], None],
) -> Any:
    messages: queue.Queue[bytes | None] = queue.Queue()
    reader = threading.Thread(target=_receive, args=(process, request, messages), daemon=True)
    deadline = time.monotonic() + TIMEOUT
    invalid = JobFailedError("bridge_protocol", "Invalid or incomplete agent event stream.")
    state = "waiting"
    output = None
    reader.start()
    try:
        while time.monotonic() < deadline:
            context.check_cancelled()
            try:
                raw = messages.get(timeout=0.1)
            except queue.Empty:
                continue
            if raw is None:
                if state != "completed" or process.wait(timeout=2) != 0:
                    raise invalid
                return output
            try:
                event = Event.model_validate(parse_specification(raw.decode()))
            except (ValueError, RecursionError) as exc:
                raise invalid from exc
            if event.id != context.job_id or (
                (event.event == "artifact_proposed") != (event.artifact is not None)
            ):
                raise invalid
            if event.event == "session_started" and state == "waiting":
                state = "active"
            elif event.event == "message_delta" and state == "active":
                report(event.event)
                continue
            elif event.event == "artifact_proposed" and state == "active":
                output, state = event.artifact, "proposed"
            elif event.event == "completed" and state == "proposed":
                state = "completed"
                continue
            else:
                raise invalid
            report(event.event)
        raise JobFailedError("bridge_timeout", "The agent did not finish in time.")
    finally:
        if process.poll() is None:
            process.kill()
        reader.join(timeout=2)


def invoke(
    context: JobContext, task: Task, data: dict[str, Any], report: Callable[[str], None]
) -> Any:
    node = shutil.which("node")
    unavailable = JobFailedError(
        "bridge_unavailable", "Install the pinned Node.js 24 runtime or use manual mode."
    )
    if not node:
        raise unavailable
    request = canonical_json(
        {"version": 1, "id": context.job_id, "provider": "fixture", "task": task, "input": data}
    )
    if len(request) > LIMIT:
        raise JobFailedError("bridge_input_limit", "The selected material exceeds the task budget.")
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE") if k in os.environ}
    command = [
        node,
        "--permission",
        f"--allow-fs-read={SCRIPT}",
        "--max-old-space-size=96",
        str(SCRIPT),
    ]
    try:
        with (
            tempfile.TemporaryDirectory() as directory,
            subprocess.Popen(  # noqa: S603 - fixed adapter, no shell, inputs only over stdio
                command,
                cwd=directory,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as process,
        ):
            return _exchange(process, context, request, report)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise unavailable from exc

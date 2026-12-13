"""Run one strategy in a disposable, unprivileged Linux container (ADR-0013)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import suppress
from importlib.resources import files
from typing import BinaryIO

from quantcompile.errors import InvalidRequestError
from quantcompile.jobs.manager import JobCancelledError

IMAGE = (
    "python:3.13.18-slim-bookworm"
    "@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3"
)
LAUNCHER = (files("quantcompile.strategies") / "launcher.txt").read_text(encoding="utf-8")
_TIMEOUT = 30


def _query(command: list[str]) -> str:
    try:
        result = subprocess.run(  # noqa: S603 - Docker metadata, no shell or user arguments
            command, capture_output=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.decode(errors="replace").strip() if result.returncode == 0 else ""


def local_engine(*, check_image: bool = True) -> list[str]:
    cli = shutil.which("docker")
    unavailable = InvalidRequestError(
        "docker_unavailable", "Start a local Docker engine with Linux containers."
    )
    if cli is None:
        raise unavailable
    endpoint = os.environ.get("DOCKER_HOST") or _query(
        [cli, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"]
    )
    if not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
        raise unavailable
    command = [cli, "--host", endpoint]
    if _query([*command, "info", "--format", "{{.OSType}}"]) != "linux":
        raise unavailable
    if check_image and not _query([*command, "image", "inspect", "--format", "{{.Id}}", IMAGE]):
        raise InvalidRequestError("worker_missing", "Pull the pinned image shown in Settings.")
    return command


def _drain(stream: BinaryIO, data: bytearray, limit: int, overflow: threading.Event) -> None:
    # Keep draining even after overflow, otherwise Docker can block during shutdown.
    while chunk := os.read(stream.fileno(), 65536):
        room = limit - len(data)
        data.extend(chunk[:room])
        if len(chunk) > room:
            overflow.set()


def isolated(payload: bytes, rows: int, cancel: threading.Event) -> bytes:
    if cancel.is_set():
        raise JobCancelledError
    engine = local_engine()
    name = f"qc-signal-{uuid.uuid4().hex}"
    command = [
        *engine,
        "run",
        "--name",
        name,
        "--rm",
        "-i",
        "--pull=never",
        "--log-driver=none",
        "--network=none",
        "--read-only",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--ipc=none",
        "--pids-limit=32",
        "--memory=384m",
        "--memory-swap=384m",
        "--cpus=1",
        "--user=65534:65534",
        "--env=HOME=/tmp",
        "--workdir=/tmp",
        IMAGE,
        "timeout",
        "-s",
        "KILL",
        "25",
        "python",
        "-I",
        "-S",
        "-B",
        "-c",
        LAUNCHER,
    ]
    output = bytearray()
    overflow = threading.Event()
    try:
        # An ordinary Docker CLI profile may inject its configured proxy URLs into containers.
        # Use the resolved local endpoint with an empty client profile and no host mounts.
        with tempfile.TemporaryDirectory() as profile, tempfile.TemporaryFile() as stdin:
            command[1:1] = ["--config", profile]
            stdin.write(payload)
            stdin.seek(0)
            if cancel.is_set():
                raise JobCancelledError
            with subprocess.Popen(  # noqa: S603 - fixed Docker flags and launcher, no shell
                command, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            ) as process:
                if process.stdout is None or process.stderr is None:
                    raise OSError("missing Docker output pipes")
                threads = [
                    threading.Thread(target=_drain, args=(stream, buffer, limit, overflow))
                    for stream, buffer, limit in (
                        (process.stdout, output, 64 * rows + 1024),
                        (process.stderr, bytearray(), 16384),
                    )
                ]
                for thread in threads:
                    thread.start()
                deadline = time.monotonic() + _TIMEOUT
                try:
                    while process.poll() is None:
                        if cancel.wait(0.05):
                            raise JobCancelledError
                        if overflow.is_set():
                            break
                        if time.monotonic() >= deadline:
                            raise InvalidRequestError("signal_timeout", "Strategy timed out.")
                finally:
                    if process.poll() is None:
                        _query([*engine, "rm", "--force", name])
                        with suppress(ProcessLookupError):
                            process.kill()
                    for thread in threads:
                        thread.join(timeout=2)
                if overflow.is_set():
                    raise InvalidRequestError("signal_overflow", "Strategy exceeded output limits.")
                if process.returncode == 20:
                    raise InvalidRequestError("unsupported_import", "Use only allowed imports.")
                if process.returncode != 0 or any(thread.is_alive() for thread in threads):
                    raise InvalidRequestError(
                        "strategy_failed",
                        "Strategy failed. Check its Python syntax, contract and resource limits.",
                    )
    except OSError as exc:
        raise InvalidRequestError("docker_unavailable", "Cannot start the worker.") from exc
    return bytes(output)

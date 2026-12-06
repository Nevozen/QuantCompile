"""S0-E spike: run an untrusted strategy script in a locked-down Linux container.

The container has no network, a read-only root file system, read-only inputs, a small noexec
tmpfs, no Linux capabilities, no-new-privileges, no IPC namespace sharing, an unprivileged user,
and memory, CPU, process, time and output limits. Nothing that could hold secrets or authoritative
results is mounted: the script reads ``/input`` and ``/strategy`` and can only answer on stdout.
Without a Docker engine running Linux containers the runner raises instead of falling back to
running code on the host.
"""

from __future__ import annotations

import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Final

WORKER_IMAGE: Final = (
    "python:3.13.18-slim-bookworm"
    "@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3"
)
CONTAINER_PREFIX: Final = "qc-s0e-"
_STDERR_LIMIT: Final = 64 * 1024


class IsolationUnavailableError(RuntimeError):
    """No suitable isolation backend; untrusted code must not run."""


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxLimits:
    timeout_seconds: float = 20.0
    memory_mb: int = 128
    cpus: str = "1"
    pids: int = 32
    tmpfs_mb: int = 16
    max_output_bytes: int = 256 * 1024


DEFAULT_LIMITS: Final = SandboxLimits()


@dataclass(frozen=True, slots=True)
class SandboxResult:
    exit_code: int | None
    stdout: bytes
    stderr: bytes
    timed_out: bool
    output_limit_exceeded: bool
    oom_killed: bool
    elapsed_seconds: float


def _docker(*args: str, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout, check=False
    )


def require_linux_engine() -> None:
    try:
        info = _docker("info", "--format", "{{.OSType}}", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise IsolationUnavailableError(f"docker is not usable: {exc}") from exc
    if info.returncode != 0 or info.stdout.strip() != "linux":
        raise IsolationUnavailableError(
            "a Docker engine running Linux containers is required; generated code is not run "
            "without it"
        )


def container_command(
    name: str, strategy: Path, input_dir: Path, limits: SandboxLimits, image: str
) -> list[str]:
    return [
        "docker",
        "run",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        f"/tmp:rw,noexec,nosuid,nodev,size={limits.tmpfs_mb}m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--ipc",
        "none",
        "--pids-limit",
        str(limits.pids),
        "--memory",
        f"{limits.memory_mb}m",
        "--memory-swap",
        f"{limits.memory_mb}m",
        "--cpus",
        limits.cpus,
        "--user",
        "65534:65534",
        "--env",
        "HOME=/tmp",
        "--workdir",
        "/tmp",
        "--mount",
        f"type=bind,source={strategy.parent.resolve()},target=/strategy,readonly",
        "--mount",
        f"type=bind,source={input_dir.resolve()},target=/input,readonly",
        image,
        "python",
        "-I",
        "-B",
        f"/strategy/{strategy.name}",
    ]


def _pump(stream: IO[bytes], sink: bytearray, limit: int, exceeded: threading.Event) -> None:
    """Keep the bounded head of a stream and drain the rest, so a full pipe never blocks Docker."""
    while chunk := stream.read1(65_536):  # type: ignore[attr-defined]
        room = max(limit - len(sink), 0)
        sink.extend(chunk[:room])
        if len(chunk) > room:
            exceeded.set()


def run_isolated(
    strategy: Path,
    input_dir: Path,
    limits: SandboxLimits = DEFAULT_LIMITS,
    image: str = WORKER_IMAGE,
) -> SandboxResult:
    """Run ``strategy`` in a fresh container and always remove the container afterwards."""
    require_linux_engine()
    name = f"{CONTAINER_PREFIX}{uuid.uuid4().hex[:12]}"
    stdout, stderr = bytearray(), bytearray()
    output_exceeded, stderr_exceeded = threading.Event(), threading.Event()
    started = time.monotonic()
    timed_out = False
    command = container_command(name, strategy, input_dir, limits, image)
    try:
        with subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as process:
            if process.stdout is None or process.stderr is None:
                raise RuntimeError("container output pipes are missing")
            pumps = [
                threading.Thread(
                    target=_pump,
                    args=(process.stdout, stdout, limits.max_output_bytes, output_exceeded),
                ),
                threading.Thread(
                    target=_pump, args=(process.stderr, stderr, _STDERR_LIMIT, stderr_exceeded)
                ),
            ]
            for pump in pumps:
                pump.start()
            while process.poll() is None:
                if output_exceeded.is_set():
                    break
                if time.monotonic() - started > limits.timeout_seconds:
                    timed_out = True
                    break
                time.sleep(0.05)
            if process.poll() is None:
                _docker("kill", name)
            process.wait(timeout=60)
            for pump in pumps:
                pump.join(timeout=10)
        state = _docker("inspect", "--format", "{{.State.OOMKilled}} {{.State.ExitCode}}", name)
        oom_text, _, exit_text = state.stdout.strip().partition(" ")
    finally:
        _docker("rm", "--force", name)
    return SandboxResult(
        exit_code=int(exit_text) if exit_text.lstrip("-").isdigit() else None,
        stdout=bytes(stdout),
        stderr=bytes(stderr),
        timed_out=timed_out,
        output_limit_exceeded=output_exceeded.is_set(),
        oom_killed=oom_text == "true",
        elapsed_seconds=time.monotonic() - started,
    )

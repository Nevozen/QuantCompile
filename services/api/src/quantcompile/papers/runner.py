"""Supervises a worker subprocess: timeout, cancellation and bounded diagnostics."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

_KEEP_ENV: Final = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG")
_STDERR_TAIL: Final = 4096


@dataclass(frozen=True, slots=True)
class WorkerOutcome:
    returncode: int | None
    timed_out: bool
    cancelled: bool
    stderr_tail: str


def _minimal_env() -> dict[str, str]:
    env = {key: value for key in _KEEP_ENV if (value := os.environ.get(key)) is not None}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def python_module_command(module: str, *args: str) -> list[str]:
    """Run ``module`` with this interpreter in isolated mode (no user site, no PYTHON* vars)."""
    return [sys.executable, "-I", "-m", module, *args]


def run_worker(
    command: Sequence[str],
    *,
    timeout: float,
    cancel_event: threading.Event,
    cwd: Path,
    poll_interval: float = 0.05,
) -> WorkerOutcome:
    """Run ``command`` without a shell, stdin or inherited secrets, and wait for it.

    The process is killed when ``timeout`` seconds pass or ``cancel_event`` is set.
    """
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW
    else:
        creationflags = 0
    with tempfile.TemporaryFile(dir=cwd) as stderr:
        process = subprocess.Popen(  # noqa: S603 - fixed interpreter and arguments, no shell
            list(command),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            cwd=cwd,
            env=_minimal_env(),
            creationflags=creationflags,
            start_new_session=sys.platform != "win32",
        )
        deadline = time.monotonic() + timeout
        timed_out = cancelled = False
        while process.poll() is None:
            if cancel_event.is_set():
                cancelled = True
            elif time.monotonic() > deadline:
                timed_out = True
            if cancelled or timed_out:
                process.kill()
                process.wait()
                break
            cancel_event.wait(poll_interval)
        stderr.seek(0, os.SEEK_END)
        size = stderr.tell()
        stderr.seek(max(0, size - _STDERR_TAIL))
        tail = stderr.read().decode("utf-8", errors="replace")
    return WorkerOutcome(process.returncode, timed_out, cancelled, tail)

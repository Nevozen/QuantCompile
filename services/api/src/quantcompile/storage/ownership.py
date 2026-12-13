"""Protect a local workspace before migrations, job recovery or artifact reconciliation."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import BinaryIO

from quantcompile.errors import ConflictError

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


def reject_links(*paths: Path) -> None:
    if any(path.is_symlink() or path.is_junction() for path in paths):
        raise ConflictError(
            "linked_storage", "Workspace files and directories must not be links or junctions."
        )


def acquire(directory: Path) -> BinaryIO:
    """Keep the same lock file across restarts. The OS releases the lock on close or crash."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "workspace.lock"
    reject_links(path)
    handle = path.open("a+b")
    try:
        if sys.platform == "win32":
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise ConflictError(
            "workspace_busy",
            "Cannot lock this workspace. Close the other instance or use another data directory.",
        ) from exc
    return handle

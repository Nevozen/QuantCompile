"""Content-addressed, write-once artifact store.

Blobs are named by their SHA-256 and written atomically: data goes to a temporary file in the
destination directory, is flushed to disk, and is then renamed into place. A reader therefore
sees either nothing or the complete blob, never a partial write.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Final

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_CHUNK: Final = 1024 * 1024
TEMP_PREFIX: Final = ".tmp-"


class ArtifactTooLargeError(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(f"the artifact exceeds the {limit}-byte limit")
        self.limit = limit


@dataclass(frozen=True, slots=True)
class StoredArtifact:
    sha256: str
    size: int


def _check_digest(sha256: str) -> str:
    if not _SHA256.fullmatch(sha256):
        raise ValueError("not a lowercase hexadecimal SHA-256 digest")
    return sha256


def atomic_write(path: Path, chunks: Iterable[bytes]) -> None:
    """Write ``chunks`` to ``path`` so that the file appears complete or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=TEMP_PREFIX, dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            for chunk in chunks:
                stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._blobs = root / "sha256"

    def path(self, sha256: str) -> Path:
        digest = _check_digest(sha256)
        return self._blobs / digest[:2] / digest

    def exists(self, sha256: str) -> bool:
        return self.path(sha256).is_file()

    def put_bytes(self, data: bytes) -> StoredArtifact:
        digest = hashlib.sha256(data).hexdigest()
        target = self.path(digest)
        if not target.is_file():
            atomic_write(target, [data])
        return StoredArtifact(digest, len(data))

    def put_stream(self, stream: BinaryIO, max_bytes: int) -> StoredArtifact:
        """Copy a stream into the store, hashing as it goes and stopping at ``max_bytes``."""
        self._blobs.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(prefix=TEMP_PREFIX, dir=self._blobs)
        digest = hashlib.sha256()
        size = 0
        try:
            with os.fdopen(handle, "wb") as out:
                while chunk := stream.read(_CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise ArtifactTooLargeError(max_bytes)
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            target = self.path(digest.hexdigest())
            if target.is_file():
                Path(temporary).unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                Path(temporary).replace(target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        return StoredArtifact(digest.hexdigest(), size)

    def read_bytes(self, sha256: str) -> bytes:
        return self.path(sha256).read_bytes()

    def verify(self, sha256: str) -> bool:
        """True when the stored bytes still hash to their name."""
        path = self.path(sha256)
        if not path.is_file():
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(_CHUNK):
                digest.update(chunk)
        return digest.hexdigest() == sha256

    def digests(self) -> Iterator[str]:
        if not self._blobs.is_dir():
            return
        for path in self._blobs.glob("*/*"):
            if path.is_file() and _SHA256.fullmatch(path.name):
                yield path.name

    def reconcile(self, referenced: Iterable[str]) -> list[str]:
        """Delete blobs no metadata row references and leftover temporary files.

        Returns the deleted digests. Call it only while no import is in progress, such as at
        start-up, because a blob is written before the row that references it is committed.
        """
        keep = set(referenced)
        removed = [digest for digest in self.digests() if digest not in keep]
        for digest in removed:
            self.path(digest).unlink(missing_ok=True)
        if self._blobs.is_dir():
            for temporary in self._blobs.rglob(f"{TEMP_PREFIX}*"):
                temporary.unlink(missing_ok=True)
        return removed

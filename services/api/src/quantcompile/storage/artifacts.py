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
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Final

from quantcompile.errors import ConflictError
from quantcompile.storage.ownership import reject_links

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
        target = self._blobs / digest[:2] / digest
        reject_links(self.root, self._blobs, target.parent, target)
        return target

    def exists(self, sha256: str) -> bool:
        return self.path(sha256).is_file()

    def _stored(self, target: Path) -> bool:
        if not target.is_file():
            return False
        if not self.verify(target.name):
            raise ConflictError(
                "artifact_changed", "Stored content is damaged. Restore a verified backup."
            )
        return True

    def put_bytes(self, data: bytes) -> StoredArtifact:
        digest = hashlib.sha256(data).hexdigest()
        target = self.path(digest)
        if not self._stored(target):
            atomic_write(target, [data])
        return StoredArtifact(digest, len(data))

    @contextmanager
    def staging_path(self) -> Iterator[Path]:
        """A private output file also recognized by startup cleanup after a hard stop."""
        reject_links(self.root, self._blobs)
        self._blobs.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self._blobs, prefix=TEMP_PREFIX, delete_on_close=False
        ) as staged:
            staged.close()
            yield Path(staged.name)

    def put_staged(self, path: Path, max_bytes: int) -> StoredArtifact:
        """Publish a completed, private scratch file on the workspace filesystem."""
        reject_links(path.parent, path)
        size = path.stat().st_size
        if size > max_bytes:
            raise ArtifactTooLargeError(max_bytes)
        with path.open("r+b") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            os.fsync(stream.fileno())
        target = self.path(digest)
        if not self._stored(target):
            target.parent.mkdir(parents=True, exist_ok=True)
            path.replace(target)
        return StoredArtifact(digest, size)

    def put_stream(self, stream: BinaryIO, max_bytes: int) -> StoredArtifact:
        """Copy a stream into the store, hashing as it goes and stopping at ``max_bytes``."""
        reject_links(self.root, self._blobs)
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
            if self._stored(target):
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
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == sha256

    def _entries(self) -> Iterator[Path]:
        reject_links(self.root, self._blobs)
        if not self._blobs.is_dir():
            return
        for entry in self._blobs.iterdir():
            reject_links(entry)
            if entry.name.startswith(TEMP_PREFIX) and entry.is_file():
                yield entry
            elif re.fullmatch("[0-9a-f]{2}", entry.name) and entry.is_dir():
                for path in entry.iterdir():
                    reject_links(path)
                    if path.is_file() and (
                        path.name.startswith(TEMP_PREFIX)
                        or (path.name.startswith(entry.name) and _SHA256.fullmatch(path.name))
                    ):
                        yield path

    def digests(self) -> Iterator[str]:
        for path in self._entries():
            if not path.name.startswith(TEMP_PREFIX):
                yield path.name

    def reconcile(self, referenced: Iterable[str]) -> list[str]:
        """Delete blobs no metadata row references and leftover temporary files.

        Returns the deleted digests. Call it only while no import is in progress, such as at
        start-up, because a blob is written before the row that references it is committed.
        """
        keep = set(referenced)
        # Validate the entire managed layout before removing the first leftover.
        obsolete = [entry for entry in self._entries() if entry.name not in keep]
        for entry in obsolete:
            entry.unlink(missing_ok=True)
        return [entry.name for entry in obsolete if not entry.name.startswith(TEMP_PREFIX)]

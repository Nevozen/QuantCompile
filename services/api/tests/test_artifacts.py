from __future__ import annotations

import hashlib
import io
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from quantcompile.errors import ConflictError
from quantcompile.storage.artifacts import ArtifactStore, ArtifactTooLargeError, atomic_write

if sys.platform == "win32":
    import _winapi


def test_put_bytes_is_content_addressed_and_idempotent(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    first = store.put_bytes(b"paper")
    second = store.put_bytes(b"paper")
    assert first == second
    assert first.sha256 == hashlib.sha256(b"paper").hexdigest()
    assert store.read_bytes(first.sha256) == b"paper"
    assert store.verify(first.sha256)
    assert list(store.digests()) == [first.sha256]


def test_put_stream_enforces_the_size_limit_without_leaving_files(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    with pytest.raises(ArtifactTooLargeError):
        store.put_stream(io.BytesIO(b"x" * 11), max_bytes=10)
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
    stored = store.put_stream(io.BytesIO(b"x" * 10), max_bytes=10)
    assert stored.size == 10
    assert store.verify(stored.sha256)


def test_verify_detects_tampering(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    stored = store.put_bytes(b"original")
    store.path(stored.sha256).write_bytes(b"changed")
    assert not store.verify(stored.sha256)
    with pytest.raises(ConflictError, match="damaged"):
        store.put_bytes(b"original")
    with pytest.raises(ConflictError, match="damaged"):
        store.put_stream(io.BytesIO(b"original"), max_bytes=20)
    assert store.read_bytes(stored.sha256) == b"changed"


def test_linked_artifact_directories_are_not_followed_or_cleaned(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "managed")
    external = tmp_path / "unmanaged"
    external.mkdir()
    digest = hashlib.sha256(b"unrelated").hexdigest()
    marker = external / digest
    marker.write_bytes(b"unrelated")
    bucket = store.path(digest).parent
    bucket.parent.mkdir(parents=True)
    if sys.platform == "win32":
        _winapi.CreateJunction(str(external), str(bucket))
    else:
        bucket.symlink_to(external, target_is_directory=True)
    with pytest.raises(ConflictError, match="must not be links"):
        store.read_bytes(digest)
    with pytest.raises(ConflictError, match="must not be links"):
        store.reconcile(set())
    assert marker.read_bytes() == b"unrelated"


@pytest.mark.parametrize("name", ["../../etc/passwd", "ABC", "0" * 63, "g" * 64])
def test_paths_accept_only_sha256_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="SHA-256"):
        ArtifactStore(tmp_path).path(name)


def test_reconcile_removes_unreferenced_blobs_and_temporary_files(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    kept = store.put_bytes(b"kept")
    orphan = store.put_bytes(b"orphan")
    leftover = store.path(kept.sha256).parent / ".tmp-crashed"
    leftover.write_bytes(b"partial")
    assert store.reconcile({kept.sha256}) == [orphan.sha256]
    assert store.exists(kept.sha256)
    assert not store.exists(orphan.sha256)
    assert not leftover.exists()


def test_atomic_write_keeps_the_old_file_when_writing_fails(tmp_path: Path) -> None:
    target = tmp_path / "result.json"
    target.write_bytes(b"old")

    def chunks() -> Iterator[bytes]:
        yield b"new"
        raise RuntimeError("disk full")

    with pytest.raises(RuntimeError):
        atomic_write(target, chunks())
    assert target.read_bytes() == b"old"
    assert [path.name for path in tmp_path.iterdir()] == ["result.json"]

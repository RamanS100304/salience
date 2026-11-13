"""The storage seam (ADR-016, ADR-069): keys, atomic writes, and the registry."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.storage.contracts import StorageBackend, StorageKeyError, StorageObjectMissingError
from app.storage.local import LocalStorage
from app.storage.registry import UnknownStorageBackendError, build_storage

KEY = "reports/2026/10/01a12b80ce5c709a950b9351bdba6da6.pdf"


async def test_a_written_object_reads_back_and_deletes(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    assert isinstance(storage, StorageBackend)
    await storage.put(KEY, b"%PDF-1.4 hello", content_type="application/pdf")
    assert await storage.get(KEY) == b"%PDF-1.4 hello"
    await storage.delete(KEY)
    with pytest.raises(StorageObjectMissingError):
        await storage.get(KEY)
    await storage.delete(KEY)  # deleting nothing is not an error


async def test_a_write_leaves_no_partial_file_behind(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    await storage.put(KEY, b"x" * 10_000, content_type="application/pdf")
    leftovers = [p.name for p in (tmp_path / "reports/2026/10").iterdir()]
    assert leftovers == ["01a12b80ce5c709a950b9351bdba6da6.pdf"]


@pytest.mark.parametrize(
    "key",
    [
        "../outside.pdf",
        "reports/../../outside.pdf",
        "/etc/passwd.pdf",
        "Reports/upper.pdf",
        "reports/no-extension",
        "reports/a b.pdf",
        "reports\\windows.pdf",
        "",
    ],
)
async def test_a_key_the_server_could_not_have_written_is_refused(tmp_path: Path, key: str) -> None:
    with pytest.raises(StorageKeyError):
        await LocalStorage(tmp_path).put(key, b"x", content_type="application/pdf")


def _link_directory(link: Path, target: Path) -> None:
    """A symlink; on Windows without the symlink privilege (Developer Mode off),
    a directory junction, which needs none and which ``Path.resolve`` follows
    in the same way, so the escape is still tried."""
    if sys.platform == "win32":
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            import _winapi  # noqa: PLC0415

            _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


async def test_a_symlink_cannot_lead_a_read_outside_the_root(tmp_path: Path) -> None:
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.pdf").write_bytes(b"secret")
    _link_directory(root / "reports", outside)
    with pytest.raises(StorageObjectMissingError):
        await LocalStorage(root).get("reports/secret.pdf")


def test_local_is_registered_and_s3_is_refused_with_its_reason() -> None:
    settings = get_settings()
    assert isinstance(
        build_storage(settings.model_copy(update={"STORAGE_BACKEND": "local"})), LocalStorage
    )
    s3 = settings.model_copy(update={"STORAGE_BACKEND": "s3", "STORAGE_S3_BUCKET": "b"})
    with pytest.raises(UnknownStorageBackendError, match="registered: local"):
        build_storage(s3)

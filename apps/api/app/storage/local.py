"""Storage on the local disk, under ``STORAGE_LOCAL_PATH`` (ADR-016).

The development backend: ``var/storage/`` under ``apps/api``, gitignored.

**A write is atomic.** The bytes go to a temporary file in the same directory,
are flushed to disk, and are then renamed over the final name. A crash mid-write
leaves a stray temporary file, never a truncated PDF under a real key, so a row
that says READY always names a whole file.

**A key cannot leave the root.** Keys are validated (``validate_key``), and the
resolved path is checked to sit under the root as well, so neither a malformed
key nor a symlink inside the root can point a read outside it.

File operations run in a worker thread (``asyncio.to_thread``): a report is a
few hundred kilobytes, but a blocking write on the event loop would stall every
request in the process for its duration.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

from app.storage.contracts import StorageObjectMissingError, validate_key


class LocalStorage:
    name = "local"

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def root(self) -> Path:
        return self._root

    def _path(self, key: str) -> Path:
        path = (self._root / validate_key(key)).resolve()
        if self._root not in path.parents:
            raise StorageObjectMissingError(f"{key!r} resolves outside the storage root")
        return path

    async def put(self, key: str, data: bytes, *, content_type: str) -> None:
        del content_type  # a file has no content type; the caller's download sets one
        await asyncio.to_thread(self._write, self._path(key), data)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._read, self._path(key))

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._remove, self._path(key))

    # ------------------------------------------------------------ blocking --
    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".partial-")
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    @staticmethod
    def _read(path: Path) -> bytes:
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise StorageObjectMissingError(str(path.name)) from exc

    @staticmethod
    def _remove(path: Path) -> None:
        path.unlink(missing_ok=True)

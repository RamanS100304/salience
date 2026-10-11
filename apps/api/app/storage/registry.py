"""Storage backend registry (ADR-016), the same shape as the AI and mail registries.

``STORAGE_BACKEND`` names a backend; this module builds it. **Only ``local`` is
registered in M7.** ``S3Storage`` is built in M10, beside the production bucket
it can be verified against (ADR-069). Until then ``STORAGE_BACKEND=s3`` stops
the process at startup and names what is registered — the same refusal an
unregistered ``AI_PROVIDER`` gets (ADR-038) — rather than shipping an
implementation no test has ever run against a real bucket.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from app.core.config import Settings
from app.storage.contracts import StorageBackend
from app.storage.local import LocalStorage

BUILTIN_BACKENDS: Final[dict[str, Callable[[Settings], StorageBackend]]] = {
    "local": lambda settings: LocalStorage(settings.storage_local_root),
}


class UnknownStorageBackendError(RuntimeError):
    """``STORAGE_BACKEND`` names a backend nobody registered."""


def build_storage(settings: Settings) -> StorageBackend:
    factory = BUILTIN_BACKENDS.get(settings.STORAGE_BACKEND)
    if factory is None:
        registered = ", ".join(sorted(BUILTIN_BACKENDS))
        raise UnknownStorageBackendError(
            f"STORAGE_BACKEND={settings.STORAGE_BACKEND!r} is not registered "
            f"(registered: {registered}). S3-compatible storage arrives in M10."
        )
    return factory(settings)

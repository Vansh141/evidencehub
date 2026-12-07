"""Blob storage abstraction. Local filesystem in development; S3 can be added later.

URIs are opaque strings owned by the backend (`local://<relative path>` or
`s3://bucket/key`), so documents remember where their bytes live even if the
default backend changes.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Protocol

from evidencehub.config import get_settings


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> str: ...
    def read(self, uri: str) -> bytes: ...
    def delete(self, uri: str) -> None: ...


class LocalStorage:
    scheme = "local://"

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        # Defense against path traversal: everything must stay inside root.
        if self.root not in path.parents and path != self.root:
            raise ValueError("Storage key escapes the storage root")
        return path

    def save(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return f"{self.scheme}{key}"

    def read(self, uri: str) -> bytes:
        return self._path(self._key(uri)).read_bytes()

    def delete(self, uri: str) -> None:
        path = self._path(self._key(uri))
        path.unlink(missing_ok=True)
        # Clean up empty per-document directories.
        for parent in path.parents:
            if parent == self.root:
                break
            try:
                parent.rmdir()
            except OSError:
                break

    def _key(self, uri: str) -> str:
        if not uri.startswith(self.scheme):
            raise ValueError(f"Not a local storage URI: {uri}")
        return uri[len(self.scheme) :]


class S3Storage:  # pragma: no cover - placeholder for production
    """Placeholder showing the seam for S3. Implement with boto3 when needed."""

    def __init__(self) -> None:
        raise NotImplementedError(
            "STORAGE_BACKEND=s3 is not implemented yet; use STORAGE_BACKEND=local."
        )

    def save(self, key: str, data: bytes) -> str:
        raise NotImplementedError

    def read(self, uri: str) -> bytes:
        raise NotImplementedError

    def delete(self, uri: str) -> None:
        raise NotImplementedError


@lru_cache
def get_storage() -> Storage:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return S3Storage()
    return LocalStorage(settings.storage_dir)

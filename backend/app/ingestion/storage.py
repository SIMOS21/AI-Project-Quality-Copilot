"""Local raw/bronze storage abstraction."""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path


class StorageOperationError(Exception):
    """Raised when a raw-storage operation cannot be completed safely."""


class LocalRawStorage:
    """Filesystem implementation replaceable by object storage later."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.temp_root = self.root / ".tmp"
        self.temp_root.mkdir(parents=True, exist_ok=True)

    def create_temporary_path(self) -> Path:
        try:
            fd, value = tempfile.mkstemp(prefix="upload-", suffix=".tmp", dir=self.temp_root)
            os.close(fd)
            return Path(value)
        except OSError as exc:  # pragma: no cover - OS-specific failure
            raise StorageOperationError("Unable to create temporary upload storage.") from exc

    def relative_version_path(
        self,
        *,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
        version_number: int,
        extension: str,
    ) -> Path:
        return (
            Path(str(project_id))
            / str(document_id)
            / f"v{version_number:04d}"
            / f"source{extension}"
        )

    def resolve_relative(self, relative_path: str | Path) -> Path:
        candidate = (self.root / Path(relative_path)).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise StorageOperationError("Stored path falls outside raw storage.") from exc
        return candidate

    def move_into_storage(self, temporary_path: Path, relative_path: Path) -> Path:
        destination = self.resolve_relative(relative_path)
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary_path, destination)
            return destination
        except OSError as exc:
            raise StorageOperationError("Unable to store uploaded file.") from exc

    def open_for_read(self, relative_path: str | Path):  # type: ignore[no-untyped-def]
        path = self.resolve_relative(relative_path)
        if not path.is_file():
            raise StorageOperationError("Stored file is unavailable.")
        return path.open("rb")

    def remove_if_exists(self, path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            return

    def remove_relative_if_exists(self, relative_path: str | Path) -> None:
        try:
            path = self.resolve_relative(relative_path)
            path.unlink(missing_ok=True)
            self._remove_empty_parents(path.parent)
        except (OSError, StorageOperationError):
            return

    def _remove_empty_parents(self, path: Path) -> None:
        while path != self.root and path != self.temp_root:
            try:
                path.rmdir()
            except OSError:
                break
            path = path.parent

    def reset_for_tests(self) -> None:
        """Remove storage content. Intended only for temporary test roots."""
        if self.root.exists():
            shutil.rmtree(self.root)

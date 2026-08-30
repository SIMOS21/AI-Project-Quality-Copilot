"""Secure browser file-upload connector."""

from __future__ import annotations

from typing import BinaryIO

from app.ingestion.security import FileSecurityScanner
from app.ingestion.storage import LocalRawStorage
from app.ingestion.validation import (
    UploadLimits,
    ValidatedUpload,
    normalize_filename,
    stream_to_temporary_file,
    validate_content,
)


class FileUploadConnector:
    """Stream, hash, validate, security-scan, and stage an uploaded file."""

    def __init__(
        self,
        storage: LocalRawStorage,
        limits: UploadLimits,
        security_scanner: FileSecurityScanner,
    ) -> None:
        self.storage = storage
        self.limits = limits
        self.security_scanner = security_scanner

    def ingest(self, *, filename: str, source_file: BinaryIO) -> ValidatedUpload:
        display_filename, extension = normalize_filename(filename)
        temporary_path = self.storage.create_temporary_path()
        try:
            size_bytes, checksum = stream_to_temporary_file(
                source_file,
                temporary_path,
                max_size_bytes=self.limits.max_size_bytes,
            )
            mime_type = validate_content(temporary_path, extension, self.limits)
            security = self.security_scanner.scan(
                path=temporary_path,
                extension=extension,
                mime_type=mime_type,
                checksum_sha256=checksum,
            )
            return ValidatedUpload(
                temporary_path=temporary_path,
                display_filename=display_filename,
                extension=extension,
                mime_type=mime_type,
                size_bytes=size_bytes,
                checksum_sha256=checksum,
                security_status=security.status,
                security_report=security.report,
            )
        except Exception:
            self.storage.remove_if_exists(temporary_path)
            raise

    def cleanup(self, temporary_path):  # type: ignore[no-untyped-def]
        self.storage.remove_if_exists(temporary_path)

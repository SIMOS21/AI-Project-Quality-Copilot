"""Streaming upload validation and minimal metadata normalization."""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO


class UploadValidationError(Exception):
    """Safe validation error suitable for API and ingestion-event reporting."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.safe_message = message


@dataclass(frozen=True)
class UploadLimits:
    max_size_bytes: int
    max_archive_entries: int
    max_archive_uncompressed_bytes: int


@dataclass(frozen=True)
class ValidatedUpload:
    temporary_path: Path
    display_filename: str
    extension: str
    mime_type: str
    size_bytes: int
    checksum_sha256: str
    security_status: str
    security_report: dict[str, object]


_SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".txt"}
_MACRO_EXTENSIONS = {".docm", ".xlsm"}
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize_filename(filename: str | None) -> tuple[str, str]:
    """Return a display-safe basename and lowercase extension.

    The basename is metadata only; it is never used to build the storage path.
    Both Windows and POSIX separators are handled.
    """
    raw = (filename or "").replace("\\", "/")
    raw = "".join("_" if ord(char) < 32 or ord(char) == 127 else char for char in raw)
    basename = raw.strip().rsplit("/", maxsplit=1)[-1].strip()
    if not basename:
        raise UploadValidationError("UNSUPPORTED_FILE_TYPE", "A filename is required.")
    if len(basename) > 255:
        basename = basename[-255:]
    extension = Path(basename).suffix.lower()
    if extension in _MACRO_EXTENSIONS:
        raise UploadValidationError(
            "UNSUPPORTED_FILE_TYPE", "Macro-enabled Office files are not supported."
        )
    if extension not in _SUPPORTED_EXTENSIONS:
        raise UploadValidationError("UNSUPPORTED_FILE_TYPE", "Unsupported file type.")
    return basename, extension


def stream_to_temporary_file(
    source: BinaryIO,
    destination: Path,
    *,
    max_size_bytes: int,
    chunk_size: int = 1024 * 1024,
) -> tuple[int, str]:
    """Stream upload bytes to disk while enforcing size and calculating SHA-256."""
    digest = hashlib.sha256()
    total = 0
    try:
        with destination.open("wb") as output:
            while True:
                chunk = source.read(chunk_size)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_size_bytes:
                    raise UploadValidationError(
                        "FILE_TOO_LARGE", "The uploaded file exceeds the configured size limit."
                    )
                digest.update(chunk)
                output.write(chunk)
    except UploadValidationError:
        destination.unlink(missing_ok=True)
        raise
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise UploadValidationError(
            "STORAGE_OPERATION_FAILED", "The upload could not be stored safely."
        ) from exc

    if total == 0:
        destination.unlink(missing_ok=True)
        raise UploadValidationError("EMPTY_FILE", "Empty files are not accepted.")
    return total, digest.hexdigest()


def _unsafe_archive_name(name: str) -> bool:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    return path.is_absolute() or ".." in path.parts or bool(path.parts and ":" in path.parts[0])


def _validate_office_archive(
    path: Path,
    *,
    required_member: str,
    limits: UploadLimits,
) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > limits.max_archive_entries:
                raise UploadValidationError(
                    "ARCHIVE_LIMIT_EXCEEDED", "The Office archive contains too many entries."
                )
            total_uncompressed = 0
            names: set[str] = set()
            for info in infos:
                names.add(info.filename)
                if _unsafe_archive_name(info.filename):
                    raise UploadValidationError(
                        "UNSAFE_ARCHIVE_ENTRY", "The Office archive contains an unsafe entry."
                    )
                if info.flag_bits & 0x1:
                    raise UploadValidationError(
                        "INVALID_OFFICE_ARCHIVE", "Encrypted Office archives are not supported."
                    )
                total_uncompressed += info.file_size
                if total_uncompressed > limits.max_archive_uncompressed_bytes:
                    raise UploadValidationError(
                        "ARCHIVE_LIMIT_EXCEEDED", "The Office archive is too large when expanded."
                    )
            if "[Content_Types].xml" not in names or required_member not in names:
                raise UploadValidationError(
                    "INVALID_OFFICE_ARCHIVE", "The file is not a valid supported Office document."
                )
            # Read only tiny mandatory XML headers to ensure the entries are not corrupt.
            for member in ("[Content_Types].xml", required_member):
                with archive.open(member) as stream:
                    stream.read(4096)
    except UploadValidationError:
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise UploadValidationError(
            "INVALID_OFFICE_ARCHIVE", "The file is not a valid supported Office document."
        ) from exc


def _validate_txt(path: Path) -> None:
    try:
        content = path.read_bytes()
        if b"\x00" in content:
            raise UploadValidationError(
                "INVALID_TEXT_ENCODING", "The text file appears to contain binary data."
            )
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UploadValidationError(
            "INVALID_TEXT_ENCODING", "Text files must use valid UTF-8 encoding."
        ) from exc
    except OSError as exc:
        raise UploadValidationError(
            "STORAGE_OPERATION_FAILED", "The uploaded file could not be inspected."
        ) from exc

    if not text.strip():
        raise UploadValidationError("EMPTY_FILE", "Blank text files are not accepted.")
    control_count = len(_CONTROL_CHARACTERS.findall(text))
    if control_count > max(2, len(text) // 100):
        raise UploadValidationError(
            "INVALID_TEXT_ENCODING", "The text file appears to contain binary data."
        )


def validate_content(path: Path, extension: str, limits: UploadLimits) -> str:
    """Validate file structure and return the server-detected MIME type."""
    if extension == ".pdf":
        try:
            with path.open("rb") as stream:
                signature = stream.read(5)
        except OSError as exc:
            raise UploadValidationError(
                "STORAGE_OPERATION_FAILED", "The uploaded file could not be inspected."
            ) from exc
        if signature != b"%PDF-":
            raise UploadValidationError(
                "FILE_SIGNATURE_MISMATCH", "The file content does not match its PDF extension."
            )
        return "application/pdf"

    if extension == ".docx":
        _validate_office_archive(
            path, required_member="word/document.xml", limits=limits
        )
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    if extension == ".xlsx":
        _validate_office_archive(path, required_member="xl/workbook.xml", limits=limits)
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    if extension == ".txt":
        _validate_txt(path)
        return "text/plain"

    raise UploadValidationError("UNSUPPORTED_FILE_TYPE", "Unsupported file type.")

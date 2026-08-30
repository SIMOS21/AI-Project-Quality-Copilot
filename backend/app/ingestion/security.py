"""Content-security inspection for staged document uploads.

The scanner runs while the file is still in temporary/quarantine storage. It
combines deterministic structural checks with an optional ClamAV INSTREAM scan.
No filename supplied by the client is used as a storage path.
"""

from __future__ import annotations

import re
import socket
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.ingestion.validation import UploadValidationError


@dataclass(frozen=True)
class FileSecurityScanResult:
    """Safe, serializable result persisted with the document version."""

    status: str
    report: dict[str, Any]


_REJECTED_PDF_MARKERS = (
    b"/JavaScript",
    b"/JS",
    b"/Launch",
    b"/EmbeddedFile",
    b"/RichMedia",
)
_WARNING_PDF_MARKERS = (b"/OpenAction", b"/AA", b"/XFA")
_REJECTED_ARCHIVE_PARTS = (
    "vbaproject.bin",
    "/activex/",
    "/embeddings/",
    "/oleobject",
)
_EXECUTABLE_ARCHIVE_EXTENSIONS = {
    ".exe",
    ".dll",
    ".com",
    ".bat",
    ".cmd",
    ".ps1",
    ".vbs",
    ".js",
    ".jar",
    ".scr",
    ".msi",
}
_EXTERNAL_RELATIONSHIP_RE = re.compile(
    rb"TargetMode\s*=\s*['\"]External['\"]", re.IGNORECASE
)
_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"developer\s+message", re.IGNORECASE),
    re.compile(r"exfiltrat(e|ion).*secret", re.IGNORECASE),
    re.compile(r"act\s+as\s+(the\s+)?system", re.IGNORECASE),
)


class FileSecurityScanner:
    """Inspect staged files before they are accepted into raw storage."""

    def __init__(
        self,
        *,
        enabled: bool,
        max_inspection_bytes: int,
        clamav_mode: str,
        clamav_host: str,
        clamav_port: int,
        clamav_timeout_seconds: float,
    ) -> None:
        self.enabled = enabled
        self.max_inspection_bytes = max_inspection_bytes
        self.clamav_mode = clamav_mode.strip().lower()
        self.clamav_host = clamav_host
        self.clamav_port = clamav_port
        self.clamav_timeout_seconds = clamav_timeout_seconds
        if self.clamav_mode not in {"disabled", "optional", "required"}:
            raise ValueError("clamav_mode must be disabled, optional, or required")

    def scan(
        self,
        *,
        path: Path,
        extension: str,
        mime_type: str,
        checksum_sha256: str,
    ) -> FileSecurityScanResult:
        checks: list[str] = ["streamed_size_limit", "sha256", "signature_and_structure"]
        warnings: list[str] = []
        report: dict[str, Any] = {
            "scanner_version": "secure-upload-v1",
            "checksum_sha256": checksum_sha256,
            "mime_type_detected": mime_type,
            "extension": extension,
            "checks": checks,
            "warnings": warnings,
            "content_trusted": False,
        }

        if not self.enabled:
            report["scanner"] = "disabled"
            report["verdict"] = "warning"
            warnings.append("Le scanner de sécurité applicatif est désactivé.")
            return FileSecurityScanResult(status="warning", report=report)

        if extension == ".pdf":
            self._inspect_pdf(path, checks, warnings)
        elif extension in {".docx", ".xlsx"}:
            self._inspect_office(path, checks, warnings)
        elif extension == ".txt":
            self._inspect_text(path, checks, warnings)

        clamav = self._scan_clamav(path)
        report["clamav"] = clamav
        if clamav["status"] == "unavailable":
            warnings.append("ClamAV indisponible : contrôles structurels appliqués uniquement.")
        elif clamav["status"] == "clean":
            checks.append("clamav_malware_scan")

        status = "warning" if warnings else "safe"
        report["verdict"] = status
        return FileSecurityScanResult(status=status, report=report)

    def _read_prefix(self, path: Path) -> bytes:
        try:
            with path.open("rb") as stream:
                return stream.read(self.max_inspection_bytes)
        except OSError as exc:
            raise UploadValidationError(
                "SECURITY_INSPECTION_FAILED",
                "The uploaded file could not be inspected safely.",
            ) from exc

    def _inspect_pdf(self, path: Path, checks: list[str], warnings: list[str]) -> None:
        content = self._read_prefix(path)
        lowered = content.lower()
        rejected = [
            marker.decode("ascii", errors="ignore")
            for marker in _REJECTED_PDF_MARKERS
            if marker.lower() in lowered
        ]
        if rejected:
            raise UploadValidationError(
                "UNSAFE_ACTIVE_CONTENT",
                "PDF files containing scripts, embedded files, launch actions, "
                "or rich media are rejected.",
            )
        warning_markers = [
            marker.decode("ascii", errors="ignore")
            for marker in _WARNING_PDF_MARKERS
            if marker.lower() in lowered
        ]
        if warning_markers:
            warnings.append(
                "Le PDF contient des actions ou formulaires actifs neutralisés "
                "par le traitement en lecture seule."
            )
        checks.append("pdf_active_content_scan")

    def _inspect_office(self, path: Path, checks: list[str], warnings: list[str]) -> None:
        try:
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
                lowered_names = [name.replace("\\", "/").lower() for name in names]
                for name in lowered_names:
                    if any(part in f"/{name}" for part in _REJECTED_ARCHIVE_PARTS):
                        raise UploadValidationError(
                            "UNSAFE_ACTIVE_CONTENT",
                            "Office files containing macros, ActiveX, OLE, or "
                            "embedded objects are rejected.",
                        )
                    suffix = Path(name).suffix.lower()
                    if suffix in _EXECUTABLE_ARCHIVE_EXTENSIONS:
                        raise UploadValidationError(
                            "UNSAFE_EMBEDDED_FILE",
                            "The Office file contains an embedded executable or script.",
                        )

                external_relationships = 0
                inspected_relationship_bytes = 0
                for info in archive.infolist():
                    normalized = info.filename.replace("\\", "/").lower()
                    if not normalized.endswith(".rels"):
                        continue
                    with archive.open(info) as stream:
                        remaining = max(
                            0, self.max_inspection_bytes - inspected_relationship_bytes
                        )
                        if remaining <= 0:
                            break
                        payload = stream.read(min(info.file_size, remaining))
                    inspected_relationship_bytes += len(payload)
                    external_relationships += len(
                        _EXTERNAL_RELATIONSHIP_RE.findall(payload)
                    )
                if external_relationships:
                    warnings.append(
                        f"{external_relationships} relation(s) externe(s) "
                        "détectée(s) ; elles ne sont pas suivies pendant "
                        "l’extraction."
                    )
        except UploadValidationError:
            raise
        except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise UploadValidationError(
                "SECURITY_INSPECTION_FAILED",
                "The Office file could not be inspected safely.",
            ) from exc
        checks.append("office_active_content_scan")

    def _inspect_text(self, path: Path, checks: list[str], warnings: list[str]) -> None:
        content = self._read_prefix(path)
        text = content.decode("utf-8", errors="ignore")
        if any(pattern.search(text) for pattern in _PROMPT_INJECTION_PATTERNS):
            warnings.append(
                "Le texte contient des formulations proches d’une injection "
                "de prompt ; il sera traité comme donnée non fiable."
            )
        checks.append("prompt_injection_heuristic")

    def _scan_clamav(self, path: Path) -> dict[str, Any]:
        if self.clamav_mode == "disabled":
            return {"mode": "disabled", "status": "not_requested"}

        try:
            with socket.create_connection(
                (self.clamav_host, self.clamav_port),
                timeout=self.clamav_timeout_seconds,
            ) as sock:
                sock.settimeout(self.clamav_timeout_seconds)
                sock.sendall(b"zINSTREAM\0")
                with path.open("rb") as source:
                    while True:
                        chunk = source.read(64 * 1024)
                        if not chunk:
                            break
                        sock.sendall(struct.pack("!I", len(chunk)))
                        sock.sendall(chunk)
                sock.sendall(struct.pack("!I", 0))
                response = bytearray()
                while len(response) < 16_384:
                    payload = sock.recv(4096)
                    if not payload:
                        break
                    response.extend(payload)
                    if b"\0" in payload or b"\n" in payload:
                        break
        except (OSError, TimeoutError) as exc:
            if self.clamav_mode == "required":
                raise UploadValidationError(
                    "SECURITY_SCANNER_UNAVAILABLE",
                    "The mandatory malware scanner is unavailable; the upload was rejected.",
                ) from exc
            return {"mode": self.clamav_mode, "status": "unavailable"}

        result = bytes(response).decode("utf-8", errors="replace").strip("\x00\r\n ")
        if "FOUND" in result:
            signature = result.split(":", maxsplit=1)[-1].replace("FOUND", "").strip()
            raise UploadValidationError(
                "MALWARE_DETECTED",
                "The uploaded file was rejected by the malware scanner "
                f"({signature or 'malware detected'}).",
            )
        if not result.endswith("OK"):
            if self.clamav_mode == "required":
                raise UploadValidationError(
                    "SECURITY_SCAN_FAILED",
                    "The mandatory malware scan did not return a valid clean result.",
                )
            return {
                "mode": self.clamav_mode,
                "status": "unavailable",
                "response": result[:200],
            }
        return {"mode": self.clamav_mode, "status": "clean"}

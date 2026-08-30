import { ApiError } from "@/lib/api/client";

const secureUploadMessages: Record<string, string> = {
  FILE_TOO_LARGE: "Le fichier dépasse la taille maximale autorisée.",
  EMPTY_FILE: "Le fichier est vide.",
  UNSUPPORTED_FILE_TYPE: "Format refusé. Utilisez PDF, DOCX, XLSX ou TXT.",
  FILE_SIGNATURE_MISMATCH: "L’extension du fichier ne correspond pas à son contenu réel.",
  INVALID_OFFICE_ARCHIVE: "Le document Office est invalide ou endommagé.",
  INVALID_TEXT_ENCODING: "Le fichier texte n’est pas un document UTF-8 lisible.",
  UNSAFE_ARCHIVE_ENTRY: "Le document contient un chemin d’archive dangereux.",
  ARCHIVE_LIMIT_EXCEEDED: "L’archive dépasse les limites de sécurité autorisées.",
  UNSAFE_ACTIVE_CONTENT: "Le fichier contient du contenu actif dangereux et a été refusé.",
  UNSAFE_EMBEDDED_FILE: "Le fichier contient un programme ou script intégré et a été refusé.",
  MALWARE_DETECTED: "Le fichier a été identifié comme malveillant et n’a pas été conservé.",
  SECURITY_SCANNER_UNAVAILABLE: "Le scanner obligatoire est indisponible. Le fichier n’a pas été accepté.",
  SECURITY_SCAN_FAILED: "Le contrôle antimalware n’a pas confirmé que le fichier est sain.",
  SECURITY_INSPECTION_FAILED: "Le fichier n’a pas pu être inspecté de manière sûre.",
  STORAGE_OPERATION_FAILED: "Le stockage sécurisé du fichier a échoué.",
};

export function secureUploadError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return secureUploadMessages[error.code] ?? error.message;
  }
  return error instanceof Error ? error.message : fallback;
}

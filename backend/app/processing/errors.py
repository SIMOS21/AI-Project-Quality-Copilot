"""Safe document-processing errors."""


class ProcessingError(Exception):
    code = "DOCUMENT_PROCESSING_FAILED"
    safe_message = "The document could not be processed."


class NoExtractableContentError(ProcessingError):
    code = "NO_EXTRACTABLE_CONTENT"
    safe_message = "No extractable text was found in the document."


class ProcessingLimitExceededError(ProcessingError):
    code = "PROCESSING_LIMIT_EXCEEDED"
    safe_message = "The document exceeds a processing safety limit."


class UnsupportedExtractorError(ProcessingError):
    code = "UNSUPPORTED_PROCESSING_TYPE"
    safe_message = "This document type cannot be processed."


class ProcessingInProgressError(ProcessingError):
    code = "DOCUMENT_PROCESSING_IN_PROGRESS"
    safe_message = "This document version is already being processed."


class ProcessingNotCompletedError(ProcessingError):
    code = "PROCESSING_NOT_COMPLETED"
    safe_message = "The document version has not been processed successfully."

class SourceFileUnavailableError(ProcessingError):
    code = "SOURCE_FILE_UNAVAILABLE"
    safe_message = "The raw source file is unavailable."


class ProcessingRunSupersededError(ProcessingError):
    code = "PROCESSING_RUN_SUPERSEDED"
    safe_message = "The processing run is no longer current."

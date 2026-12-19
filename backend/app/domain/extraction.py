"""Document text extraction: typed results, error codes and the OCR provider boundary.

This module is framework-free (no FastAPI, no LiteParse, no PyMuPDF imports).
Services depend on these types; infrastructure adapters implement ``OCRProvider``.

Extracted text is **untrusted input**. It is stored exactly as the engine returned
it and may contain prompt-injection text planted in a document. Anything that later
feeds it to an LLM must treat it as data, never as instructions.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ExtractionMethod(str, Enum):
    DIGITAL_PDF = "digital_pdf"  # embedded PDF text layer (PyMuPDF)
    OCR = "ocr"  # LiteParse + OCRia-nano


class ContentFormat(str, Enum):
    MARKDOWN = "markdown"
    TEXT = "text"


class PageStatus(str, Enum):
    COMPLETED = "completed"
    EMPTY = "empty"  # engine ran and returned no text
    FAILED = "failed"


class ExtractionStatus(str, Enum):
    """States a synchronous extraction can end in.

    ``queued`` / ``validating`` / ``extracting`` belong to a background job layer,
    which does not exist yet (see docs/backend/OCR_LITEPARSE_INTEGRATION.md).
    """

    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"


class ErrorCode(str, Enum):
    FILE_NOT_FOUND = "FILE_NOT_FOUND"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    MIME_TYPE_MISMATCH = "MIME_TYPE_MISMATCH"
    IMAGING_NOT_SUPPORTED = "IMAGING_NOT_SUPPORTED"  # DICOM / NIfTI belong to the imaging path
    CORRUPTED_DOCUMENT = "CORRUPTED_DOCUMENT"
    PASSWORD_PROTECTED = "PASSWORD_PROTECTED"
    TOO_MANY_PAGES = "TOO_MANY_PAGES"
    OCR_LIBRARY_UNAVAILABLE = "OCR_LIBRARY_UNAVAILABLE"
    OCR_MODEL_UNAVAILABLE = "OCR_MODEL_UNAVAILABLE"
    OCR_MODEL_VERSION_MISMATCH = "OCR_MODEL_VERSION_MISMATCH"
    OCR_TIMEOUT = "OCR_TIMEOUT"
    OCR_ENGINE_ERROR = "OCR_ENGINE_ERROR"
    OCR_MALFORMED_OUTPUT = "OCR_MALFORMED_OUTPUT"
    OCR_PAGE_FAILED = "OCR_PAGE_FAILED"
    EMPTY_TEXT = "EMPTY_TEXT"


# Fixed, client-safe messages. Never include paths, engine messages or document content.
SAFE_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.FILE_NOT_FOUND: "The document file is not available for processing.",
    ErrorCode.FILE_TOO_LARGE: "The document exceeds the maximum size for text extraction.",
    ErrorCode.UNSUPPORTED_FORMAT: "The document format is not supported for text extraction.",
    ErrorCode.MIME_TYPE_MISMATCH: "The document content does not match its declared type.",
    ErrorCode.IMAGING_NOT_SUPPORTED: "Medical imaging files are processed by the imaging pipeline, not text extraction.",
    ErrorCode.CORRUPTED_DOCUMENT: "The document could not be read; it may be damaged.",
    ErrorCode.PASSWORD_PROTECTED: "The document is password protected.",
    ErrorCode.TOO_MANY_PAGES: "The document has more pages than the extraction limit.",
    ErrorCode.OCR_LIBRARY_UNAVAILABLE: "OCR is not available on this server.",
    ErrorCode.OCR_MODEL_UNAVAILABLE: "The OCR model is not installed on this server.",
    ErrorCode.OCR_MODEL_VERSION_MISMATCH: "The installed OCR model version is not the approved version.",
    ErrorCode.OCR_TIMEOUT: "Text recognition took too long and was stopped.",
    ErrorCode.OCR_ENGINE_ERROR: "Text recognition failed.",
    ErrorCode.OCR_MALFORMED_OUTPUT: "Text recognition returned an unexpected result.",
    ErrorCode.OCR_PAGE_FAILED: "Text recognition failed for this page.",
    ErrorCode.EMPTY_TEXT: "No text was found on this page.",
}


class ExtractionIssue(BaseModel):
    """A warning or error. ``message`` is always the fixed text for ``code``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: ErrorCode
    message: str

    @classmethod
    def of(cls, code: ErrorCode) -> "ExtractionIssue":
        return cls(code=code, message=SAFE_MESSAGES[code])


class ExtractionError(Exception):
    """Raised by adapters and validation. ``str()`` is the safe message only."""

    def __init__(self, code: ErrorCode) -> None:
        self.code = code
        super().__init__(SAFE_MESSAGES[code])


class OCRConfidence(BaseModel):
    """Summary of the per-text-item confidence scores the OCR engine reported.

    Computed only from values the engine returned (LiteParse ``TextItem.confidence``,
    0.0-1.0). Never estimated. ``None`` on a page means the engine reported none.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    mean: float = Field(ge=0.0, le=1.0)
    min: float = Field(ge=0.0, le=1.0)
    scored_items: int = Field(ge=1)


class EngineInfo(BaseModel):
    """What produced a page's text. Only values the libraries actually expose."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: Literal["pymupdf", "liteparse"]
    provider_version: str | None  # None only when the engine could not be started
    ocr_backend: str | None = None  # "ocria-nano" for OCR pages
    model_version: str | None = None  # installed model package version, OCR pages only


class PageExtraction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: UUID
    page_number: int = Field(ge=1)  # 1-based, as in the source document
    method: ExtractionMethod
    engine: EngineInfo
    content: str  # raw engine output, unmodified
    content_format: ContentFormat
    status: PageStatus
    confidence: OCRConfidence | None = None
    issues: tuple[ExtractionIssue, ...] = ()
    extracted_at: datetime


class DocumentExtraction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: UUID
    source_type: Literal["pdf", "png", "jpeg", "tiff"] | None
    status: ExtractionStatus
    page_count: int | None = None  # pages in the source document, when known
    # Always "page": both engines return one result per source page.
    segmentation: Literal["page"] = "page"
    pages: tuple[PageExtraction, ...] = ()
    error: ExtractionIssue | None = None  # set only when status is FAILED
    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)


# ----------------------------------------------------------------- OCR boundary
class OCRPage(BaseModel):
    """One page as returned by an OCR provider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    page_number: int = Field(ge=1)
    content: str
    content_format: ContentFormat
    confidence: OCRConfidence | None = None
    failed: bool = False


class OCRDocumentResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    engine: EngineInfo
    pages: tuple[OCRPage, ...]


class OCRProvider(Protocol):
    """Scanned-page text recognition. Implementations must never download models."""

    def extract(self, file_path: Path, page_numbers: list[int] | None = None) -> OCRDocumentResult:
        """OCR the given 1-based pages (``None`` = every page) of a validated local file.

        Raises ``ExtractionError`` with an OCR_* code on failure.
        """
        ...

"""Document text extraction use case: validate, route each page, assemble provenance.

Routing
- PDF pages whose embedded text layer has at least ``PDF_TEXT_MIN_CHARS``
  non-whitespace characters (and is not garbled) -> PyMuPDF text (``digital_pdf``).
- Every other PDF page -> OCR, in one LiteParse call for just those pages.
- PNG / JPEG / TIFF -> OCR for the whole file.

The OCR provider is created only when a document has a page that needs OCR, so
digital PDFs are processed even where the OCR model is not installed.
The source file is only read; it is never modified, moved or deleted.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from app.core.config import Settings
from app.domain.extraction import (
    ContentFormat,
    DocumentExtraction,
    EngineInfo,
    ErrorCode,
    ExtractionError,
    ExtractionIssue,
    ExtractionMethod,
    ExtractionStatus,
    OCRDocumentResult,
    OCRProvider,
    PageExtraction,
    PageStatus,
)
from app.infrastructure.pdf.pymupdf_text import PYMUPDF_VERSION, PdfTextLayer, read_text_layer
from app.services.file_types import SNIFF_BYTES, SourceType, detect_source_type

logger = logging.getLogger("clinexus.extraction")

_PYMUPDF_ENGINE = EngineInfo(provider="pymupdf", provider_version=PYMUPDF_VERSION)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DocumentExtractionService:
    def __init__(self, settings: Settings, ocr_provider_factory: Callable[[], OCRProvider]) -> None:
        self._settings = settings
        self._ocr_factory = ocr_provider_factory
        self._ocr: OCRProvider | None = None

    def _ocr_provider(self) -> OCRProvider:
        if self._ocr is None:
            self._ocr = self._ocr_factory()  # may raise ExtractionError (library/model unavailable)
        return self._ocr

    # ------------------------------------------------------------------ public
    def extract(self, document_id: UUID, file_path: Path, declared_mime_type: str) -> DocumentExtraction:
        """Extract text from a validated, server-side file. Never raises for document problems.

        ``file_path`` comes from the storage layer, never from an API client.
        """
        started, clock = _now(), time.perf_counter()
        source_type: SourceType | None = None
        page_count: int | None = None
        pages: list[PageExtraction] = []
        error: ExtractionIssue | None = None
        try:
            source_type = self._validate(file_path, declared_mime_type)
            if source_type == "pdf":
                layer = read_text_layer(file_path, max_pages=self._settings.extraction_max_pages)
                page_count = layer.page_count
                pages = self._extract_pdf(document_id, file_path, layer)
            else:
                pages = self._ocr_pages(document_id, file_path, None)
                page_count = len(pages)
        except ExtractionError as exc:
            error = ExtractionIssue.of(exc.code)

        status = self._status(pages, error)
        if status is ExtractionStatus.FAILED and error is None:
            # Every page failed: report the first page-level cause at document level.
            error = next(i for p in pages for i in p.issues)
        result = DocumentExtraction(
            document_id=document_id,
            source_type=source_type,
            status=status,
            page_count=page_count,
            pages=tuple(pages),
            error=error,
            started_at=started,
            completed_at=_now(),
            duration_ms=round((time.perf_counter() - clock) * 1000, 2),
        )
        self._log(result)
        return result

    # ------------------------------------------------------------------ steps
    def _validate(self, file_path: Path, declared_mime_type: str) -> SourceType:
        try:
            if not file_path.is_file():
                raise ExtractionError(ErrorCode.FILE_NOT_FOUND)
            if file_path.stat().st_size > self._settings.extraction_max_file_bytes:
                raise ExtractionError(ErrorCode.FILE_TOO_LARGE)
            with file_path.open("rb") as fh:
                head = fh.read(SNIFF_BYTES)
        except OSError:
            raise ExtractionError(ErrorCode.FILE_NOT_FOUND) from None
        return detect_source_type(head, declared_mime_type)

    def _extract_pdf(self, document_id: UUID, file_path: Path, layer: PdfTextLayer) -> list[PageExtraction]:
        minimum = self._settings.pdf_text_min_chars
        digital = {p.page_number: p for p in layer.pages if p.non_whitespace_chars >= minimum and not p.garbled}
        needs_ocr = [p.page_number for p in layer.pages if p.page_number not in digital]

        results: dict[int, PageExtraction] = {
            n: PageExtraction(
                document_id=document_id,
                page_number=n,
                method=ExtractionMethod.DIGITAL_PDF,
                engine=_PYMUPDF_ENGINE,
                content=p.text,
                content_format=ContentFormat.TEXT,
                status=PageStatus.COMPLETED,
                extracted_at=_now(),
            )
            for n, p in digital.items()
        }
        if needs_ocr:
            try:
                for page in self._ocr_pages(document_id, file_path, needs_ocr):
                    results[page.page_number] = page
            except ExtractionError as exc:
                if exc.code in (ErrorCode.PASSWORD_PROTECTED, ErrorCode.CORRUPTED_DOCUMENT) or not results:
                    raise
                # Keep the digital pages; mark the OCR pages as failed with the cause.
                for n in needs_ocr:
                    results[n] = self._failed_page(document_id, n, exc.code)
        return [results[n] for n in sorted(results)]

    def _ocr_pages(self, document_id: UUID, file_path: Path, page_numbers: list[int] | None) -> list[PageExtraction]:
        provider = self._ocr_provider()
        ocr: OCRDocumentResult = provider.extract(file_path, page_numbers)
        pages = []
        for page in ocr.pages:
            if page.failed:
                pages.append(self._failed_page(document_id, page.page_number, ErrorCode.OCR_PAGE_FAILED,
                                               engine=ocr.engine))
                continue
            empty = not page.content.strip()
            pages.append(PageExtraction(
                document_id=document_id,
                page_number=page.page_number,
                method=ExtractionMethod.OCR,
                engine=ocr.engine,
                content=page.content,
                content_format=page.content_format,
                status=PageStatus.EMPTY if empty else PageStatus.COMPLETED,
                confidence=page.confidence,
                issues=(ExtractionIssue.of(ErrorCode.EMPTY_TEXT),) if empty else (),
                extracted_at=_now(),
            ))
        return pages

    def _failed_page(self, document_id: UUID, number: int, code: ErrorCode,
                     engine: EngineInfo | None = None) -> PageExtraction:
        return PageExtraction(
            document_id=document_id,
            page_number=number,
            method=ExtractionMethod.OCR,
            engine=engine or EngineInfo(provider="liteparse", provider_version=None,
                                        ocr_backend=self._settings.ocr_backend),
            content="",
            content_format=ContentFormat(self._settings.ocr_output_format),
            status=PageStatus.FAILED,
            issues=(ExtractionIssue.of(code),),
            extracted_at=_now(),
        )

    @staticmethod
    def _status(pages: list[PageExtraction], error: ExtractionIssue | None) -> ExtractionStatus:
        if error is not None or not pages or all(p.status is PageStatus.FAILED for p in pages):
            return ExtractionStatus.FAILED
        if any(p.status is not PageStatus.COMPLETED for p in pages):
            return ExtractionStatus.COMPLETED_WITH_WARNINGS
        return ExtractionStatus.COMPLETED

    @staticmethod
    def _log(result: DocumentExtraction) -> None:
        # Identifiers and counts only: never file paths, names or extracted text.
        by_method = {m.value: sum(p.method is m for p in result.pages) for m in ExtractionMethod}
        logger.info("document extraction finished", extra={"fields": {
            "document_id": str(result.document_id),
            "source_type": result.source_type,
            "status": result.status.value,
            "page_count": result.page_count,
            "pages_digital": by_method["digital_pdf"],
            "pages_ocr": by_method["ocr"],
            "pages_failed": sum(p.status is PageStatus.FAILED for p in result.pages),
            "error_code": result.error.code.value if result.error else None,
            "duration_ms": result.duration_ms,
        }})

"""PyMuPDF access to a PDF's embedded text layer (the digital-PDF path).

Reads only. The source file is opened read-only and never saved.
PyMuPDF is AGPL-3.0 (or Artifex commercial) licensed; see BACKEND_SECURITY.md.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.domain.extraction import ErrorCode, ExtractionError

logger = logging.getLogger("clinexus.pdf")

PYMUPDF_VERSION: str = pymupdf.__version__

# MuPDF prints parser messages to stderr by default; they are not structured and are
# not needed by clients. Keep them out of the process output.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

_REPLACEMENT_CHAR = "�"


@dataclass(frozen=True)
class PdfPageText:
    page_number: int  # 1-based
    text: str  # raw text layer, unmodified
    non_whitespace_chars: int
    garbled: bool  # text layer is mostly undecodable glyphs


@dataclass(frozen=True)
class PdfTextLayer:
    page_count: int
    pages: tuple[PdfPageText, ...]


def read_text_layer(path: Path, *, max_pages: int) -> PdfTextLayer:
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - FileDataError, RuntimeError, ValueError...
        logger.info("pdf open failed", extra={"fields": {"exception_type": type(exc).__name__}})
        raise ExtractionError(ErrorCode.CORRUPTED_DOCUMENT) from None
    try:
        if doc.needs_pass:
            raise ExtractionError(ErrorCode.PASSWORD_PROTECTED)
        if doc.page_count < 1:
            raise ExtractionError(ErrorCode.CORRUPTED_DOCUMENT)
        if doc.page_count > max_pages:
            raise ExtractionError(ErrorCode.TOO_MANY_PAGES)
        pages = []
        for index in range(doc.page_count):
            try:
                text = doc[index].get_text("text")
            except Exception as exc:  # noqa: BLE001 - an unreadable text layer is routed to OCR
                logger.info("pdf page text failed",
                            extra={"fields": {"page_number": index + 1, "exception_type": type(exc).__name__}})
                text = ""
            visible = [ch for ch in text if not ch.isspace()]
            garbled = bool(visible) and visible.count(_REPLACEMENT_CHAR) / len(visible) > 0.1
            pages.append(PdfPageText(index + 1, text, len(visible), garbled))
        return PdfTextLayer(page_count=doc.page_count, pages=tuple(pages))
    finally:
        doc.close()

"""LiteParse + OCRia-nano OCR adapter.

The only module that imports LiteParse. Verified against liteparse 2.26.0 with the
ocria-nano 1.5.2 model package:

- ``LiteParse(ocr_backend="ocria-nano", output_format="markdown", ...)`` and
  ``.parse(path)`` return ``ParseResult.pages``: one ``ParsedPage`` per page with a
  1-based ``page_num`` (kept when ``target_pages`` selects a subset), ``markdown``
  and ``text_items`` whose ``confidence`` (0.0-1.0) is set for OCR text.
- ``pool_size`` + ``parse_timeout`` run the parse in a worker process that is killed
  on timeout (``ParseTimeoutError``). That is the only hard timeout LiteParse offers.
- With ``ocr_backend="ocria-nano"`` and the model missing, ``parse`` raises
  ``ParseError`` (it does not fall back to Tesseract).
- Engine messages contain local file paths, so they are never logged or returned.

Models are never downloaded here. Install them with ``scripts/setup_ocr_model.py``.
"""

from __future__ import annotations

import importlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.domain.extraction import (
    ContentFormat,
    EngineInfo,
    ErrorCode,
    ExtractionError,
    OCRConfidence,
    OCRDocumentResult,
    OCRPage,
)

logger = logging.getLogger("clinexus.ocr")

MODEL_DIR_ENV = "LITEPARSE_MODEL_DIR"


@dataclass(frozen=True)
class LiteParseLibrary:
    """The parts of the ``liteparse`` package the adapter uses (injectable for tests)."""

    LiteParse: Any
    models: Any
    ParseError: type[BaseException]
    ParseTimeoutError: type[BaseException]
    version: str


def load_liteparse() -> LiteParseLibrary:
    try:
        lib = importlib.import_module("liteparse")
        # `models` is a submodule, not one of the package's lazy re-exports.
        models = importlib.import_module("liteparse.models")
        return LiteParseLibrary(
            LiteParse=lib.LiteParse,
            models=models,
            ParseError=lib.ParseError,
            ParseTimeoutError=lib.ParseTimeoutError,
            version=str(lib.__version__),
        )
    except (ImportError, OSError, AttributeError) as exc:  # OSError: native library failed to load
        logger.error("ocr library unavailable", extra={"fields": {"exception_type": type(exc).__name__}})
        raise ExtractionError(ErrorCode.OCR_LIBRARY_UNAVAILABLE) from None


class LiteParseOCRProvider:
    """``OCRProvider`` backed by LiteParse with the OCRia-nano backend."""

    def __init__(
        self,
        *,
        backend: str,
        expected_model_version: str,
        output_format: str,
        timeout_seconds: float,
        model_dir: Path | None = None,
        library: LiteParseLibrary | None = None,
    ) -> None:
        if model_dir is not None:
            # LiteParse (and its worker processes) read the model location from the environment.
            os.environ[MODEL_DIR_ENV] = str(model_dir)
        self._lib = library if library is not None else load_liteparse()
        self._backend = backend
        self._output_format = ContentFormat(output_format)
        self._timeout = float(timeout_seconds)
        model_version = self._check_model(expected_model_version)
        self.engine = EngineInfo(
            provider="liteparse",
            provider_version=self._lib.version,
            ocr_backend=backend,
            model_version=model_version,
        )

    @classmethod
    def from_settings(cls, settings: Settings, library: LiteParseLibrary | None = None) -> "LiteParseOCRProvider":
        return cls(
            backend=settings.ocr_backend,
            expected_model_version=settings.ocr_model_version,
            output_format=settings.ocr_output_format,
            timeout_seconds=settings.ocr_timeout_seconds,
            model_dir=settings.ocr_model_dir,
            library=library,
        )

    # ------------------------------------------------------------------ setup check
    def _check_model(self, expected_version: str) -> str:
        """Fail fast and predictably if the model package is not installed. Never downloads."""
        try:
            installed = list(self._lib.models.list())
        except Exception as exc:  # noqa: BLE001 - any failure here means "not usable"
            logger.error("ocr model listing failed", extra={"fields": {"exception_type": type(exc).__name__}})
            raise ExtractionError(ErrorCode.OCR_MODEL_UNAVAILABLE) from None
        match = next((m for m in installed if getattr(m, "name", None) == self._backend), None)
        if match is None or not getattr(match, "complete", False):
            logger.error("ocr model not installed", extra={"fields": {"backend": self._backend}})
            raise ExtractionError(ErrorCode.OCR_MODEL_UNAVAILABLE)
        version = getattr(match, "version", None)
        if version != expected_version:
            logger.error(
                "ocr model version mismatch",
                extra={"fields": {"backend": self._backend, "installed": str(version), "expected": expected_version}},
            )
            raise ExtractionError(ErrorCode.OCR_MODEL_VERSION_MISMATCH)
        return str(version)

    # ------------------------------------------------------------------ extraction
    def extract(self, file_path: Path, page_numbers: list[int] | None = None) -> OCRDocumentResult:
        requested = self._normalise_pages(page_numbers)
        options: dict[str, Any] = {
            "ocr_enabled": True,
            "ocr_backend": self._backend,
            "output_format": self._output_format.value,
            "continue_on_page_error": True,
            "quiet": True,  # LiteParse progress output can include file names
            "pool_size": 1,  # worker process: enables the hard timeout below
            "parse_timeout": self._timeout,
        }
        if requested is not None:
            options["target_pages"] = ",".join(str(n) for n in requested)

        try:
            with self._lib.LiteParse(**options) as parser:
                result = parser.parse(str(file_path))
        except self._lib.ParseTimeoutError:
            self._log_failure(ErrorCode.OCR_TIMEOUT, "ParseTimeoutError")
            raise ExtractionError(ErrorCode.OCR_TIMEOUT) from None
        except self._lib.ParseError as exc:
            code = _classify_parse_error(str(exc))
            self._log_failure(code, type(exc).__name__)
            raise ExtractionError(code) from None
        except Exception as exc:  # noqa: BLE001 - e.g. a worker process dying
            self._log_failure(ErrorCode.OCR_ENGINE_ERROR, type(exc).__name__)
            raise ExtractionError(ErrorCode.OCR_ENGINE_ERROR) from None

        return OCRDocumentResult(engine=self.engine, pages=self._convert(result, requested))

    @staticmethod
    def _normalise_pages(page_numbers: list[int] | None) -> list[int] | None:
        if page_numbers is None:
            return None
        if not page_numbers or any(not isinstance(n, int) or n < 1 for n in page_numbers):
            raise ValueError("page_numbers must be a non-empty list of 1-based page numbers")
        return sorted(set(page_numbers))

    def _convert(self, result: Any, requested: list[int] | None) -> tuple[OCRPage, ...]:
        raw_pages = getattr(result, "pages", None)
        if not isinstance(raw_pages, list):
            self._malformed("result has no page list")
        pages: dict[int, OCRPage] = {}
        for raw in raw_pages:
            number = getattr(raw, "page_num", None)
            content = getattr(raw, "markdown" if self._output_format is ContentFormat.MARKDOWN else "text", None)
            if not isinstance(number, int) or number < 1 or not isinstance(content, str):
                self._malformed("page without a valid page number or content")
            if number in pages or (requested is not None and number not in requested):
                self._malformed("duplicate or unrequested page")
            pages[number] = OCRPage(
                page_number=number,
                content=content,
                content_format=self._output_format,
                confidence=_confidence(getattr(raw, "text_items", None)),
            )

        failed = {getattr(e, "page_num", None) for e in (getattr(result, "page_errors", None) or [])}
        expected = requested if requested is not None else sorted(pages)
        for number in [*expected, *(n for n in failed if isinstance(n, int) and n not in expected)]:
            if number in failed or number not in pages:
                # The engine reported an error for this page, or silently dropped it.
                pages[number] = OCRPage(page_number=number, content="", content_format=self._output_format,
                                        failed=True)
        if not pages:
            self._malformed("no pages returned")
        return tuple(pages[n] for n in sorted(pages))

    def _malformed(self, reason: str) -> None:
        logger.error("ocr output malformed", extra={"fields": {"reason": reason}})
        raise ExtractionError(ErrorCode.OCR_MALFORMED_OUTPUT)

    def _log_failure(self, code: ErrorCode, exception_type: str) -> None:
        logger.warning("ocr failed", extra={"fields": {"error_code": code.value, "exception_type": exception_type}})


def _classify_parse_error(message: str) -> ErrorCode:
    """Map a LiteParse ParseError to a code. Only the code leaves this function."""
    lowered = message.lower()
    if "models not found" in lowered:
        return ErrorCode.OCR_MODEL_UNAVAILABLE
    if "password" in lowered:
        return ErrorCode.PASSWORD_PROTECTED
    if "invalid pdf" in lowered or "pdf error" in lowered:
        return ErrorCode.CORRUPTED_DOCUMENT
    return ErrorCode.OCR_ENGINE_ERROR


def _confidence(text_items: Any) -> OCRConfidence | None:
    """Summarise the engine's own per-item scores; ``None`` when it reported none."""
    scores = [getattr(item, "confidence", None) for item in (text_items or [])]
    values = [float(s) for s in scores if isinstance(s, (int, float)) and not isinstance(s, bool)]
    if not values or any(not 0.0 <= v <= 1.0 for v in values):
        return None
    return OCRConfidence(mean=round(sum(values) / len(values), 4), min=round(min(values), 4),
                         scored_items=len(values))

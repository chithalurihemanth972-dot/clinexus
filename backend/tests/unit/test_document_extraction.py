"""Routing and assembly: real PyMuPDF on synthetic PDFs, a controlled fake OCR provider."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pymupdf
import pytest

from app.core.logging import configure_logging
from app.domain.extraction import (
    ContentFormat,
    EngineInfo,
    ErrorCode,
    ExtractionError,
    ExtractionMethod,
    ExtractionStatus,
    OCRConfidence,
    OCRDocumentResult,
    OCRPage,
    PageStatus,
)
from app.services.document_extraction import DocumentExtractionService
from devtools.synthetic_documents import (
    CLEAN_REPORT,
    TABLE_REPORT,
    SyntheticPage,
    make_digital_pdf,
    make_encrypted_pdf,
    make_mixed_pdf,
    make_png,
    make_scanned_pdf,
)
from tests.conftest import make_settings

ENGINE = EngineInfo(provider="liteparse", provider_version="2.26.0", ocr_backend="ocria-nano", model_version="1.5.2")
OCR_MARKDOWN = "# Discharge Summary\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
DOC_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")


class FakeOCR:
    def __init__(self, content: str = OCR_MARKDOWN, *, raises: ErrorCode | None = None,
                 failed_pages: frozenset[int] = frozenset()) -> None:
        self.content, self.raises, self.failed_pages = content, raises, failed_pages
        self.calls: list[tuple[Path, list[int] | None]] = []

    def extract(self, file_path: Path, page_numbers: list[int] | None = None) -> OCRDocumentResult:
        self.calls.append((file_path, page_numbers))
        if self.raises is not None:
            raise ExtractionError(self.raises)
        numbers = page_numbers or [1]
        return OCRDocumentResult(engine=ENGINE, pages=tuple(
            OCRPage(page_number=n, content="" if n in self.failed_pages else self.content,
                    content_format=ContentFormat.MARKDOWN, failed=n in self.failed_pages,
                    confidence=None if n in self.failed_pages else OCRConfidence(mean=0.97, min=0.9, scored_items=4))
            for n in numbers))


def service(ocr: FakeOCR | None = None, *, factory_error: ErrorCode | None = None, **settings: object):
    calls = {"factory": 0}

    def factory() -> FakeOCR:
        calls["factory"] += 1
        if factory_error is not None:
            raise ExtractionError(factory_error)
        assert ocr is not None, "OCR must not be needed for this document"
        return ocr

    return DocumentExtractionService(make_settings(**settings), factory), calls


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ routing
def test_digital_pdf_uses_pymupdf_and_never_starts_ocr(tmp_path: Path) -> None:
    pdf = make_digital_pdf(tmp_path / "d.pdf", [CLEAN_REPORT, TABLE_REPORT])
    svc, calls = service(None)
    result = svc.extract(DOC_ID, pdf, "application/pdf")
    assert result.status is ExtractionStatus.COMPLETED and result.page_count == 2
    assert calls["factory"] == 0
    for n, p in enumerate(result.pages, start=1):
        assert (p.page_number, p.method, p.engine.provider) == (n, ExtractionMethod.DIGITAL_PDF, "pymupdf")
        assert p.engine.provider_version == pymupdf.__version__ and p.engine.model_version is None
        assert p.confidence is None and p.content_format is ContentFormat.TEXT
    assert "Discharge Summary" in result.pages[0].content
    # raw PyMuPDF text, unmodified
    with pymupdf.open(pdf) as doc:
        assert result.pages[1].content == doc[1].get_text("text")


def test_scanned_pdf_goes_to_ocr(tmp_path: Path) -> None:
    pdf = make_scanned_pdf(tmp_path / "s.pdf", [CLEAN_REPORT, TABLE_REPORT])
    ocr = FakeOCR()
    result = service(ocr)[0].extract(DOC_ID, pdf, "application/pdf")
    assert ocr.calls == [(pdf, [1, 2])]
    assert result.status is ExtractionStatus.COMPLETED
    page = result.pages[0]
    assert page.method is ExtractionMethod.OCR and page.engine == ENGINE
    assert page.content == OCR_MARKDOWN and page.content_format is ContentFormat.MARKDOWN
    assert page.confidence == OCRConfidence(mean=0.97, min=0.9, scored_items=4)
    assert page.document_id == DOC_ID and page.extracted_at.tzinfo is not None


def test_mixed_pdf_routes_per_page(tmp_path: Path) -> None:
    pdf = make_mixed_pdf(tmp_path / "m.pdf", CLEAN_REPORT, TABLE_REPORT)
    ocr = FakeOCR()
    result = service(ocr)[0].extract(DOC_ID, pdf, "application/pdf")
    assert ocr.calls == [(pdf, [2])]
    assert [p.method for p in result.pages] == [ExtractionMethod.DIGITAL_PDF, ExtractionMethod.OCR]


def test_a_few_selectable_characters_do_not_make_a_page_digital(tmp_path: Path) -> None:
    pdf = make_digital_pdf(tmp_path / "short.pdf", [SyntheticPage(lines=("Page 1 of 2",))])
    ocr = FakeOCR()
    result = service(ocr, pdf_text_min_chars=50)[0].extract(DOC_ID, pdf, "application/pdf")
    assert ocr.calls == [(pdf, [1])] and result.pages[0].method is ExtractionMethod.OCR


def test_image_goes_to_ocr_whole_file(tmp_path: Path) -> None:
    png = make_png(tmp_path / "p.png", CLEAN_REPORT, dpi=72)
    ocr = FakeOCR()
    result = service(ocr)[0].extract(DOC_ID, png, "image/png")
    assert ocr.calls == [(png, None)]
    assert result.source_type == "png" and result.page_count == 1 and result.segmentation == "page"


# ------------------------------------------------------------------ outcomes
def test_empty_ocr_output_is_a_warning(tmp_path: Path) -> None:
    pdf = make_scanned_pdf(tmp_path / "s.pdf", [CLEAN_REPORT], dpi=72)
    result = service(FakeOCR(content="  \n"))[0].extract(DOC_ID, pdf, "application/pdf")
    assert result.status is ExtractionStatus.COMPLETED_WITH_WARNINGS
    assert result.pages[0].status is PageStatus.EMPTY
    assert [i.code for i in result.pages[0].issues] == [ErrorCode.EMPTY_TEXT]


def test_failed_ocr_page_is_reported(tmp_path: Path) -> None:
    pdf = make_scanned_pdf(tmp_path / "s.pdf", [CLEAN_REPORT, CLEAN_REPORT], dpi=72)
    result = service(FakeOCR(failed_pages=frozenset({2})))[0].extract(DOC_ID, pdf, "application/pdf")
    assert result.status is ExtractionStatus.COMPLETED_WITH_WARNINGS
    assert result.pages[1].status is PageStatus.FAILED and result.pages[1].confidence is None
    assert result.pages[1].issues[0].code is ErrorCode.OCR_PAGE_FAILED


@pytest.mark.parametrize("code", [ErrorCode.OCR_TIMEOUT, ErrorCode.OCR_ENGINE_ERROR, ErrorCode.OCR_MALFORMED_OUTPUT])
def test_ocr_failure_on_scanned_document_fails_document(tmp_path: Path, code: ErrorCode) -> None:
    pdf = make_scanned_pdf(tmp_path / "s.pdf", [CLEAN_REPORT], dpi=72)
    result = service(FakeOCR(raises=code))[0].extract(DOC_ID, pdf, "application/pdf")
    assert result.status is ExtractionStatus.FAILED and result.error.code is code and result.pages == ()


@pytest.mark.parametrize("code", [ErrorCode.OCR_MODEL_UNAVAILABLE, ErrorCode.OCR_LIBRARY_UNAVAILABLE])
def test_missing_ocr_keeps_digital_pages(tmp_path: Path, code: ErrorCode) -> None:
    pdf = make_mixed_pdf(tmp_path / "m.pdf", CLEAN_REPORT, TABLE_REPORT)
    result = service(factory_error=code)[0].extract(DOC_ID, pdf, "application/pdf")
    assert result.status is ExtractionStatus.COMPLETED_WITH_WARNINGS
    assert result.pages[0].status is PageStatus.COMPLETED
    failed = result.pages[1]
    assert failed.status is PageStatus.FAILED and failed.issues[0].code is code
    assert failed.engine.provider_version is None  # not invented when the engine never started


@pytest.mark.parametrize("make, mime, code", [
    (lambda p: p, "application/pdf", ErrorCode.FILE_NOT_FOUND),  # never created
    (lambda p: (p.write_bytes(b"%PDF-1.7\nnot really"), p)[1], "application/pdf", ErrorCode.CORRUPTED_DOCUMENT),
    (lambda p: make_encrypted_pdf(p), "application/pdf", ErrorCode.PASSWORD_PROTECTED),
    (lambda p: make_png(p, CLEAN_REPORT, dpi=72), "application/pdf", ErrorCode.MIME_TYPE_MISMATCH),
    (lambda p: (p.write_bytes(b"\0" * 128 + b"DICM"), p)[1], "application/dicom", ErrorCode.IMAGING_NOT_SUPPORTED),
    (lambda p: (p.write_bytes(b"plain"), p)[1], "text/plain", ErrorCode.UNSUPPORTED_FORMAT),
])
def test_document_level_failures(tmp_path: Path, make, mime: str, code: ErrorCode) -> None:
    path = make(tmp_path / "f.bin")
    svc, calls = service(None)
    result = svc.extract(DOC_ID, path, mime)
    assert result.status is ExtractionStatus.FAILED and result.error.code is code
    assert calls["factory"] == 0


def test_size_and_page_limits(tmp_path: Path) -> None:
    pdf = make_digital_pdf(tmp_path / "d.pdf", [CLEAN_REPORT, CLEAN_REPORT, CLEAN_REPORT])
    too_big = service(None, extraction_max_file_bytes=100)[0].extract(DOC_ID, pdf, "application/pdf")
    too_long = service(None, extraction_max_pages=2)[0].extract(DOC_ID, pdf, "application/pdf")
    assert too_big.error.code is ErrorCode.FILE_TOO_LARGE
    assert too_long.error.code is ErrorCode.TOO_MANY_PAGES


def test_original_document_is_unchanged(tmp_path: Path) -> None:
    pdf = make_mixed_pdf(tmp_path / "m.pdf", CLEAN_REPORT, TABLE_REPORT)
    before = sha(pdf)
    service(FakeOCR())[0].extract(DOC_ID, pdf, "application/pdf")
    assert sha(pdf) == before


def test_logs_hold_no_text_or_paths(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", [])
    pdf = make_mixed_pdf(tmp_path / "Patient_Jane_Roe.pdf", CLEAN_REPORT, TABLE_REPORT)
    service(FakeOCR())[0].extract(DOC_ID, pdf, "application/pdf")
    out = capsys.readouterr()
    logged = out.out + out.err
    assert "document extraction finished" in logged and str(DOC_ID) in logged
    for leaked in ("Jane_Roe", "Discharge", "shortness of breath", "Haemoglobin", str(tmp_path)):
        assert leaked not in logged


def test_result_serialises_for_persistence(tmp_path: Path) -> None:
    pdf = make_mixed_pdf(tmp_path / "m.pdf", CLEAN_REPORT, TABLE_REPORT)
    result = service(FakeOCR())[0].extract(DOC_ID, pdf, "application/pdf")
    data = result.model_dump(mode="json")
    assert data["pages"][1]["engine"] == ENGINE.model_dump() and data["pages"][0]["confidence"] is None
    assert type(result).model_validate_json(result.model_dump_json()) == result

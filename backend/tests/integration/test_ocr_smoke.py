"""OPTIONAL real-model smoke test: LiteParse + OCRia-nano on a synthetic scanned PDF.

Skipped unless the approved model package is installed. Set up with:

    python scripts/setup_ocr_model.py

The model directory comes from OCR_MODEL_DIR, else backend/.models if present.
Run only this test with:  python -m pytest -m ocr_model -v
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from app.domain.extraction import ExtractionError, ExtractionMethod, ExtractionStatus
from app.infrastructure.ocr.liteparse_provider import LiteParseOCRProvider
from app.services.document_extraction import DocumentExtractionService
from devtools.synthetic_documents import CLEAN_REPORT, TABLE_REPORT, make_mixed_pdf, make_scanned_pdf
from tests.conftest import make_settings

pytestmark = pytest.mark.ocr_model

_DEFAULT_DIR = Path(__file__).resolve().parents[2] / ".models"


@pytest.fixture(scope="module")
def real_service() -> DocumentExtractionService:
    model_dir = os.environ.get("OCR_MODEL_DIR") or (str(_DEFAULT_DIR) if _DEFAULT_DIR.is_dir() else None)
    settings = make_settings(ocr_model_dir=model_dir)
    try:
        provider = LiteParseOCRProvider.from_settings(settings)
    except ExtractionError as exc:
        pytest.skip(f"OCR model not available ({exc.code.value}); run scripts/setup_ocr_model.py")
    return DocumentExtractionService(settings, lambda: provider)


def test_real_ocr_on_synthetic_scanned_pdf(real_service: DocumentExtractionService, tmp_path: Path) -> None:
    pdf = make_scanned_pdf(tmp_path / "scan.pdf", [CLEAN_REPORT, TABLE_REPORT])
    result = real_service.extract(uuid.uuid4(), pdf, "application/pdf")

    assert result.status is ExtractionStatus.COMPLETED, result.error
    assert [p.page_number for p in result.pages] == [1, 2]
    first, second = result.pages
    assert first.method is ExtractionMethod.OCR
    assert first.engine.provider == "liteparse" and first.engine.model_version == "1.5.2"
    assert "Discharge Summary" in first.content and "shortness of breath" in first.content
    assert first.content.lstrip().startswith("#")  # Markdown heading preserved
    assert "| Haemoglobin |" in second.content  # Markdown table preserved
    assert first.confidence is not None and 0.0 <= first.confidence.min <= first.confidence.mean <= 1.0


def test_real_mixed_pdf_keeps_digital_page_on_pymupdf(real_service: DocumentExtractionService, tmp_path: Path) -> None:
    pdf = make_mixed_pdf(tmp_path / "mixed.pdf", CLEAN_REPORT, TABLE_REPORT)
    result = real_service.extract(uuid.uuid4(), pdf, "application/pdf")
    assert [p.method for p in result.pages] == [ExtractionMethod.DIGITAL_PDF, ExtractionMethod.OCR]
    assert result.pages[0].engine.provider == "pymupdf" and result.pages[0].confidence is None
    assert "Laboratory Results" in result.pages[1].content

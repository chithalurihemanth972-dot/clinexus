from __future__ import annotations

import struct

import pytest

from app.domain.extraction import ErrorCode, ExtractionError
from app.services.file_types import detect_source_type

PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 16
TIFF_LE, TIFF_BE = b"II*\x00" + b"\0" * 8, b"MM\x00*" + b"\0" * 8
DICOM = b"\0" * 128 + b"DICM" + b"\0" * 16
NIFTI1 = struct.pack("<i", 348) + b"\0" * 340 + b"n+1\x00" + b"\0" * 8
GZIP = b"\x1f\x8b\x08\x00" + b"\0" * 8


@pytest.mark.parametrize("head, mime, expected", [
    (PDF, "application/pdf", "pdf"),
    (b"junk-before-header\n" + PDF, "application/pdf", "pdf"),
    (PNG, "image/png", "png"),
    (JPEG, "IMAGE/JPEG; charset=binary", "jpeg"),
    (TIFF_LE, "image/tiff", "tiff"),
    (TIFF_BE, "image/tiff", "tiff"),
])
def test_accepted_types(head: bytes, mime: str, expected: str) -> None:
    assert detect_source_type(head, mime) == expected


@pytest.mark.parametrize("head, mime", [
    (DICOM, "application/dicom"),
    (DICOM, "application/pdf"),  # imaging content under a document MIME type is still refused
    (NIFTI1, "application/octet-stream"),
    (NIFTI1, "image/png"),
    (GZIP, "application/gzip"),
])
def test_imaging_never_goes_through_ocr(head: bytes, mime: str) -> None:
    with pytest.raises(ExtractionError) as err:
        detect_source_type(head, mime)
    assert err.value.code is ErrorCode.IMAGING_NOT_SUPPORTED


@pytest.mark.parametrize("head, mime, code", [
    (b"hello", "text/plain", ErrorCode.UNSUPPORTED_FORMAT),
    (PNG, "application/json", ErrorCode.UNSUPPORTED_FORMAT),
    (PNG, "application/pdf", ErrorCode.MIME_TYPE_MISMATCH),
    (b"MZ\x90\x00 executable", "application/pdf", ErrorCode.MIME_TYPE_MISMATCH),
    (b"", "image/png", ErrorCode.MIME_TYPE_MISMATCH),
])
def test_rejections(head: bytes, mime: str, code: ErrorCode) -> None:
    with pytest.raises(ExtractionError) as err:
        detect_source_type(head, mime)
    assert err.value.code is code

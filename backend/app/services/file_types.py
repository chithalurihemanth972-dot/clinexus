"""Content sniffing for the text-extraction path.

Accepted here: the subset of the clinical-documents bucket policy that LiteParse
parses and that was verified on this machine (PDF, PNG, JPEG, TIFF). DICOM and
NIfTI are refused: imaging pixel data never goes through OCR.
"""

from __future__ import annotations

import struct
from typing import Literal

from app.domain.extraction import ErrorCode, ExtractionError

SourceType = Literal["pdf", "png", "jpeg", "tiff"]

MIME_TO_TYPE: dict[str, SourceType] = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/tiff": "tiff",
}
# Accepted by the upload policy but handled by the imaging-ingestion path.
IMAGING_MIME_TYPES = frozenset({"application/dicom", "application/gzip", "application/octet-stream"})

SNIFF_BYTES = 1024


def _sniff(head: bytes) -> str | None:
    if b"%PDF-" in head[:SNIFF_BYTES]:  # the PDF spec tolerates leading junk before the header
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[128:132] == b"DICM":
        return "imaging"
    if head.startswith(b"\x1f\x8b"):  # gzip: the only gzip uploads allowed are .nii.gz
        return "imaging"
    if len(head) >= 348:
        for order in ("<", ">"):
            if struct.unpack(order + "i", head[:4])[0] == 348 and head[344:348] in (b"n+1\x00", b"ni1\x00"):
                return "imaging"
            if struct.unpack(order + "i", head[:4])[0] == 540 and head[4:8] in (b"n+2\x00", b"ni2\x00"):
                return "imaging"
    return None


def detect_source_type(head: bytes, declared_mime_type: str) -> SourceType:
    """Return the verified source type, or raise ``ExtractionError``.

    The declared MIME type (from upload metadata) must agree with the content.
    """
    mime = declared_mime_type.split(";", 1)[0].strip().lower()
    sniffed = _sniff(head)
    if mime in IMAGING_MIME_TYPES or sniffed == "imaging":
        raise ExtractionError(ErrorCode.IMAGING_NOT_SUPPORTED)
    expected = MIME_TO_TYPE.get(mime)
    if expected is None:
        raise ExtractionError(ErrorCode.UNSUPPORTED_FORMAT)
    if sniffed != expected:
        raise ExtractionError(ErrorCode.MIME_TYPE_MISMATCH)
    return expected

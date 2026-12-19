"""Synthetic, non-sensitive test documents built with PyMuPDF.

Every name, number and date below is invented. Nothing here is real patient data.

- ``digital``: real text layer (what a PDF exported from a word processor looks like).
- ``scanned``: each page is drawn, rasterised to an image and placed in a new PDF
  with **no text layer**, which is what a scanner produces. ``skew_degrees`` and a
  low ``dpi`` simulate a poor scan.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

PAGE_W, PAGE_H = 595, 842  # A4 in points


@dataclass(frozen=True)
class SyntheticPage:
    """One page: lines of text; a line starting with '# ' is drawn as a heading."""

    lines: tuple[str, ...]
    table: tuple[tuple[str, ...], ...] = ()

    @property
    def ground_truth(self) -> str:
        words = [ln.removeprefix("# ") for ln in self.lines]
        words += [" ".join(row) for row in self.table]
        return "\n".join(words)


CLEAN_REPORT = SyntheticPage(
    lines=(
        "# Discharge Summary",
        "Synthetic General Hospital",
        "# History",
        "The patient was admitted with shortness of breath and a",
        "productive cough. Symptoms improved with treatment and the",
        "patient was discharged in stable condition.",
    )
)

TABLE_REPORT = SyntheticPage(
    lines=("# Laboratory Results",),
    table=(
        ("Test", "Result", "Units", "Range"),
        ("Haemoglobin", "13.2", "g/dL", "12.0-15.5"),
        ("Sodium", "139", "mmol/L", "135-145"),
        ("Creatinine", "0.9", "mg/dL", "0.6-1.2"),
    ),
)

CLINICAL_TERMS_REPORT = SyntheticPage(
    lines=(
        "# Medication Review",
        "Date of review: 14 March 2025",
        "Metformin 500 mg twice daily started on 02/01/2024.",
        "Atorvastatin 20 mg at night since 2023-06-15.",
        "Diagnosis: type 2 diabetes mellitus, hypertension.",
        "Follow-up appointment on 21 April 2025.",
    )
)


def _draw(page: pymupdf.Page, spec: SyntheticPage) -> None:
    y = 72.0
    for line in spec.lines:
        heading = line.startswith("# ")
        size = 20 if heading else 12
        page.insert_text((72, y), line.removeprefix("# "), fontsize=size,
                         fontname="hebo" if heading else "helv")
        y += size * 1.9
    if spec.table:
        y += 8
        col_w, row_h = 112.0, 24.0
        for r, row in enumerate(spec.table):
            for c, cell in enumerate(row):
                rect = pymupdf.Rect(72 + c * col_w, y + r * row_h,
                                    72 + (c + 1) * col_w, y + (r + 1) * row_h)
                page.draw_rect(rect, color=(0, 0, 0), width=0.8)
                page.insert_text((rect.x0 + 5, rect.y1 - 8), cell, fontsize=11,
                                 fontname="hebo" if r == 0 else "helv")


def make_digital_pdf(path: Path, pages: list[SyntheticPage]) -> Path:
    doc = pymupdf.open()
    for spec in pages:
        _draw(doc.new_page(width=PAGE_W, height=PAGE_H), spec)
    doc.save(path)
    doc.close()
    return path


def _raster(spec: SyntheticPage, dpi: int, skew_degrees: float) -> pymupdf.Pixmap:
    src = pymupdf.open()
    _draw(src.new_page(width=PAGE_W, height=PAGE_H), spec)
    matrix = pymupdf.Matrix(dpi / 72, dpi / 72)
    if skew_degrees:
        matrix = matrix.prerotate(skew_degrees)
    pix = src[0].get_pixmap(matrix=matrix, colorspace=pymupdf.csGRAY, alpha=False)
    src.close()
    return pix


def make_scanned_pdf(path: Path, pages: list[SyntheticPage], *, dpi: int = 200,
                     skew_degrees: float = 0.0) -> Path:
    """Image-only PDF: no text layer at all (verify with ``page.get_text()``)."""
    doc = pymupdf.open()
    for spec in pages:
        pix = _raster(spec, dpi, skew_degrees)
        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        page.insert_image(page.rect, pixmap=pix)
    doc.save(path)
    doc.close()
    return path


def make_mixed_pdf(path: Path, digital: SyntheticPage, scanned: SyntheticPage) -> Path:
    """Page 1 has a text layer, page 2 is an image only."""
    doc = pymupdf.open()
    _draw(doc.new_page(width=PAGE_W, height=PAGE_H), digital)
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    page.insert_image(page.rect, pixmap=_raster(scanned, 200, 0.0))
    doc.save(path)
    doc.close()
    return path


def make_png(path: Path, spec: SyntheticPage, *, dpi: int = 200) -> Path:
    _raster(spec, dpi, 0.0).save(path, output="png")
    return path


def make_encrypted_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    _draw(doc.new_page(width=PAGE_W, height=PAGE_H), CLEAN_REPORT)
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256,
             owner_pw="synthetic-owner", user_pw="synthetic-user")
    doc.close()
    return path


def make_jpeg(path: Path, spec: SyntheticPage, *, dpi: int = 200) -> Path:
    _raster(spec, dpi, 0.0).save(path, output="jpeg", jpg_quality=90)
    return path


def make_tiff(path: Path, spec: SyntheticPage, *, dpi: int = 200) -> Path:
    """Baseline TIFF: one uncompressed 8-bit grayscale strip (PyMuPDF cannot write TIFF)."""
    import struct

    pix = _raster(spec, dpi, 0.0)
    w, h, data = pix.width, pix.height, bytes(pix.samples)
    assert pix.n == 1 and len(data) == w * h
    n_entries = 12
    ifd_size = 2 + n_entries * 12 + 4
    rational_at = 8 + ifd_size
    pixels_at = rational_at + 16

    def entry(tag: int, typ: int, value: int) -> bytes:
        if typ == 3:  # SHORT, left-justified in the 4-byte field
            return struct.pack("<HHIHH", tag, typ, 1, value, 0)
        return struct.pack("<HHII", tag, typ, 1, value)

    ifd = struct.pack("<H", n_entries) + b"".join([
        entry(256, 4, w), entry(257, 4, h), entry(258, 3, 8), entry(259, 3, 1),
        entry(262, 3, 1), entry(273, 4, pixels_at), entry(277, 3, 1), entry(278, 4, h),
        entry(279, 4, len(data)), entry(282, 5, rational_at), entry(283, 5, rational_at + 8),
        entry(296, 3, 2),
    ]) + struct.pack("<I", 0)
    rationals = struct.pack("<IIII", dpi, 1, dpi, 1)
    path.write_bytes(b"II*\x00" + struct.pack("<I", 8) + ifd + rationals + data)
    return path

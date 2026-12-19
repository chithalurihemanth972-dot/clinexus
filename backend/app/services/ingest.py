"""Demo-mode document upload: save a file, read it (OCR), extract facts, verify quotes, rebuild the patient history.

Runs in a background thread per document so the page can show progress. Uploaded files live under
``<demo_work_dir>/uploads`` and are listed in ``uploads/manifest.json``, which is merged with the dataset manifest.
Synthetic or de-identified files only: the page text is sent to the answering model (Gemini) for extraction.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.config import Settings
from app.infrastructure.llm.gemini_client import GeminiClient, LLMError
from app.infrastructure.ocr.liteparse_provider import LiteParseOCRProvider
from app.services.clinical_extraction import PROMPT_VERSION, ClinicalExtractionService
from app.services.concepts import lookup
from app.services.document_extraction import DocumentExtractionService
from app.services.reconstruction import PatientReconstruction, SourceDoc

MAX_BYTES = 15 * 1024 * 1024
MAX_UPLOADS_PER_PATIENT = 40
FIRST_UPLOAD_NUMBER = 50  # dataset documents are D01..D49; uploads continue from D50
TYPES = {".pdf": ("application/pdf", b"%PDF"), ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
         ".jpeg": ("image/jpeg", b"\xff\xd8\xff"), ".png": ("image/png", b"\x89PNG\r\n\x1a\n")}
LOW_MEAN, LOW_MIN_CHARS = 0.93, 120  # same OCR page-quality thresholds as scripts/reconstruct.py
_KIND = {"condition": "condition", "medication": "drug", "lab_result": "lab", "allergy": "allergen"}

_write_lock = threading.Lock()  # manifest, ids and reconstruction writes
_pipeline_slots = threading.Semaphore(2)  # at most two documents read at once (protects the model quota)


class UploadError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def _read(path: Path, default: object) -> object:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def validate(filename: str, data: bytes) -> tuple[str, str]:
    """(extension, mime) for an allowed file whose first bytes match its extension, else UploadError."""
    ext = Path(filename).suffix.lower()
    if ext not in TYPES:
        raise UploadError(415, "Only PDF, JPG and PNG files can be added.")
    if not data:
        raise UploadError(400, "The file is empty.")
    if len(data) > MAX_BYTES:
        raise UploadError(413, "The file is larger than 15 MB.")
    mime, magic = TYPES[ext]
    if not data.startswith(magic):
        raise UploadError(415, "The file content does not match its type.")
    return ext, mime


def ocr_quality(work: Path, doc_id: str) -> tuple[bool, dict | None]:
    f = work / "ocr" / f"{doc_id}.json"
    if not f.is_file():
        return False, None
    pages = [p for p in json.loads(f.read_text(encoding="utf-8"))["pages"] if p["method"] == "ocr"]
    if not pages:
        return False, None
    means = [p["confidence"]["mean"] for p in pages if p.get("confidence") and p["confidence"].get("mean") is not None]
    chars = min(len(p["content"].strip()) for p in pages)
    q = {"mean_confidence": round(min(means), 3) if means else None, "min_chars": chars}
    return (bool(means) and min(means) < LOW_MEAN) or chars < LOW_MIN_CHARS, q


def load_docs(work: Path, manifest: list[dict], code: str) -> list[SourceDoc]:
    docs = []
    for m in manifest:
        if m["patient_code"] != code or m.get("status", "ready") != "ready":
            continue
        f = work / "extractions" / f"{m['doc_id']}.json"
        x = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"header": {}, "facts": []}
        low, q = ocr_quality(work, m["doc_id"])
        low = low and m["doc_type"] != "imaging_film"
        docs.append(SourceDoc(m["doc_id"], m["hospital"], m["doc_type"], m.get("sensitivity"), x["header"], x["facts"],
                              x.get("injection_suspected", False), x.get("unreadable_notes", []), low, q))
    return docs


def _sensitivity(facts: list[dict]) -> str | None:
    for f in facts:
        kind = _KIND.get(f.get("fact_type", ""))
        concept = lookup(kind, f.get("normalized"), f.get("text")) if kind else None
        if concept and concept.sensitive:
            return concept.sensitive
    return None


class Ingest:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.root = settings.demo_work_dir / "uploads"

    # ------------------------------------------------------------ manifests
    def uploaded(self) -> list[dict]:
        return _read(self.root / "manifest.json", [])  # type: ignore[return-value]

    def full_manifest(self) -> list[dict]:
        return _read(self.s.demo_data_dir / "manifest.json", []) + self.uploaded()  # type: ignore[operator]

    def _update(self, doc_id: str, **fields: object) -> None:
        with _write_lock:
            items = self.uploaded()
            for m in items:
                if m["doc_id"] == doc_id:
                    m.update(fields)
            _write(self.root / "manifest.json", items)

    def listing(self, code: str) -> list[dict]:
        return [{k: m.get(k) for k in ("doc_id", "status", "error", "pages", "created")}
                for m in self.uploaded() if m["patient_code"] == code]

    # ------------------------------------------------------------ accept
    def accept(self, code: str, filename: str, data: bytes) -> dict:
        ext, mime = validate(filename, data)
        with _write_lock:
            patients = _read(self.s.demo_data_dir / "patients.json", [])
            if not any(p["patient_code"] == code for p in patients):  # type: ignore[union-attr]
                raise UploadError(404, "Unknown patient.")
            items = self.uploaded()
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
            if sum(1 for m in items if m.get("created", "") >= cutoff) >= self.s.demo_uploads_per_hour:
                raise UploadError(429, "Many documents were added in the last hour. Please try again later.")
            mine = [m for m in items if m["patient_code"] == code]
            if len(mine) >= MAX_UPLOADS_PER_PATIENT:
                raise UploadError(409, f"This record already has {MAX_UPLOADS_PER_PATIENT} added documents.")
            taken = [int(m["doc_id"].rsplit("-D", 1)[1]) for m in self.full_manifest() if m["patient_code"] == code]
            number = max([FIRST_UPLOAD_NUMBER - 1, *taken]) + 1
            if number > 999:
                raise UploadError(409, "No document numbers left for this record.")
            doc_id = f"{code}-D{number:02d}"
            rel = f"{code}/{doc_id}{ext}"
            target = self.root / "files" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            entry = {"doc_id": doc_id, "patient_code": code, "doc_type": "other", "hospital": "Added document",
                     "document_date": None, "render": "uploaded", "style": "upload", "effects": [], "sensitivity": None,
                     "pages": 1, "files": [{"path": rel, "mime": mime}], "upload": True, "status": "queued", "error": None,
                     "created": _now()}
            items.append(entry)
            _write(self.root / "manifest.json", items)
        threading.Thread(target=self._run, args=(entry,), daemon=True).start()
        return {"doc_id": doc_id, "status": "queued"}

    def retry(self, code: str, doc_id: str) -> None:
        entry = next((m for m in self.uploaded() if m["doc_id"] == doc_id and m["patient_code"] == code), None)
        if entry is None:
            raise UploadError(404, "Unknown document.")
        if entry["status"] not in ("failed",):
            raise UploadError(409, "Only a failed document can be retried.")
        self._update(doc_id, status="queued", error=None)
        threading.Thread(target=self._run, args=(entry,), daemon=True).start()

    # ------------------------------------------------------------ pipeline (background thread)
    def _run(self, entry: dict) -> None:
        doc_id, code = entry["doc_id"], entry["patient_code"]
        with _pipeline_slots:
            try:
                work = self.s.demo_work_dir
                ocr_file = work / "ocr" / f"{doc_id}.json"
                if not ocr_file.is_file():
                    self._update(doc_id, status="reading")
                    self._ocr(entry, ocr_file)
                pages = {p["page"]: p["content"] for p in _read(ocr_file, {"pages": []})["pages"]  # type: ignore[index]
                         if p["status"] != "failed" and p["content"].strip()}
                if not pages:
                    raise UploadError(422, "No readable text was found in this file.")
                ext_file = work / "extractions" / f"{doc_id}.json"
                if not ext_file.is_file():
                    self._update(doc_id, status="extracting")
                    self._extract(doc_id, pages, ext_file)
                x = _read(ext_file, {})
                header = x["header"]  # type: ignore[index]
                self._update(doc_id, doc_type=header.get("document_type") or "other",
                             hospital=header.get("hospital") or "Unnamed source",
                             document_date=header.get("document_date"), sensitivity=_sensitivity(x["facts"]),  # type: ignore[index]
                             pages=len(pages), render="scanned" if any(p["method"] == "ocr" for p in _read(ocr_file, {"pages": []})["pages"]) else "digital")  # type: ignore[index]
                self._update(doc_id, status="ready", error=None)
                self.rebuild(code)
            except UploadError as e:
                self._update(doc_id, status="failed", error=e.message)
            except LLMError as e:
                msg = "The reading model is busy. Try again in a minute." if e.code == "LLM_RATE_LIMITED" else \
                    "The reading model is not available."
                self._update(doc_id, status="failed", error=msg)
            except Exception:  # noqa: BLE001  a bad file must never leave a document stuck on "reading"
                self._update(doc_id, status="failed", error="This file could not be read.")

    def _ocr(self, entry: dict, target: Path) -> None:
        provider = LiteParseOCRProvider.from_settings(self.s)
        service = DocumentExtractionService(self.s, lambda: provider)
        f = entry["files"][0]
        r = service.extract(uuid.uuid4(), self.root / "files" / f["path"], f["mime"])
        pages = [{"page": p.page_number, "method": p.method.value, "status": p.status.value, "content": p.content,
                  "confidence": p.confidence.model_dump() if p.confidence else None} for p in r.pages]
        _write(target, {"doc_id": entry["doc_id"], "pages": pages})

    def _extract(self, doc_id: str, pages: dict[int, str], target: Path) -> None:
        client = GeminiClient(self.s.gemini_api_key, self.s.gemini_model, fallback_models=self.s.gemini_fallback_list,
                              max_retries=2, timeout_seconds=90)
        result = ClinicalExtractionService(client).extract(doc_id, pages)
        _write(target, {"prompt_version": PROMPT_VERSION, **result.model_dump(mode="json")})

    def rebuild(self, code: str) -> None:
        with _write_lock:
            patients = _read(self.s.demo_data_dir / "patients.json", [])
            p = next(x for x in patients if x["patient_code"] == code)  # type: ignore[union-attr]
            reg = {k: p[k] for k in ("patient_code", "name", "birth_date", "gender")}
            result = PatientReconstruction(reg, load_docs(self.s.demo_work_dir, self.full_manifest(), code)).build()
            _write(self.s.demo_work_dir / "reconstruction" / f"{code}.json", result)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


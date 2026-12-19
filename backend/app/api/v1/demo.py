"""Demo read API over the SYNTHETIC demo dataset (datasets/demo, datasets/demo_work).

Mounted only when DEMO_MODE=true, which settings refuse in staging/production. There is no
authentication here: the ``role`` parameter selects a role *view* to demonstrate role-based
filtering of sensitive records. It is not access control and must never serve real data.

A document that the selected role may not see answers 404, exactly like one that does not exist.
"""

from __future__ import annotations

import json
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import pymupdf
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response as FResponse
from fastapi import Path as PathParam
from fastapi.responses import Response
from pydantic import BaseModel, StringConstraints

from app.api.deps import get_app_settings
from app.core.config import Settings
from app.services.reconstruction import UNLOCKABLE, PatientReconstruction
from app.services.report_pdf import render_pdf
from app.infrastructure.llm.gemini_client import GeminiClient, LLMError
from app.services import access
from app.services.ingest import Ingest, UploadError
from app.services.outbox import build_outbox
from app.services.qa import answer
from app.services.summary import build_summary

router = APIRouter(prefix="/demo", tags=["demo (synthetic data only)"])

Role = Literal["doctor", "nurse", "patient", "reception", "billing"]
RoleQ = Annotated[Role, Query(description="Role view to show (demo only; not authentication).")]
PatientCode = Annotated[str, PathParam(pattern=r"^CLX-P\d{2}$")]
DocId = Annotated[str, PathParam(pattern=r"^CLX-P\d{2}-D\d{2,3}$")]
PageNo = Annotated[int, PathParam(ge=1, le=50)]


def _json(path: Path) -> object:
    return _json_cached(str(path), path.stat().st_mtime_ns)


@lru_cache(maxsize=256)
def _json_cached(path: str, _mtime: int) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _not_found() -> HTTPException:
    return HTTPException(status_code=404)


def _result(settings: Settings, code: str) -> dict:
    f = settings.demo_work_dir / "reconstruction" / f"{code}.json"
    if not f.is_file():
        raise _not_found()
    return _json(f)  # type: ignore[return-value]


def _manifest(settings: Settings) -> dict[str, dict]:
    return {m["doc_id"]: m for m in Ingest(settings).full_manifest()}  # dataset documents plus added ones


COOKIE = "clx_grant"


def _key(request: Request) -> bytes:
    if getattr(request.app.state, "grant_key", None) is None:
        request.app.state.grant_key = access.new_secret()
    return request.app.state.grant_key


def _audit_path(settings: Settings) -> Path:
    return settings.demo_audit_log or settings.demo_work_dir / "audit" / "access_log.jsonl"


def _log(settings: Settings, **kw: object) -> None:
    access.log_event(_audit_path(settings), **kw)  # type: ignore[arg-type]


def _unlocked(request: Request, code: str, role: str) -> bool:
    return role in UNLOCKABLE and access.verify_grant(_key(request), request.cookies.get(COOKIE), code, role)


def _view(request: Request, settings: Settings, code: str, role: str) -> dict:
    """The role view for this patient, with restricted records included only under a valid unlock grant."""
    return PatientReconstruction.role_view(_result(settings, code), role, _unlocked(request, code, role))


def _visible_doc(request: Request, settings: Settings, code: str, doc_id: str, role: str) -> tuple[dict, dict]:
    """The manifest entry and role-view document row, or 404 if missing or hidden for this role."""
    if not doc_id.startswith(code + "-"):
        raise _not_found()
    full = _result(settings, code)
    view = PatientReconstruction.role_view(full, role, _unlocked(request, code, role))
    row = next((d for d in view["documents"] if d["doc_id"] == doc_id), None)
    entry = _manifest(settings).get(doc_id)
    if row is None or entry is None:
        existing = next((d for d in full["documents"] if d["doc_id"] == doc_id), None)
        if existing and existing["sensitivity"]:
            _log(settings, role=role, action="open_document", patient=code, document=doc_id, outcome="denied")
        raise _not_found()
    if row["sensitivity"]:
        _log(settings, role=role, action="open_restricted_document", patient=code, document=doc_id)
    return entry, row


def _alert_counts(alerts: list[dict]) -> dict[str, int]:
    out = {"critical": 0, "high": 0, "medium": 0, "info": 0}
    for a in alerts:
        out[a["severity"]] = out.get(a["severity"], 0) + 1
    return out


@router.get("/patients", summary="Demo patients with record span and alert counts for a role view")
def list_patients(role: RoleQ = "doctor", settings: Settings = Depends(get_app_settings)) -> list[dict]:
    out = []
    for f in sorted((settings.demo_work_dir / "reconstruction").glob("CLX-P*.json")):
        view = PatientReconstruction.role_view(_json(f), role)  # type: ignore[arg-type]
        dates = sorted(d["document_date"] for d in view["documents"] if d["document_date"])
        out.append(view["patient"] | {
            "documents": len(view["documents"]), "hospitals": len({d["hospital"] for d in view["documents"]}),
            "first_year": dates[0][:4] if dates else None, "last_year": dates[-1][:4] if dates else None,
            "alerts": _alert_counts(view["alerts"])})
    return out


@router.get("/patients/{code}", summary="Reconstructed history (timeline, alerts, documents) for a role view")
def get_patient(code: PatientCode, request: Request, role: RoleQ = "doctor",
                settings: Settings = Depends(get_app_settings)) -> dict:
    view = _view(request, settings, code, role)
    _log(settings, role=role, action="open_record", patient=code,
         outcome="restricted_included" if view["lock"]["unlocked"] else "ok")
    return view | {"summary": _summary(settings, code, role, view)}


def _summary(settings: Settings, code: str, role: str, view: dict) -> dict:
    """Five-minute summary from this role view; a cached LLM narrative is used only if made from the same facts."""
    visibility = "full" if view["hidden_documents"] == 0 else "restricted"  # same facts as the cached narrative
    f = settings.demo_work_dir / "summaries" / f"{code}_{visibility}.json"
    if role == "patient":  # safety alerts are written for clinicians; a patient summary must not carry them
        view = view | {"alerts": []}  # the cached narrative was made with alerts, so a template summary is used
    return build_summary(view, _json(f) if f.is_file() else None)  # type: ignore[arg-type]


@router.get("/patients/{code}/report.pdf", summary="Printable history report for a role view",
            response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def get_report(code: PatientCode, request: Request, role: RoleQ = "doctor",
               settings: Settings = Depends(get_app_settings)) -> Response:
    view = _view(request, settings, code, role)
    _log(settings, role=role, action="download_report", patient=code,
         outcome="restricted_included" if view["lock"]["unlocked"] else "ok")
    view = view | {"summary": _summary(settings, code, role, view)}
    with tempfile.TemporaryDirectory() as tmp:
        data = render_pdf(view, role, Path(tmp) / "report.pdf").read_bytes()
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{code}_{role}_history.pdf"'})


@router.get("/patients/{code}/documents/{doc_id}", summary="One source document: metadata, page text, verified facts")
def get_document(code: PatientCode, doc_id: DocId, request: Request, role: RoleQ = "doctor",
                 settings: Settings = Depends(get_app_settings)) -> dict:
    entry, row = _visible_doc(request, settings, code, doc_id, role)
    ocr_f = settings.demo_work_dir / "ocr" / f"{doc_id}.json"
    ocr = _json(ocr_f) if ocr_f.is_file() else {"pages": []}
    ext_f = settings.demo_work_dir / "extractions" / f"{doc_id}.json"
    ext = _json(ext_f) if ext_f.is_file() else {"facts": [], "rejected": [], "header": {}}
    return row | {
        "render": entry["render"], "pages": entry["pages"], "header": ext.get("header", {}),
        "injection_suspected": ext.get("injection_suspected", False), "model": ext.get("model"),
        "page_text": [{"page": p["page"], "method": p["method"], "text": p["content"],
                       "confidence": (p.get("confidence") or {}).get("mean")} for p in ocr["pages"]],  # type: ignore[index]
        "facts": [{k: f.get(k) for k in ("fact_type", "text", "quote", "page", "polarity", "certainty", "status",
                                         "value", "unit", "event_date")} | {"verification": f["verification"]["status"]}
                  for f in ext.get("facts", [])],
        "rejected_facts": len(ext.get("rejected", [])),
    }


def _page_file(settings: Settings, entry: dict, page: int) -> tuple[Path, str, int]:
    files = entry["files"]
    if len(files) == 1 and files[0]["mime"] == "application/pdf":
        f, index = files[0], page - 1
    elif page <= len(files):
        f, index = files[page - 1], 0
    else:
        raise _not_found()
    base = settings.demo_work_dir / "uploads" / "files" if entry.get("upload") else settings.demo_data_dir
    path = (base / f["path"]).resolve()
    if base.resolve() not in path.parents or not path.is_file():
        raise _not_found()
    return path, f["mime"], index


@router.get("/patients/{code}/documents/{doc_id}/pages/{page}", summary="Page image of the original document",
            response_class=Response, responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}})
def get_page_image(code: PatientCode, doc_id: DocId, page: PageNo, request: Request, role: RoleQ = "doctor",
                   settings: Settings = Depends(get_app_settings)) -> Response:
    entry, _ = _visible_doc(request, settings, code, doc_id, role)
    path, mime, index = _page_file(settings, entry, page)
    cache = {"Cache-Control": "private, max-age=600"}
    if mime != "application/pdf":
        return Response(path.read_bytes(), media_type=mime, headers=cache)
    with pymupdf.open(path) as doc:
        if index >= len(doc):
            raise _not_found()
        png = doc[index].get_pixmap(dpi=110).tobytes("png")
    return Response(png, media_type="image/png", headers=cache)


@router.post("/patients/{code}/documents/{doc_id}/pages/{page}/locate",
             summary="Where a quote appears on a page (digital PDFs only), as fractions of the page size")
def locate_quote(code: PatientCode, doc_id: DocId, page: PageNo, request: Request,
                 quote: Annotated[str, Body(embed=True, min_length=2, max_length=500)],
                 role: RoleQ = "doctor", settings: Settings = Depends(get_app_settings)) -> dict:
    entry, _ = _visible_doc(request, settings, code, doc_id, role)
    path, mime, index = _page_file(settings, entry, page)
    if mime != "application/pdf":
        return {"boxes": []}
    with pymupdf.open(path) as doc:
        if index >= len(doc):
            raise _not_found()
        pg = doc[index]
        hits = pg.search_for(quote) or (pg.search_for(quote[:40]) if len(quote) > 40 else [])
        w, h = pg.rect.width, pg.rect.height
        return {"boxes": [[r.x0 / w, r.y0 / h, r.x1 / w, r.y1 / h] for r in hits[:8]]}


_LLM_ERRORS = {"LLM_NOT_CONFIGURED": (503, "The answering model is not configured."),
               "LLM_RATE_LIMITED": (429, "The answering model is busy. Try again in a minute."),
               "LLM_AUTH": (503, "The answering model rejected its credentials.")}


def _llm(request: Request, settings: Settings) -> GeminiClient:
    """One client per app so model cool-downs persist between questions."""
    client = getattr(request.app.state, "qa_llm", None)
    if client is None:
        try:
            client = GeminiClient(settings.gemini_api_key, settings.gemini_model,
                                  fallback_models=settings.gemini_fallback_list, max_retries=2, timeout_seconds=60)
        except LLMError as e:
            raise HTTPException(*_LLM_ERRORS[e.code]) from None
        request.app.state.qa_llm = client
    return client


@router.post("/patients/{code}/ask", summary="Ask a question about this patient's record (answers cite sources)")
def ask(code: PatientCode, request: Request, question: Annotated[str, Body(embed=True, min_length=3, max_length=400)],
        role: RoleQ = "doctor", settings: Settings = Depends(get_app_settings)) -> dict:
    """The role view is built first; only what that role may see is ever sent to the model."""
    view = _view(request, settings, code, role)
    _log(settings, role=role, action="ask_question", patient=code,
         outcome="restricted_included" if view["lock"]["unlocked"] else "ok")
    try:
        return answer(_llm(request, settings), view, question, role)
    except LLMError as e:
        raise HTTPException(*_LLM_ERRORS.get(e.code, (502, "The answering model could not answer."))) from None


@router.get("/accuracy", summary="Measured accuracy of the pipeline on the synthetic dataset")
def accuracy(settings: Settings = Depends(get_app_settings)) -> dict:
    f = settings.demo_work_dir / "accuracy.json"
    if not f.is_file():
        raise _not_found()
    return _json(f)  # type: ignore[return-value]


class UnlockBody(BaseModel):
    reason: Literal["emergency", "treating", "medication_safety"]
    note: Annotated[str, StringConstraints(max_length=200)] = ""


@router.post("/patients/{code}/unlock", summary="Unlock restricted records for 15 minutes, with a logged reason")
def unlock(code: PatientCode, body: UnlockBody, request: Request, response: FResponse, role: RoleQ = "doctor",
           settings: Settings = Depends(get_app_settings)) -> dict:
    """Demo: the role is claimed, not verified. Only roles that may unlock can; others are refused and logged."""
    _result(settings, code)
    if role not in UNLOCKABLE:
        _log(settings, role=role, action="unlock_restricted", patient=code, outcome="denied", reason=body.reason)
        raise HTTPException(status_code=403, detail="This role cannot unlock restricted records.")
    token, exp = access.sign_grant(_key(request), code, role)
    response.set_cookie(COOKIE, token, max_age=access.GRANT_MINUTES * 60, httponly=True, samesite="strict",
                        path="/api/v1/demo")
    _log(settings, role=role, action="unlock_restricted", patient=code, reason=access.REASONS[body.reason], note=body.note)
    return {"unlocked": True, "expires_at": exp, "minutes": access.GRANT_MINUTES}


@router.post("/patients/{code}/lock", summary="End the unlock early")
def lock(code: PatientCode, response: FResponse, role: RoleQ = "doctor",
         settings: Settings = Depends(get_app_settings)) -> dict:
    response.delete_cookie(COOKIE, path="/api/v1/demo")
    _log(settings, role=role, action="lock_restricted", patient=code)
    return {"unlocked": False}


@router.get("/audit", summary="The access log (demo: shown to everyone; in production, privacy officers only)")
def audit(settings: Settings = Depends(get_app_settings)) -> dict:
    return access.read_log(_audit_path(settings))


@router.get("/patients/{code}/outbox", summary="Draft messages that follow from the alerts (never sent)")
def outbox(code: PatientCode, request: Request, role: RoleQ = "doctor",
           settings: Settings = Depends(get_app_settings)) -> dict:
    if role not in ("doctor", "nurse"):
        raise HTTPException(status_code=403, detail="Drafts are available to doctors and nurses.")
    view = _view(request, settings, code, role)
    drafts = build_outbox(view)
    _log(settings, role=role, action="view_message_drafts", patient=code, outcome=f"{len(drafts)} drafts, none sent")
    return {"drafts": drafts, "sending_enabled": False}


# ---------------------------------------------------------------- adding documents (demo; synthetic or de-identified files only)
@router.post("/patients/{code}/uploads", summary="Add one document (PDF, JPG or PNG) to a record; it is read in the background",
             status_code=202)
async def add_document(code: PatientCode, request: Request, filename: Annotated[str, Query(min_length=1, max_length=200)],
                       synthetic_ack: Annotated[bool, Query(description="The sender confirms the file is synthetic or de-identified.")] = False,
                       role: RoleQ = "doctor", settings: Settings = Depends(get_app_settings)) -> dict:
    if not synthetic_ack:
        raise HTTPException(400, "Confirm that the file is synthetic or de-identified before adding it.")
    if int(request.headers.get("content-length") or 0) > 15 * 1024 * 1024 + 1024:
        raise HTTPException(413, "The file is larger than 15 MB.")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > 15 * 1024 * 1024:
            raise HTTPException(413, "The file is larger than 15 MB.")
    try:
        out = Ingest(settings).accept(code, filename, bytes(body))
    except UploadError as e:
        _log(settings, role=role, action="add_document", patient=code, outcome="denied")
        raise HTTPException(e.status, e.message) from None
    _log(settings, role=role, action="add_document", patient=code, document=out["doc_id"])
    return out


@router.get("/patients/{code}/uploads", summary="Progress of added documents for a record")
def list_uploads(code: PatientCode, role: RoleQ = "doctor", settings: Settings = Depends(get_app_settings)) -> list[dict]:
    return Ingest(settings).listing(code)


@router.post("/patients/{code}/uploads/{doc_id}/retry", summary="Try a failed document again", status_code=202)
def retry_upload(code: PatientCode, doc_id: DocId, settings: Settings = Depends(get_app_settings)) -> dict:
    try:
        Ingest(settings).retry(code, doc_id)
    except UploadError as e:
        raise HTTPException(e.status, e.message) from None
    return {"doc_id": doc_id, "status": "queued"}

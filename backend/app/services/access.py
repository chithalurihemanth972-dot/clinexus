"""Audited access to restricted records: short-lived unlock grants and a tamper-evident access log.

DEMO LIMITS (stated in the UI): there is no real sign-in, so a grant is tied to the role the caller claims, not to a
verified person. In a real deployment the same mechanism would be bound to the authenticated clinician.

Grant: ``base64url(json{code, role, exp}) . hmac_sha256``, signed with a per-process random key (a restart invalidates
all grants). Log: append-only JSON lines; each line stores the hash of the previous line, so editing or removing an
earlier line is detected. Deleting the whole file, or the tail, is not detected.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

GRANT_MINUTES = 15
REASONS = {
    "emergency": "Emergency care",
    "treating": "Treating this patient now",
    "medication_safety": "Medication safety check",
}
_lock = threading.Lock()


def new_secret() -> bytes:
    return secrets.token_bytes(32)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def sign_grant(key: bytes, code: str, role: str, minutes: int = GRANT_MINUTES, now: float | None = None) -> tuple[str, int]:
    exp = int((now or time.time()) + minutes * 60)
    body = _b64(json.dumps({"c": code, "r": role, "e": exp}, separators=(",", ":")).encode())
    return f"{body}.{_b64(hmac.new(key, body.encode(), hashlib.sha256).digest())}", exp


def verify_grant(key: bytes, token: str | None, code: str, role: str, now: float | None = None) -> bool:
    if not token or token.count(".") != 1:
        return False
    body, sig = token.split(".")
    if not hmac.compare_digest(sig, _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())):
        return False
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return False
    return data.get("c") == code and data.get("r") == role and data.get("e", 0) > (now or time.time())


def _hash(prev: str, entry: dict) -> str:
    return hashlib.sha256((prev + json.dumps(entry, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()


def log_event(path: Path, *, role: str, action: str, patient: str | None = None, document: str | None = None,
              outcome: str = "ok", reason: str | None = None, note: str | None = None) -> None:
    """Append one event. Never pass clinical text: ``note`` is for the access reason only (trimmed to 200 chars)."""
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "role": role, "action": action,
             "patient": patient, "document": document, "outcome": outcome, "reason": reason,
             "note": (note or "")[:200] or None}
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        prev = "0" * 64
        if path.is_file():
            lines = path.read_text(encoding="utf-8").splitlines()
            if lines:
                prev = json.loads(lines[-1])["hash"]
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry | {"hash": _hash(prev, entry)}, ensure_ascii=False) + "\n")


def read_log(path: Path, limit: int = 200) -> dict:
    if not path.is_file():
        return {"entries": [], "chain_ok": True, "total": 0}
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    prev, ok = "0" * 64, True
    for r in rows:
        body = {k: v for k, v in r.items() if k != "hash"}
        if r.get("hash") != _hash(prev, body):
            ok = False
        prev = r.get("hash", "")
    return {"entries": rows[-limit:][::-1], "chain_ok": ok, "total": len(rows)}

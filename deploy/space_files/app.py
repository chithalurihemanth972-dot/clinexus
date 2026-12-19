"""Hugging Face Space entry point (Gradio SDK Space, no Docker): runs the CLINEXUS demo API with uvicorn on port 7860.

Synthetic data only. The Gemini key comes from the Space secret GEMINI_API_KEY. The OCR model (OCRia-nano, separate
licence accepted by the project owner for this non-commercial demo) is downloaded on first boot into /tmp.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = Path("/tmp/clinexus_work")
os.environ.setdefault("APP_ENV", "development")  # DEMO_MODE is refused in staging/production
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("DEMO_DATA_DIR", str(ROOT / "seed" / "demo"))
os.environ.setdefault("DEMO_WORK_DIR", str(WORK))
os.environ.setdefault("GEMINI_MODEL", "gemini-3.8-flash")
os.environ.setdefault("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite")
os.environ.setdefault("OCR_PROVIDER", "liteparse")
os.environ.setdefault("OCR_BACKEND", "ocria-nano")
os.environ.setdefault("OCR_MODEL_VERSION", "1.5.2")
os.environ.setdefault("OCR_MODEL_DIR", "/tmp/clinexus_models")
os.environ.setdefault("DEMO_UPLOADS_PER_HOUR", "30")
sys.path.insert(0, str(ROOT))

# Fresh writable copy of the cached demo results on every boot (added documents and the access log live here).
shutil.rmtree(WORK, ignore_errors=True)
shutil.copytree(ROOT / "seed" / "work", WORK)

# One-time OCR model install (about 95 MB). The API still starts if it fails; scans then cannot be read.
if not Path(os.environ["OCR_MODEL_DIR"]).exists():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "setup_ocr_model.py")], cwd=ROOT, env=os.environ)
    print("OCR model setup exit code:", r.returncode, flush=True)

import uvicorn  # noqa: E402

from app.main import create_app  # noqa: E402

api = create_app()
api.add_api_route("/", lambda: {"service": "CLINEXUS demo API", "data": "synthetic only"}, include_in_schema=False)

if __name__ == "__main__":
    uvicorn.run(api, host="0.0.0.0", port=7860, proxy_headers=True, forwarded_allow_ips="*",
                access_log=False, server_header=False)

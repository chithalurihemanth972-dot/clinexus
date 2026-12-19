# CLINEXUS: ten years of records, five minutes to read

Hackathon prototype for **EPOCH ZERO, PS 2.1 "Five Minutes, Ten Years of History"**.
**Synthetic data only. Decision support only: it does not diagnose, prescribe or decide.**

Patients arrive with prescriptions, lab slips, scans and discharge papers from many hospitals. CLINEXUS reads them and
builds **one timeline where every line links to the page and quote it came from**. It flags allergy conflicts, drug
interactions, repeated tests and records that disagree, and leaves the decision to the doctor.

## How it works
```
files -> READ (PyMuPDF text layer / OCR) -> EXTRACT (Gemini proposes facts with quotes)
      -> VERIFY (a fact is kept only if its quote is on the page) -> RECONSTRUCT (deterministic Python rules)
      -> ROLE VIEW (restricted records removed before any model call) -> timeline, alerts, summary, ask, PDF
```
The language model only **proposes**. The reconstruction engine is plain Python (concept dictionary, merge, date order,
15 alert types, 6 class-based interaction rules), so results are repeatable and explainable. See `PITCH.md`.

## Stack
Python 3.10, FastAPI, Pydantic, PyMuPDF, LiteParse + OCRia-nano (CPU OCR), Gemini (REST), React 19, TypeScript, Vite.

## Measured results (our own synthetic test set, 237 documents, 20 patients)
- 56 of 56 problems **we planted** were found; 1,247 of 1,385 facts recovered (90%).
- 1,462 quotes accepted, 31 unsupported statements rejected.
- On 6 fresh records written separately (one patient, by us): first run 36/45 facts and 0/3 alerts; after fixing what it
  exposed, 45/45 and 3/3. The fixed number is not an unseen score.
- OCR is weak on the worst photos and scans. Real handwriting is untested.

## Limits (please read)
- Roles are chosen on screen to demonstrate role views. **There is no sign-in.** Do not use real patient data.
- The concept dictionary has about 110 concepts: **no alert does not mean safe.**
- The access log detects edited lines, not deletion of the end of the file.
- Added documents are read by an external model (Gemini). Use synthetic or de-identified files only.

## Run it locally
```
# backend
cd backend && python -m venv .venv && .venv\Scripts\pip install -e ".[dev]"
copy .env.example .env        # add GEMINI_API_KEY and GEMINI_MODEL, never commit .env
.venv\Scripts\python scripts\setup_ocr_model.py
set DEMO_MODE=true && .venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000
# frontend
cd frontend && npm install && npm run dev      # http://127.0.0.1:5173
# tests
cd backend && .venv\Scripts\python -m pytest -q
```
The demo dataset is in `datasets/demo` (regenerate with `backend/devtools/demo_dataset.py`) with cached results in
`datasets/demo_work`. Deployment notes: `deploy/DEPLOY.md`.

## Licences and credits
- PyMuPDF is AGPL-3.0, so this project is offered under **AGPL-3.0**. LiteParse is Apache-2.0. The OCRia-nano model has its
  own licence (installed by `scripts/setup_ocr_model.py`, not included).
- Synthetic patients are derived from Synthea (Apache-2.0, via a public Hugging Face dataset). MRI film images are
  de-identified public JPGs (Kaggle, Apache-2.0): display only, never sent to a model.
- Hospital names in the data are fictional.

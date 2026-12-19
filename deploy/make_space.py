"""Assemble the Hugging Face Space folder (deploy/space) from the repo. Run: backend\.venv\Scripts\python deploy\make_space.py

Copies only what the demo backend needs: the app package, the OCR model installer, the synthetic dataset and its cached
results. Never copies .env, .models, tests, audit logs or uploads. Safe to re-run: it rebuilds deploy/space from scratch.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "space"
HERE = Path(__file__).resolve().parent / "space_files"


def main() -> None:
    if OUT.exists():
        assert OUT.name == "space" and OUT.parent.name == "deploy"
        shutil.rmtree(OUT)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".env*")
    (OUT / "scripts").mkdir(parents=True)
    shutil.copytree(ROOT / "backend" / "app", OUT / "app", ignore=ignore)
    shutil.copy(ROOT / "backend" / "pyproject.toml", OUT / "pyproject.toml")
    shutil.copy(ROOT / "backend" / "scripts" / "setup_ocr_model.py", OUT / "scripts" / "setup_ocr_model.py")
    seed = OUT / "seed"
    d = ROOT / "datasets" / "demo"
    (seed / "demo").mkdir(parents=True)
    for name in ("manifest.json", "patients.json"):
        shutil.copy(d / name, seed / "demo" / name)
    shutil.copytree(d / "patients", seed / "demo" / "patients")
    w = ROOT / "datasets" / "demo_work"
    for sub in ("ocr", "extractions", "reconstruction", "summaries"):
        shutil.copytree(w / sub, seed / "work" / sub)
    shutil.copy(w / "accuracy.json", seed / "work" / "accuracy.json")
    for f in HERE.iterdir():
        shutil.copy(f, OUT / f.name)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(f"{OUT}  {sum(1 for p in OUT.rglob('*') if p.is_file())} files, {size:.0f} MB")


if __name__ == "__main__":
    main()

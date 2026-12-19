"""One-time, operator-run setup for the OCRia-nano model package. Never called by the API.

    python scripts/setup_ocr_model.py           # download (if needed) and verify
    python scripts/setup_ocr_model.py --check   # verify only; exit 1 if not ready

Downloading the model means accepting the OCRia-nano model licence (LlamaIndex,
OpenRAIL-M based, with commercial-use thresholds). It is printed on first pull and
installed as LICENSE next to the model files. Pulling again is a no-op when the
installed package is current and complete.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.domain.extraction import ExtractionError  # noqa: E402
from app.infrastructure.ocr.liteparse_provider import MODEL_DIR_ENV, LiteParseOCRProvider  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verify only, do not download")
    args = parser.parse_args()

    settings = get_settings()
    if settings.ocr_model_dir is not None:
        settings.ocr_model_dir.mkdir(parents=True, exist_ok=True)
        os.environ[MODEL_DIR_ENV] = str(settings.ocr_model_dir)
    print(f"model directory: {os.environ.get(MODEL_DIR_ENV, '(liteparse default)')}")

    if not args.check:
        from liteparse import models

        spec = f"{settings.ocr_backend}@{settings.ocr_model_version}"
        print(f"pulling {spec} ...")
        models.pull(spec)

    try:
        provider = LiteParseOCRProvider.from_settings(settings)
    except ExtractionError as exc:
        print(f"NOT READY: {exc.code.value}: {exc}")
        return 1
    engine = provider.engine
    print(f"READY: liteparse {engine.provider_version}, {engine.ocr_backend} {engine.model_version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

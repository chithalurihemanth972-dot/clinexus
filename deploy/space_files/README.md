---
title: CLINEXUS demo API
emoji: 🩺
colorFrom: green
colorTo: blue
sdk: gradio
python_version: "3.10"
app_file: app.py
pinned: false
license: agpl-3.0
---

Backend for the CLINEXUS hackathon prototype (EPOCH ZERO, PS 2.1). **Synthetic data only. Not a medical device; it does
not diagnose or decide.** It rebuilds one cited timeline from scattered records.

- Digital PDF text: PyMuPDF (AGPL-3.0). This repository is the corresponding source.
- Scans and photos: LiteParse with the OCRia-nano model (separate model licence), downloaded on first start.
- Facts are proposed by Gemini and kept only if their quote is found on the page.
- Synthetic patients are derived from Synthea (Apache-2.0). MRI film images are de-identified public JPGs (Apache-2.0).

Set the Space secret `GEMINI_API_KEY`. The demo has no sign-in: roles are a demonstration of role views.

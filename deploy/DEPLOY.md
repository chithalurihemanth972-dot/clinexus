# Deploy: backend on Hugging Face Spaces (Gradio SDK, no Docker), frontend on Vercel

The browser only talks to the Vercel site. Vercel forwards `/api/*` to the Space, so cookies (the 15-minute unlock) stay
same-origin and no CORS setup is needed.

## 1. Backend (Hugging Face Space, Docker, public)
1. Create a Space: SDK **Gradio**, hardware CPU basic, visibility **Public**, name e.g. `clinexus-demo`.
2. Space Settings > Variables and secrets > add **Secret** `GEMINI_API_KEY` (your key; never put it in a file).
3. Build the folder: `backend\.venv\Scripts\python deploy\make_space.py`  (creates `deploy\space`)
4. Push it:
   ```
   git clone https://huggingface.co/spaces/<user>/<space> hf_space
   robocopy deploy\space hf_space /E /XD .git
   cd hf_space && git add -A && git commit -m "CLINEXUS demo API" && git push
   ```
   (git asks for your HF username and an access token with write permission; type it only there.)
5. Wait for "Running" (first start downloads the 95 MB OCR model, about 1-2 minutes). Test: `https://<user>-<space>.hf.space/api/v1/demo/patients` returns JSON.

## 2. Frontend (Vercel)
1. `cd frontend`, copy `vercel.json.template` to `vercel.json`, replace `SPACE_HOST` with `<user>-<space>.hf.space`.
2. `vercel login`, then `vercel --prod`.

## Before the jury
- A free Space sleeps after inactivity: open the link 2 minutes before to wake it.
- The Space disk is temporary: added documents and the access log reset when it restarts.
- At most 30 added documents per hour across all records (DEMO_UPLOADS_PER_HOUR).

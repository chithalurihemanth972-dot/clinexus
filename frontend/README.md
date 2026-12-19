# CLINEXUS demo UI

Synthetic demo data only. The role switch shows role views; it is not sign-in.

    # 1. API (from backend/), demo mode on
    DEMO_MODE=true .venv/Scripts/python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
    # 2. UI (from frontend/)
    npm install && npm run dev        # http://127.0.0.1:5173  (proxies /api to :8000)

Needs the generated reconstruction: `python scripts/reconstruct.py` in backend/.

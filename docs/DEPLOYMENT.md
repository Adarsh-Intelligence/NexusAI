# NexusAI — Render & Vercel Deployment Guide

## 1. Backend Deployment on Render

The repository includes a Render Blueprint ([render.yaml](../render.yaml)) and production [Dockerfile](../backend/Dockerfile).

### Steps (Blueprint — Recommended)

1. Push the latest repository to GitHub.
2. In **Render Dashboard**, click **New → Blueprint** and select `Adarsh-Intelligence/NexusAI`.
3. Render will automatically provision:
   - **`nexusai-db`** (PostgreSQL database)
   - **`nexusai-backend`** (Python 3.12 FastAPI Web Service running `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`)
4. Set the prompted environment variables in Render:
   - `CORS_ORIGINS`: e.g. `["https://your-app.vercel.app"]` (no wildcard `*` in production)
   - `GROQ_API_KEY` (and optionally `GEMINI_API_KEY`, `OPENAI_API_KEY`, `HF_TOKEN`)
   - `JWT_SECRET_KEY` is auto-generated securely (`generateValue: true`).
5. Verify health after deploy:
   - `GET https://<your-render-service>.onrender.com/api/v1/health` → `{"status":"healthy","app":"NexusAI"}`
   - `GET https://<your-render-service>.onrender.com/api/v1/ready` → `{"status":"ready","database":"connected"}`

> **Note:** `app/core/config.py` automatically normalizes Render's `postgres://` / `postgresql://` connection strings to `postgresql+psycopg://`.

---

## 2. Frontend Deployment on Vercel

The frontend lives in `frontend/` and includes [vercel.json](../frontend/vercel.json) to proxy `/api/*`, `/docs`, and `/openapi.json` to your Render backend (avoiding cross-origin issues).

### Steps

1. In **Vercel Dashboard**, click **Add New → Project** and import `Adarsh-Intelligence/NexusAI`.
2. Set **Root Directory** to `frontend`.
3. Leave **Framework Preset** as **Other** (static site, no build step required).
4. If your Render backend URL is different from `https://nexusai-backend.onrender.com`, update the `destination` URLs in `frontend/vercel.json` before deploying.
5. Deploy! Your Vercel URL (e.g. `https://nexusai.vercel.app`) will serve the NexusAI chatbot UI and proxy API requests to Render.
6. Add your Vercel URL to `CORS_ORIGINS` on Render (e.g. `["https://nexusai.vercel.app"]`).

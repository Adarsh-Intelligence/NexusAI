# NexusAI — Railway & Vercel Deployment Guide

## 1. Backend Deployment on Railway

The backend includes [railway.toml](../backend/railway.toml) and [Dockerfile](../backend/Dockerfile) configured for Railway.

### Steps

1. Go to **https://railway.app** and click **New Project → Deploy from GitHub repo**.
2. Select **`Adarsh-Intelligence/NexusAI`**.
3. Open the backend service **Settings**:
   - Set **Root Directory** to `backend`.
   - Railway will automatically use [backend/railway.toml](../backend/railway.toml) and [backend/Dockerfile](../backend/Dockerfile) (`alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`).
4. In the same Railway project, click **+ New → Database → Add PostgreSQL**.
5. In the backend service **Variables** tab, add:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` *(Railway's `postgresql://` URI is automatically normalized to `postgresql+psycopg://` by `app/core/config.py`)*
   - `APP_NAME` = `NexusAI`
   - `APP_ENV` = `production`
   - `DEBUG` = `false`
   - `LOG_LEVEL` = `INFO`
   - `JWT_SECRET_KEY` = *(strong random secret, minimum 32 characters)*
   - `CORS_ORIGINS` = `["https://your-app.vercel.app"]` *(update with your Vercel URL after Step 2)*
   - `RAG_GENERATION_PROVIDER` = `groq`
   - `GROQ_API_KEY` = *(your Groq API key)*
   - Optional fallback keys: `GEMINI_API_KEY`, `OPENAI_API_KEY`, `HF_TOKEN`
6. In **Settings → Networking**, click **Generate Domain** (e.g. `https://nexusai-backend.up.railway.app`).
7. Verify health:
   - `GET https://<your-railway-domain>/api/v1/health` → `{"status":"healthy","app":"NexusAI"}`
   - `GET https://<your-railway-domain>/api/v1/ready` → `{"status":"ready","database":"connected"}`

---

## 2. Frontend Deployment on Vercel

The frontend lives in `frontend/` and includes [vercel.json](../frontend/vercel.json) to proxy `/api/*`, `/docs`, and `/openapi.json` to your Railway backend.

### Steps

1. Update the `destination` URLs in `frontend/vercel.json` to match your generated Railway domain (e.g. `https://<your-railway-domain>/api/:path*`) and push to GitHub.
2. In **Vercel Dashboard** (`https://vercel.com/new`), import **`Adarsh-Intelligence/NexusAI`**.
3. Set **Root Directory** to `frontend` and **Framework Preset** to `Other`.
4. Click **Deploy**.
5. Copy your live Vercel URL and update `CORS_ORIGINS` in Railway Variables (e.g. `["https://nexusai.vercel.app"]`).

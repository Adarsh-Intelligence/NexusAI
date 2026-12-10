# NexusAI

NexusAI is an AI-powered knowledge, research, and reasoning platform designed to support multi-source knowledge ingestion, intelligent retrieval, AI-powered analysis, multi-agent workflows, memory, and research automation.

## Live Deployment

- **Frontend (Vercel):** https://nexusai-frontend-teal.vercel.app
- **Backend API (Render):** https://nexusai-backend-r16j.onrender.com
- **Health Check:** https://nexusai-backend-r16j.onrender.com/api/v1/health

## Implemented Features

- **Backend Foundation:** FastAPI, SQLAlchemy 2.0 (sync), Alembic migrations, structured JSON logging with secret redaction, request-ID middleware, CORS, and standardized `ErrorResponse` handling.
- **Authentication & User Management:** Argon2id password hashing, JWT access + rotating refresh tokens with reuse detection, session management, single-use password reset tokens, auth rate limiting, failed-login lockout, and RBAC (`user`, `admin`).
- **Multi-Provider AI Layer (`app/ai/`):** Unified `LLMProvider` interface (`generate`, `stream`, `embed`) with adapters for **Google Gemini**, **OpenAI**, **Groq**, and **Hugging Face**, plus `MockProvider` for offline tests and `TaskRouter` with retries, exponential backoff, and automatic fallback across 12 task-routing assignments.
- **Chat & Conversations:** Persistent multi-turn conversations (`conversations` and `messages` tables), context window management, and JSON + SSE streaming responses.
- **Document & Image Attachments:** Upload PDF, DOCX, TXT, MD, CSV, JSON, and image files (`POST /api/v1/documents/upload`) with automatic text extraction injected into chat context.
- **Chatbot UI (`frontend/index.html`):** Dark-mode chatbot interface with conversation history, Sign In / Register modal, `+` file/image attachment picker, and Markdown/code-block/table rendering.

## Repository Structure

```text
NexusAI/
├── backend/       # FastAPI + PostgreSQL backend, Alembic migrations, AI layer, and tests
├── frontend/      # Chatbot UI (index.html) and Vercel proxy configuration (vercel.json)
├── docs/          # Deployment guide, audit report, and implementation progress
├── render.yaml    # Render Blueprint (PostgreSQL + FastAPI Web Service)
├── .gitignore
└── README.md
```

## Documentation & Guides

- **Backend Setup, Migrations & Testing:** [backend/README.md](backend/README.md)
- **Render & Vercel Deployment:** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- **Implementation Progress:** [docs/IMPLEMENTATION_PROGRESS.md](docs/IMPLEMENTATION_PROGRESS.md)
- **Phase 1 Audit Report:** [docs/PHASE1_AUDIT_REPORT.md](docs/PHASE1_AUDIT_REPORT.md)

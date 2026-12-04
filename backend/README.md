# NexusAI Backend

Production-oriented FastAPI and PostgreSQL backend foundation for NexusAI.

## Project Overview

This service provides the core infrastructure for NexusAI using a modular monolithic architecture:

```text
API Layer → Application Layer (future) → Service Layer → Repository Layer → Database Layer
```

Core infrastructure (configuration, structured JSON logging, centralized exception handling, request ID propagation, CORS, and SQLAlchemy/Alembic database management) is cleanly separated from business logic so future modules can be added independently.

## Technology Stack

- **Runtime:** Python 3.12
- **Web Framework:** FastAPI, Uvicorn
- **Database:** PostgreSQL, SQLAlchemy 2.0 (synchronous), Psycopg 3
- **Migrations:** Alembic
- **Configuration & Validation:** Pydantic v2, Pydantic Settings
- **Logging:** Python `logging` with structured JSON output
- **Testing:** Pytest, HTTPX, `pytest-asyncio`
- **Code Quality:** Ruff, MyPy

## Project Structure

```text
backend/
├── app/
│   ├── main.py                      # Application factory & lifespan management
│   ├── core/
│   │   ├── config.py                # Pydantic Settings (app, DB, AI providers, JWT)
│   │   ├── logging.py               # Structured JSON logger, contextvar request ID & redaction
│   │   ├── exceptions.py            # Centralized exception handlers & ErrorResponse
│   │   ├── rate_limit.py            # Sliding-window rate limiter for auth endpoints
│   │   └── security.py              # Request ID, Argon2id hashing & JWT utilities
│   ├── db/
│   │   ├── base.py                  # SQLAlchemy DeclarativeBase & naming conventions
│   │   ├── engine.py                # Engine creation & connectivity check
│   │   └── session.py               # Session factory & get_db dependency
│   ├── api/v1/
│   │   ├── router.py                # API v1 router
│   │   ├── dependencies.py          # Shared API, auth, rate-limit & RBAC dependencies
│   │   └── endpoints/
│   │       ├── auth.py              # /auth/* registration, login, refresh, logout, reset
│   │       ├── health.py            # /health and /ready endpoints
│   │       └── users.py             # /users/* profile, password, account & admin routes
│   ├── middleware/
│   │   └── request_context.py       # Request ID & structured request logging middleware
│   ├── models/
│   │   ├── auth.py                  # UserSession, RefreshToken, PasswordResetToken
│   │   └── user.py                  # User & UserRole
│   ├── schemas/
│   │   ├── auth.py                  # Auth, token & session Pydantic schemas
│   │   └── user.py                  # User profile & account Pydantic schemas
│   ├── repositories/
│   │   ├── auth_repository.py       # Session, refresh token & reset token persistence
│   │   └── user_repository.py       # User persistence & lockout tracking
│   ├── services/
│   │   ├── auth_service.py          # Auth, token rotation, reuse detection & reset logic
│   │   └── user_service.py          # Profile, password change & account lifecycle logic
│   └── utils/                       # Shared utilities
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/                    # Database migration scripts
├── tests/
│   ├── conftest.py                  # Isolated test fixtures
│   ├── unit/                        # Unit tests (config, security, logging, exceptions)
│   └── integration/                 # Integration tests (API, auth/users, database)
├── alembic.ini
├── pyproject.toml
├── requirements.txt
└── .env.example
```

## Installation & Virtual Environment Setup

From `NexusAI/backend`:

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

```bash
# macOS / Linux
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Environment Setup

Copy `.env.example` to `.env` and update values for your local environment:

```powershell
Copy-Item .env.example .env
```

Required variables:

| Variable | Description | Example |
|---|---|---|
| `APP_NAME` | Application display name | `NexusAI` |
| `APP_ENV` | `development`, `staging`, `production`, or `test` | `development` |
| `APP_VERSION` | Semantic version | `0.1.0` |
| `DEBUG` | Enable debug mode (`false` in production) | `true` |
| `API_V1_PREFIX` | Versioned API base path | `/api/v1` |
| `DATABASE_URL` | PostgreSQL SQLAlchemy URI (`postgresql+psycopg://...`) | `postgresql+psycopg://postgres:postgres@localhost:5432/nexusai` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` | `INFO` |
| `CORS_ORIGINS` | Allowed origins (JSON array or comma-separated) | `["http://localhost:3000","http://localhost:5173"]` |

### AI Provider & Task Routing Configuration

`app/core/config.py` provides centralized `SecretStr`-backed configuration for four AI providers (**Google Gemini**, **OpenAI**, **Groq**, **Hugging Face**), 12 task-specific routing assignments (`*_PROVIDER` with optional `*_MODEL` overrides), and future infrastructure placeholders (`REDIS_URL`, `QDRANT_*`, `NEO4J_*`, `S3_*`).

- Provider API keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, `HF_TOKEN`) are optional at startup unless the provider is used.
- Supported provider names: `gemini`, `openai`, `groq`, `huggingface`.
- See [.env.example](.env.example) for the full list of variables and defaults.

Never commit `.env` or hardcode secrets.

## PostgreSQL Setup

Create a PostgreSQL database matching your `DATABASE_URL` (for example `nexusai`):

```sql
CREATE DATABASE nexusai;
```

## Server Startup

From `NexusAI/backend` with the virtual environment activated:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive OpenAPI documentation (enabled in non-production environments by default):

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## API Endpoints

### `GET /api/v1/health`

Verifies that the application process is running.

```json
{
  "status": "healthy",
  "app": "NexusAI"
}
```

### `GET /api/v1/ready`

Verifies that the application and PostgreSQL database connection are ready.

- `200 OK`:
  ```json
  {
    "status": "ready",
    "database": "connected"
  }
  ```
- `503 Service Unavailable`:
  ```json
  {
    "status": "not_ready",
    "database": "unavailable"
  }
  ```

### Phase 2: Authentication & User Management (`/api/v1/auth`, `/api/v1/users`)

- `POST /api/v1/auth/register` — Register a new user account (Argon2id hashing)
- `POST /api/v1/auth/login` — Authenticate by email or username, create session, issue JWT access & refresh tokens
- `POST /api/v1/auth/refresh` — Rotate refresh token with reuse detection
- `POST /api/v1/auth/logout` — Revoke current session
- `POST /api/v1/auth/logout-all` — Revoke all active sessions
- `GET /api/v1/auth/sessions` / `DELETE /api/v1/auth/sessions/{session_id}` — List or revoke owned sessions
- `POST /api/v1/auth/password-reset/request` / `confirm` — Single-use password recovery
- `GET /api/v1/users/me`, `PATCH /api/v1/users/me`, `POST /api/v1/users/me/change-password`, `POST /api/v1/users/me/deactivate`, `DELETE /api/v1/users/me`
- `GET /api/v1/users` — Admin-only paginated user list (RBAC)

### Phase 3: AI Provider Layer (`/api/v1/providers`)

- `GET /api/v1/providers/status` — Authenticated inspection of configured AI providers and 12 task-routing assignments (never exposes API keys)

### Phase 4: Chat & Conversations (`/api/v1/conversations`)

- `POST /api/v1/conversations`, `GET /api/v1/conversations` — Create and list user-owned conversations
- `GET /api/v1/conversations/{id}`, `DELETE /api/v1/conversations/{id}` — Retrieve history or delete owned conversation
- `POST /api/v1/conversations/{id}/messages` — Send a message and receive AI response (JSON or `stream: true` SSE)

## Migration Commands (Alembic)

From `NexusAI/backend`:

```bash
# Check current migration revision
alembic current

# Create a new migration (after adding models in app/models/)
alembic revision --autogenerate -m "describe change"

# Apply all pending migrations
alembic upgrade head

# Roll back the most recent migration
alembic downgrade -1
```

## Testing Commands

Tests run with isolated test configuration and do not touch your development database.

```bash
# Run all unit and integration tests
pytest

# Run with verbose output
pytest -v

# Run against a dedicated test PostgreSQL database (optional)
TEST_DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/nexusai_test" pytest
```

## Code Quality Commands

```bash
# Lint and check formatting with Ruff
ruff check .
ruff format --check .

# Static type checking with MyPy
mypy app tests
```

## Troubleshooting

- **`ValidationError` on startup (`DATABASE_URL` missing):** Ensure `.env` exists in `backend/` (copied from `.env.example`) or `DATABASE_URL` is exported in your environment.
- **`GET /api/v1/ready` returns `503`:** Verify PostgreSQL is running, the `nexusai` database exists, and `DATABASE_URL` credentials/port are correct.
- **`Wildcard '*' in CORS_ORIGINS is not allowed in production`:** Set explicit origins in `CORS_ORIGINS` when `APP_ENV=production` and `CORS_ALLOW_CREDENTIALS=true`.
- **Alembic cannot find `app`:** Run `alembic` commands from the `backend/` directory so `prepend_sys_path = .` in `alembic.ini` resolves `app`.

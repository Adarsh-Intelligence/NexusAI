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
│   ├── main.py                  # Application factory & lifespan management
│   ├── core/
│   │   ├── config.py            # Pydantic Settings configuration
│   │   ├── logging.py           # Structured JSON logger & contextvar request ID
│   │   ├── exceptions.py        # Centralized exception handlers & ErrorResponse
│   │   └── security.py          # Request ID validation & credential redaction
│   ├── db/
│   │   ├── base.py              # SQLAlchemy DeclarativeBase & naming conventions
│   │   ├── engine.py            # Engine creation & connectivity check
│   │   └── session.py           # Session factory & get_db dependency
│   ├── api/v1/
│   │   ├── router.py            # API v1 router
│   │   ├── dependencies.py      # Shared API dependencies
│   │   └── endpoints/health.py  # /health and /ready endpoints
│   ├── middleware/
│   │   └── request_context.py   # Request ID & structured request logging middleware
│   ├── models/                  # Reserved for future ORM models
│   ├── schemas/                 # Reserved for future Pydantic schemas
│   ├── repositories/            # Reserved for future data access repositories
│   ├── services/                # Reserved for future business services
│   └── utils/                   # Shared utilities
├── alembic/                     # Alembic migration scripts and env.py
├── tests/
│   ├── conftest.py              # Isolated test fixtures
│   ├── unit/                    # Unit tests
│   └── integration/             # Integration tests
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

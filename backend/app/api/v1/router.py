"""API v1 router registration."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import auth, conversations, documents, health, providers, users

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(providers.router)
api_router.include_router(conversations.router)
api_router.include_router(documents.router)

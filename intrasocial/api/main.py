"""FastAPI application factory and lifespan configuration."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from intrasocial.api.routes import auth, integrations, messages, posts, users
from intrasocial.config import settings
from intrasocial.core.database import init_database


def create_app(db_path: Path | None = None, seed_demo: bool | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_db = db_path or settings.db_path

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.db_path = resolved_db
        await init_database(db_path=resolved_db, seed_demo=seed_demo)
        yield

    application = FastAPI(
        title="IntraSocial REST API",
        description="LAN-based internal social media platform with E2EE messaging.",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.db_path = resolved_db

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health", tags=["System"])
    async def health_check() -> dict[str, str]:
        return {"status": "ok", "service": "intrasocial-api"}

    application.include_router(auth.router)
    application.include_router(users.router)
    application.include_router(posts.router)
    application.include_router(messages.router)
    application.include_router(integrations.router)
    return application


app = create_app()

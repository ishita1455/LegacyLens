"""
LegacyLens FastAPI application entry point.

Run with::

    uvicorn backend.main:app --reload

Swagger UI:  http://localhost:8000/docs
ReDoc:       http://localhost:8000/redoc
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import get_settings
from backend.routers import chat, explain, export, graph, health, repositories, retrieval

# Load .env file on startup (if present).  This is a no-op when env vars
# are already set (e.g. in Docker / CI), so it's always safe to call.
load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — refresh settings after .env is loaded."""
    # Re-read settings now that dotenv has been loaded so cached values
    # reflect the .env file when running outside Docker.
    get_settings.cache_clear()
    yield


def create_app() -> FastAPI:
    """Factory function — returns a configured FastAPI instance."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=settings.app_description,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ------------------------------------------------------------------
    # CORS — allow the future React frontend to call the API
    # ------------------------------------------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Routers
    # ------------------------------------------------------------------
    app.include_router(health.router)
    app.include_router(repositories.router)
    app.include_router(graph.router)
    app.include_router(retrieval.router)
    app.include_router(explain.router)
    app.include_router(export.router)
    app.include_router(chat.router)

    return app


app = create_app()

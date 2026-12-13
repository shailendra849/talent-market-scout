"""FastAPI application entry point for Talent Market Scout."""

import os
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.api.session_manager import InMemorySessionManager

DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def get_cors_origins() -> list[str]:
    """Read comma-separated allowed CORS origins from ``CORS_ORIGINS``."""
    raw = os.getenv("CORS_ORIGINS", "")
    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip()
    ]
    return origins or list(DEFAULT_CORS_ORIGINS)


def create_app(*, graph: Any = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="Talent Market Scout API",
        version="1.0.0",
        description="Backend API bridging the React UI to the LangGraph Talent Market Scout Agent.",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.state.session_manager = InMemorySessionManager(graph=graph)
    application.include_router(api_router)
    return application


app = create_app()

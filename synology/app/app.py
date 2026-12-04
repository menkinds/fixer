"""Web app. Health endpoint, agent API, and web UI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import __version__, db, tachikoma
from .api import router as api_router
from .mcp import router as mcp_router
from .oauth import router as oauth_router
from .logging_setup import get_logger
from .ui import router as ui_router

log = get_logger("fixer.app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()  # Apply the schema on process start.
    log.info("database ready")
    tachikoma.start()
    try:
        yield
    finally:
        tachikoma.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="fixer", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        # No database call. No environment values.
        return {"status": "ok", "app": "fixer", "version": __version__}

    app.include_router(api_router)
    app.include_router(mcp_router)
    app.include_router(oauth_router)
    app.include_router(ui_router)  # Keep last: it has the /{lane} routes.
    return app


app = create_app()

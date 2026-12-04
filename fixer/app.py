"""Web app. Step 1 has the health endpoint only."""

from fastapi import FastAPI

from . import __version__
from .logging_setup import get_logger

log = get_logger("fixer.app")


def create_app() -> FastAPI:
    app = FastAPI(title="fixer", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        # No database call. No environment values.
        return {"status": "ok", "app": "fixer", "version": __version__}

    return app


app = create_app()

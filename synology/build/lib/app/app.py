"""Web app. Health endpoint, agent API, and web UI."""

from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, db, debug_fixture, scheduler, tachikoma
from .config import load_settings
from .api import file_router as api_file_router, router as api_router
from .mcp import router as mcp_router
from .oauth import router as oauth_router
from .pending import router as pending_router
from .logging_setup import get_logger
from .ui import Refused, error_page, router as ui_router, wants_error_page
from starlette.exceptions import HTTPException as StarletteHTTPException

log = get_logger("fixer.app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    debug_fixture.guard()
    db.init_db()  # Apply the schema on process start.
    db.run_startup_migrations()
    log.info("database ready")
    if debug_fixture.enabled():
        log.warning("DEBUG_FIXTURE=1: fake data, no scheduler, no tachikoma")
    else:
        tachikoma.start()
        try:
            scheduler.start(load_settings())
        except ValueError as e:
            log.warning("scheduler not started: %s", e)
    try:
        yield
    finally:
        scheduler.stop()
        tachikoma.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="fixer", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.exception_handler(StarletteHTTPException)
    async def on_http_error(request: Request, exc: StarletteHTTPException):
        if wants_error_page(request):
            return error_page(request, exc.status_code, exc.page_message if isinstance(exc, Refused) else None)
        return await http_exception_handler(request, exc)

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(request: Request, exc: RequestValidationError):
        if wants_error_page(request):
            return error_page(request, 422)
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(Exception)
    async def on_server_error(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        if wants_error_page(request):
            try:
                return error_page(request, 500)
            except Exception:
                log.exception("error page failed")
        return PlainTextResponse("Internal Server Error", status_code=500)

    @app.get("/health")
    def health() -> dict[str, str]:
        # No database call. No environment values.
        return {"status": "ok", "app": "fixer", "version": __version__}

    static_dir = Path(__file__).parent / "static"

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        # Root scope needs the root path. No cache, so updates arrive at once.
        return FileResponse(
            static_dir / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"}
        )

    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    app.include_router(api_router)
    app.include_router(api_file_router)
    app.include_router(mcp_router)
    app.include_router(oauth_router)
    app.include_router(pending_router)
    app.include_router(ui_router)  # Keep last: it has the /{lane} routes.
    return app


app = create_app()

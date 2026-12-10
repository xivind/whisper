import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings

from whisper.clock import Clock, utcnow
from whisper.db import database, open_database
from whisper.logging_setup import configure_logging
from whisper.mcp_server import build_mcp
from whisper.service import Service
from whisper.settings import Settings
from whisper.templating import STATIC
from whisper.web.routes import router

STATE_CHANGING = {"POST", "PUT", "PATCH", "DELETE"}


async def _purge_loop(service: Service) -> None:
    log = logging.getLogger("whisper.purge")
    while True:
        try:
            await asyncio.to_thread(service.purge_expired)
        except Exception:
            log.exception("purge failed")
        await asyncio.sleep(3600)


async def same_origin(request: Request, call_next):
    if request.method in STATE_CHANGING and not request.url.path.startswith("/mcp"):
        origin = request.headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Cross-origin request refused."}, status_code=403)
    return await call_next(request)


async def mcp_get_not_allowed(request: Request, call_next):
    if request.method == "GET" and request.url.path == "/mcp":
        return JSONResponse({"detail": "This MCP endpoint accepts POST."},
                            status_code=405, headers={"Allow": "POST"})
    return await call_next(request)


def create_app(settings: Settings, *, clock: Clock = utcnow, start_purge: bool = True) -> FastAPI:
    service = Service(clock=clock)
    mcp = build_mcp(service)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        open_database(settings.db_path)
        task = None
        if start_purge:
            task = asyncio.create_task(_purge_loop(service))
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            database.close()

    app = FastAPI(title="Whisper", lifespan=lifespan)
    app.state.settings = settings
    app.state.service = service
    app.state.clock = clock
    app.middleware("http")(same_origin)
    app.middleware("http")(mcp_get_not_allowed)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    app.include_router(router)

    @app.get("/health")
    def health():
        try:
            database.execute_sql("SELECT 1")
        except Exception:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ok"}

    app.mount("/", mcp.streamable_http_app(
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    ))
    return app


def app_from_env() -> FastAPI:
    configure_logging()
    return create_app(Settings.from_env())

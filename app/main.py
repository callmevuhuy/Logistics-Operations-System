"""FastAPI application factory, health checks, and web/API mounts (NFR-10, NFR-11)."""

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.core.db import check_db_ready
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, set_correlation_id
from app.modules.admin.api import router as admin_api_router
from app.modules.admin.web import router as admin_web_router
from app.modules.ai_proxy.web import router as ai_proxy_web_router
from app.modules.attachments.api import router as attachments_api_router
from app.modules.auth.api import router as auth_api_router
from app.modules.auth.web import router as auth_web_router
from app.modules.catalogs.api import router as catalogs_api_router
from app.modules.customers.api import router as customers_api_router
from app.modules.dashboard.api import router as dashboard_api_router
from app.modules.exports.api import router as exports_api_router
from app.modules.orders.api import router as orders_api_router
from app.modules.payments.api import router as payments_api_router
from app.modules.public_site.api import admin_cms_router, public_api_router
from app.modules.public_site.web import router as public_web_router
from app.modules.quotes.api import router as quotes_api_router
from app.modules.rental.api import router as rental_api_router
from app.modules.requests.api import router as requests_api_router
from app.modules.resources.api import router as resources_api_router
from app.modules.surcharges.api import router as surcharges_api_router
from app.modules.transport.api import router as transport_api_router
from app.modules.warehouse.api import router as warehouse_api_router

WEB_DIR = Path(__file__).resolve().parent / "web"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
    )
    register_exception_handlers(app)

    @app.middleware("http")
    async def correlation_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        cid = set_correlation_id(request.headers.get("X-Correlation-ID"))
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/static/") and settings.app_env != "production":
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        if "text/html" in response.headers.get("content-type", ""):
            if request.url.path in {"/api/v1/docs", "/redoc", "/docs/oauth2-redirect"}:
                response.headers["Content-Security-Policy"] = (
                    "default-src 'self'; "
                    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                    "img-src 'self' data: https://fastapi.tiangolo.com; "
                    "object-src 'none'; frame-ancestors 'none'"
                )
            else:
                response.headers["Content-Security-Policy"] = (
                    "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "object-src 'none'; frame-ancestors 'none'"
                )
        return response

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["ops"])
    def readyz() -> JSONResponse:
        if check_db_ready():
            return JSONResponse(status_code=200, content={"status": "ready"})
        return JSONResponse(status_code=503, content={"status": "not_ready"})

    api_v1 = APIRouter(prefix="/api/v1")

    @api_v1.get("/ping", tags=["ops"])
    def ping() -> dict[str, str]:
        return {"status": "ok", "version": "v1"}

    api_v1.include_router(auth_api_router)
    api_v1.include_router(admin_api_router)
    api_v1.include_router(attachments_api_router)
    api_v1.include_router(catalogs_api_router)
    api_v1.include_router(customers_api_router)
    api_v1.include_router(requests_api_router)
    api_v1.include_router(quotes_api_router)
    api_v1.include_router(orders_api_router)
    api_v1.include_router(surcharges_api_router)
    api_v1.include_router(payments_api_router)
    api_v1.include_router(resources_api_router)
    api_v1.include_router(transport_api_router)
    api_v1.include_router(rental_api_router)
    api_v1.include_router(warehouse_api_router)
    api_v1.include_router(dashboard_api_router)
    api_v1.include_router(exports_api_router)
    api_v1.include_router(admin_cms_router)
    api_v1.include_router(public_api_router)

    app.include_router(api_v1)
    app.include_router(auth_web_router)
    app.include_router(admin_web_router)
    app.include_router(ai_proxy_web_router)
    app.include_router(public_web_router)

    static_dir = WEB_DIR / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    return app


app = create_app()

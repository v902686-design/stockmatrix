"""FastAPI application factory.  Run:  uvicorn api.asgi:app --host 0.0.0.0 --port 8000
Docs (interactive): /docs   ·   schema: /openapi.json"""
import contextlib
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from stockmatrix import inbox, jobs, service

from . import API_PREFIX, security, settings
from .jsonutil import CleanJSON
from .routes import account, admin, diagnostics, journal, market, planner, research, watchlists


def _err(status, code, message, **extra):
    return CleanJSON({"error": {"code": code, "message": message, **extra}}, status_code=status)


def create_app(init_services=True):
    """`init_services=False` lets tests install their own cache and analytics first."""
    if not os.environ.get("API_SECRET") and not settings.dev_auth_enabled():
        raise RuntimeError("Set API_SECRET (a long random string) to run the API, or API_DEV_AUTH=1 for local development.")
    if os.environ.get("API_SECRET") and len(os.environ["API_SECRET"]) < 32:
        raise RuntimeError("API_SECRET must be at least 32 characters. Generate one with:  python -c \"import secrets; print(secrets.token_urlsafe(48))\"")

    @contextlib.asynccontextmanager
    async def lifespan(app):
        if init_services:
            service.init()
            jobs.start(service.cache())            # nightly scans; SCHEDULER=0 switches the scheduler off (for a second instance)
            if os.environ.get("STOCKMATRIX_FLOW_RECORDER") == "1":   # live order-flow recorder in a background thread (one instance only)
                from stockmatrix import flowrecorder
                flowrecorder.start_in_background()
        yield

    app = FastAPI(title="StockMatrix API", version="1.0.0", lifespan=lifespan, default_response_class=CleanJSON,
                  description="Indian stock research. Sign in with Google (POST /auth/google), then send `Authorization: Bearer <token>`.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins(), allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])

    @app.exception_handler(service.QuotaExceeded)
    async def _quota(request: Request, e):
        return _err(429, "quota_exceeded", str(e))

    @app.exception_handler(service.AnalysisError)
    async def _analysis(request: Request, e):
        return _err(422, "analysis_error", str(e))

    @app.exception_handler(HTTPException)
    async def _http(request: Request, e: HTTPException):
        d = e.detail
        if isinstance(d, dict) and "code" in d:
            return _err(e.status_code, d["code"], d.get("message", ""), **{k: v for k, v in d.items() if k not in ("code", "message")})
        return _err(e.status_code, "error" if e.status_code != 404 else "not_found", str(d))

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, e: RequestValidationError):
        first = (e.errors() or [{}])[0]
        where = ".".join(str(p) for p in first.get("loc", []) if p not in ("query", "body", "path"))
        return _err(422, "invalid_request", f"{where}: {first.get('msg', 'invalid value')}".strip(": "))

    @app.exception_handler(Exception)
    async def _crash(request: Request, e: Exception):
        """Anything unexpected: tell the admin inbox, and give the visitor a plain message instead of a stack trace."""
        try:
            e._sm_reported = True                                   # so the log handler does not file the same crash again
        except Exception:
            pass
        route = request.scope.get("route")
        place = f"{request.method} {getattr(route, 'path', request.url.path)}"
        inbox.report(service.cache(), "server", f"{type(e).__name__}: {e}", inbox.describe(e), place)
        return _err(500, "server_error", "Something went wrong on our side. The team has been told.")

    for r in (account.router, market.router, research.router, planner.router, journal.router, watchlists.router, admin.router, diagnostics.router):
        app.include_router(r, prefix=API_PREFIX)
    return app

"""Laptop monitor API: resource usage, VPN status and internet speed."""
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from monitor import Monitor
from speedtest import run_speed_test

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

log = logging.getLogger("uvicorn.error")
monitor = Monitor()
speed_test_lock = threading.Lock()


@asynccontextmanager
async def lifespan(_: FastAPI):
    monitor.start()
    yield
    monitor.stop()


# No interactive API docs: nothing uses them, and they load scripts from a CDN.
app = FastAPI(title="Laptop Monitor", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# The API describes this machine, so only answer requests addressed to localhost.
# This also stops DNS rebinding, where a website points its own name at 127.0.0.1.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


def from_another_site(request: Request) -> bool:
    """True if a page on another site made this request (CSRF)."""
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return True
    # Another site cannot add this header without a CORS preflight, which is never approved.
    return request.method not in ("GET", "HEAD") and "x-laptop-monitor" not in request.headers


@app.middleware("http")
async def protect(request: Request, call_next):
    is_api = request.url.path.startswith("/api/")
    if is_api and from_another_site(request):
        log.warning("Blocked %s %s from another site", request.method, request.url.path)
        response = JSONResponse({"detail": "Requests from other sites are not allowed"}, 403)
    else:
        response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    if is_api:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/status")
def status():
    return monitor.snapshot()


@app.post("/api/speedtest")
def speedtest():
    if not speed_test_lock.acquire(blocking=False):
        raise HTTPException(409, "A speed test is already running")
    try:
        return run_speed_test()
    except OSError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        speed_test_lock.release()


# Serve the built React app. In development, use the Vite server instead.
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")

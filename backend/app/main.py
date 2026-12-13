"""ScopeCheck FastAPI app: issuer API, public API, and the React UI (portal and verify page)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import issuer, portal, public
from app.config import get_settings
from app.context import build_context, ensure_trust_anchors
from app.core.lifecycle import LifecycleError
from app.domains import load_domains
from app.registry.chain import ChainError
from app.registry.client import RegistryError
from app.services.collector import NotACredential, NotFound
from app.services.issuance import IssuanceError
from app.services.signup import SignupError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    load_domains(settings)
    ctx = build_context(settings)
    ensure_trust_anchors(ctx)
    ctx.queue.start()
    app.state.ctx = ctx
    yield
    await ctx.aclose()


app = FastAPI(
    title="ScopeCheck",
    version="0.1.0",
    description="Not just a real certificate: a certificate from someone allowed to issue it.",
    lifespan=lifespan,
)


def _error(status: int):
    async def handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content={"detail": str(exc)})
    return handler


app.add_exception_handler(IssuanceError, _error(400))
app.add_exception_handler(LifecycleError, _error(400))
app.add_exception_handler(SignupError, _error(400))
app.add_exception_handler(NotACredential, _error(400))
app.add_exception_handler(NotFound, _error(404))
app.add_exception_handler(RegistryError, _error(502))
app.add_exception_handler(ChainError, _error(502))

app.include_router(issuer.router)
app.include_router(public.router)
app.include_router(portal.router)


@app.get("/api/health", tags=["public"])
async def health(request: Request) -> dict:
    ctx = request.app.state.ctx
    try:
        chain_id = await ctx.chain.chain_id()
    except ChainError:
        chain_id = None
    return {
        "registry": await ctx.registry.ping(),
        "chain": chain_id == ctx.settings.chain_id,
        "chainId": chain_id,
        "queue": ctx.queue.status(),
    }


# Pinned trust anchors for the verify page (declared before the static mount so it wins).
@app.get("/verify/trust-anchors.json", include_in_schema=False)
async def trust_anchors() -> FileResponse:
    return FileResponse(get_settings().trust_anchors_file, media_type="application/json")


# The React app (frontend/, built into static/ui by the Dockerfile). Every path that is not
# an API route gets index.html, so client routes such as /verify?tar=… and /portal/… work.
UI = STATIC / "ui"
if (UI / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=UI / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    candidate = (UI / path).resolve()
    if path and candidate.is_file() and candidate.is_relative_to(UI.resolve()):
        return FileResponse(candidate)
    index = UI / "index.html"
    if not index.exists():
        return HTMLResponse("<h1>ScopeCheck</h1><p>The UI is not built. Run <code>docker compose up -d --build</code> "
                            "or, for development, <code>cd frontend && npm run dev</code>.</p>", status_code=503)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})

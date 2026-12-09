"""Read-only data for the public verify page.

The verify page does not have to trust these answers: it recomputes every
checksum in the browser and reads getChecksum() from the chain itself. The
server-side verdict (/verify) runs the same six checks, for API users and as a
reference for the page.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import collector as get_collector, ctx as get_ctx
from app.context import AppContext
from app.core.checks import verify
from app.core.models import utcnow
from app.services.collector import Collector, NotACredential, NotFound

router = APIRouter(prefix="/api/public", tags=["public"])


class VerifyIn(BaseModel):
    tarId: str
    version: int | None = None
    hash: str | None = None
    document: dict[str, Any] | None = None   # the JSON a verifier was handed, to compare with the chain


@router.get("/config")
async def config(c: AppContext = Depends(get_ctx)) -> dict:
    return {
        "chainId": c.settings.chain_id,
        "chainRpcUrl": c.settings.chain_rpc_public_url,
        "publicBaseUrl": c.settings.public_base_url,
        "trustAnchors": c.anchors.to_json()["anchors"],
        "profiles": c.store.profiles(),
    }


def _urn(c: AppContext, tar_id: str) -> str:
    # The contract's dataUri is <UriPrefix><0x address>; accept that form too.
    if tar_id.lower().startswith("0x"):
        return f"urn:tar:eip155.{c.settings.chain_id}:{tar_id.lower()}"  # the Registry keeps the 0x
    return tar_id


@router.get("/tar/{tar_id}")
async def tar_history(tar_id: str, c: AppContext = Depends(get_ctx),
                      col: Collector = Depends(get_collector)) -> dict:
    history = await col.history(_urn(c, tar_id))
    if history is None:
        raise HTTPException(404, f"No TAR {tar_id}")
    return history.to_dict()


@router.get("/bundle/{tar_id}")
async def bundle(tar_id: str, c: AppContext = Depends(get_ctx), col: Collector = Depends(get_collector)) -> dict:
    """Everything verify.js needs in one call."""
    try:
        b, domain = await col.bundle(_urn(c, tar_id))
    except NotFound as exc:
        raise HTTPException(404, str(exc))
    except NotACredential as exc:
        raise HTTPException(400, str(exc))
    return {
        "domain": domain.describe(),
        "credential": b.credential.to_dict(),
        "authorisation": b.authorisation.to_dict() if b.authorisation else None,
        "qualification": b.qualification.to_dict() if b.qualification else None,
        "problems": b.problems,
    }


async def _verify(col: Collector, c: AppContext, tar_id: str, version: int | None,
                  hash_hint: str | None, document: dict | None) -> dict:
    try:
        b, domain = await col.bundle(_urn(c, tar_id), claims_version=version, presented=document, hash_hint=hash_hint)
    except NotFound as exc:
        raise HTTPException(404, str(exc))
    except NotACredential as exc:
        raise HTTPException(400, str(exc))
    return verify(b, domain, c.anchors, now=utcnow()).to_dict()


@router.get("/verify/{tar_id}")
async def verify_get(tar_id: str, v: int | None = Query(default=None), h: str | None = Query(default=None),
                     c: AppContext = Depends(get_ctx), col: Collector = Depends(get_collector)) -> dict:
    return await _verify(col, c, tar_id, v, h, None)


@router.post("/verify")
async def verify_post(body: VerifyIn, c: AppContext = Depends(get_ctx),
                      col: Collector = Depends(get_collector)) -> dict:
    return await _verify(col, c, body.tarId, body.version, body.hash, body.document)

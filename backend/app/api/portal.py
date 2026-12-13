"""Read models for the portal UI (React). Writes go through /api/issuer.

Each endpoint returns what one screen needs in one call: the records from the
local index plus the latest on-chain version of each.
"""
from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import ctx as get_ctx
from app.context import ACTOR_NAMES, AppContext
from app.core.authority import AUTHORITY_KINDS
from app.core.domain import Domain, all_domains, get_domain
from app.core.models import utcnow
from app.registry.client import RegistryError
from app.services import qr
from app.services.collector import Collector
from app.services.register import RegisterFile, check_employer

router = APIRouter(prefix="/api/portal", tags=["portal"])


# --- helpers -----------------------------------------------------------------------------------------

def form_fields(domain: Domain) -> list[dict]:
    """Inputs for the issue form, generated from the domain's credential model."""
    schema = domain.credential_input.model_json_schema()
    required = set(schema.get("required", []))
    fields = []
    for name, prop in schema["properties"].items():
        options = prop.get("anyOf", [prop])
        base = next((o for o in options if o.get("type") != "null"), prop)
        if base.get("format") == "date":
            kind = "date"
        elif (base.get("maxLength") or 0) > 200:
            kind = "textarea"
        else:
            kind = "text"
        description = prop.get("description") or ""
        fields.append({"name": name, "label": prop.get("title", name), "hint": description,
                       "required": name in required, "kind": kind, "private": "off-chain" in description})
    return fields


def domain_info(domain: Domain, ctx: AppContext) -> dict:
    anchor = ctx.anchors.for_domain(domain.name)
    return {**domain.describe(), "defaultBasis": domain.default_basis, "authority": domain.trust_anchor_id,
            "authorityName": anchor.name if anchor else domain.trust_anchor_id, "formFields": form_fields(domain),
            "grantForm": domain.grant_form}


async def latest(ctx: AppContext, tar_ids: list[str]) -> dict[str, dict | None]:
    async def one(tar_id: str):
        try:
            rec = await ctx.registry.get_latest(tar_id)
            return tar_id, ({"version": rec.version, "data": rec.data} if rec else None)
        except RegistryError:
            return tar_id, None
    return dict(await asyncio.gather(*(one(t) for t in tar_ids)))


def _kind(kind_id: str | None) -> dict | None:
    return AUTHORITY_KINDS[kind_id].to_dict() if kind_id in AUTHORITY_KINDS else None


def authorities(ctx: AppContext) -> list[dict]:
    """Trusted anchors first (each pinned with its authority type), then untrusted bodies
    that granted something in the demo. An untrusted body takes the type its domain expects."""
    seen: dict[str, dict] = {}
    for a in ctx.anchors.all():
        seen.setdefault(a.id, {"id": a.id, "name": a.name, "domains": [], "trusted": True, "keyId": a.keyId,
                               "kind": _kind(a.kind)})
        seen[a.id]["domains"].append(a.domain)
    for r in ctx.store.list_records(kind="authorisation"):
        aid = r.get("issuerId")
        if aid and aid not in seen:
            try:
                kind = _kind(get_domain(r["domain"]).authority_kind)
            except KeyError:
                kind = None
            seen[aid] = {"id": aid, "name": r.get("authorityName") or ACTOR_NAMES.get(aid, aid),
                         "domains": [r["domain"]], "trusted": False, "keyId": None, "kind": kind}
    return list(seen.values())


def issuers(ctx: AppContext) -> list[dict]:
    out: dict[str, dict] = {}
    for r in ctx.store.list_records(kind="authorisation"):
        sid = r.get("subjectId")
        if not sid:
            continue
        name = r.get("subjectName") or r["label"].split(" – ", 1)[-1]
        entry = out.setdefault(sid, {"id": sid, "name": name, "domains": set(), "authorities": set()})
        entry["domains"].add(r["domain"])
        if r.get("issuerId"):
            entry["authorities"].add(r["issuerId"])
    return [{**e, "domains": sorted(e["domains"]), "authorities": sorted(e["authorities"])} for e in out.values()]


def with_latest(records: list[dict], index: dict[str, dict | None]) -> list[dict]:
    return [{**r, "latest": index.get(r["tarId"])} for r in reversed(records)]


def collector(ctx: AppContext) -> Collector:
    return Collector(ctx.registry, ctx.chain, ctx.store, ctx.settings.chain_id)


# --- screens -------------------------------------------------------------------------------------------

@router.get("/overview")
async def overview(c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    creds = c.store.list_records(kind="credential")
    auths = c.store.list_records(kind="authorisation")
    recent = creds[-10:]
    index = await latest(c, [r["tarId"] for r in recent])
    return {
        "domains": [domain_info(d, c) for d in all_domains()],
        "authorities": authorities(c),
        "issuers": issuers(c),
        "recent": with_latest(recent, index),
        "stats": {"authorisations": len(auths), "credentials": len(creds),
                  "qualifications": len(c.store.list_records(kind="qualification"))},
        "queue": c.queue.status(),
    }


@router.get("/credentials")
async def credentials(c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    creds = c.store.list_records(kind="credential")
    index = await latest(c, [r["tarId"] for r in creds])
    names = {i["id"]: i["name"] for i in issuers(c)}
    return {"credentials": [{**r, "issuerName": names.get(r.get("issuerId"), r.get("issuerId"))}
                            for r in with_latest(creds, index)],
            "domains": [domain_info(d, c) for d in all_domains()]}


@router.get("/authorities/{authority_id}")
async def authority(authority_id: str, c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    found = next((a for a in authorities(c) if a["id"] == authority_id), None)
    if found is None:
        raise HTTPException(404, f"No authority {authority_id!r}")
    records = [r for r in c.store.list_records(kind="authorisation") if r.get("issuerId") == authority_id]
    index = await latest(c, [r["tarId"] for r in records])
    domains = [d for d in all_domains() if d.name in found["domains"]] or all_domains()
    return {"authority": found, "authorisations": with_latest(records, index),
            "domains": [domain_info(d, c) for d in domains]}


@router.get("/authorisations/{tar_id}")
async def authorisation(tar_id: str, c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    history = await collector(c).history(tar_id)
    if history is None:
        raise HTTPException(404, "No such accreditation or registration")
    data = history.latest.data
    domain = get_domain(data["domain"])
    holders = [r for r in c.store.list_records() if r.get("kind") in ("credential", "qualification")]
    index = await latest(c, [r["tarId"] for r in holders])
    linked = [r for r in with_latest(holders, index)
              if r["latest"] and r["latest"]["data"].get("authorisation") == tar_id]
    return {"history": history.to_dict(), "domain": domain_info(domain, c), "linked": linked,
            "trusted": any(a.id == data.get("authority", {}).get("id") for a in c.anchors.all())}


@router.get("/issuers/{issuer_id}")
async def issuer(issuer_id: str, c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    found = next((i for i in issuers(c) if i["id"] == issuer_id), None)
    if found is None:
        raise HTTPException(404, "This issuer holds no accreditation or registration yet: an authority grants one first.")
    auths = [r for r in c.store.list_records(kind="authorisation") if r.get("subjectId") == issuer_id]
    quals = [r for r in c.store.list_records(kind="qualification") if r.get("issuerId") == issuer_id]
    creds = [r for r in c.store.list_records(kind="credential") if r.get("issuerId") == issuer_id]
    index = await latest(c, [r["tarId"] for r in auths + quals + creds])
    qualifications = [{**q, "holderName": c.store.get_private(q["tarId"]).get("holderName")}
                      for q in with_latest(quals, index)]
    return {"issuer": found, "domains": [domain_info(get_domain(n), c) for n in found["domains"]],
            "authorisations": with_latest(auths, index), "qualifications": qualifications,
            "credentials": with_latest(creds, index)}


@router.get("/credentials/{tar_id}")
async def credential(tar_id: str, c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    history = await collector(c).history(tar_id)
    if history is None:
        raise HTTPException(404, "No such credential")
    data = history.latest.data
    domain = get_domain(data["domain"])
    if data.get("type") != domain.credential_type:
        raise HTTPException(400, f"{tar_id} is a {data.get('type')}, not a {domain.credential_noun}")
    # The printed QR points at the version that was issued, not at a later revocation.
    issued = next((v for v in reversed(history.versions) if v.data.get("status") != "revoked"), history.versions[0])
    url = qr.verify_url(c.settings.public_base_url, tar_id, issued.version, issued.registry_checksum)
    auth = (await latest(c, [data["authorisation"]]))[data["authorisation"]]
    return {"history": history.to_dict(), "domain": domain_info(domain, c),
            "issuerReference": auth["data"].get("reference") if auth else None,
            "description": domain.describe_credential(data, c.store.get_private(tar_id)),
            "issuedVersion": issued.version, "verifyUrl": url, "qrSvg": qr.qr_svg(url, scale=6)}


class EmployerCheckIn(BaseModel):
    number: str = Field(min_length=1, max_length=60)
    startDate: date
    endDate: date | None = None
    issueDate: date
    activityCode: str = Field(min_length=1, max_length=60)


@router.post("/register/check")
def register_check(body: EmployerCheckIn, c: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    """Compare a job with the business register. Advisory: signs and stores nothing."""
    try:
        return check_employer(RegisterFile(c.settings.register_path), body.number, start=body.startDate,
                              end=body.endDate, as_of=body.issueDate, activity=body.activityCode,
                              today=utcnow().date())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

"""Issuer actions: the accreditation body manages authorisations; the lab or
university manages qualifications and credentials.

No authentication: like the Registry, this API is for the local portal only
and must not be exposed publicly. Each write waits for its turn in the
single-worker registration queue.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import ctx as get_ctx, domain_or_404, issuance
from app.context import AppContext
from app.core.domain import all_domains, get_domain
from app.core.models import AuthorisationEvent as AE
from app.services import pdf, qr
from app.services.collector import Collector
from app.services.issuance import IssuanceService

router = APIRouter(prefix="/api/issuer", tags=["issuer"])


# --- bodies -------------------------------------------------------------------------------

class GrantIn(BaseModel):
    subjectId: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    subjectName: str
    scope: list[str] = Field(min_length=1)
    validFrom: date
    validTo: date
    reference: str = Field(description="accreditation number, e.g. LT-021")
    basis: str = Field(default="ISO/IEC 17025:2017")
    authorityId: str | None = Field(default=None, description="defaults to the domain's trust anchor")
    authorityName: str | None = None
    effectiveFrom: datetime | None = None
    note: str | None = None


class ScopeChangeIn(BaseModel):
    items: list[str] = Field(min_length=1)
    effectiveFrom: datetime | None = None
    note: str | None = None


class StatusChangeIn(BaseModel):
    effectiveFrom: datetime | None = None
    note: str | None = None


class RenewIn(BaseModel):
    validTo: date
    validFrom: date | None = None
    scope: list[str] | None = None
    effectiveFrom: datetime | None = None
    note: str | None = None


class QualifyIn(BaseModel):
    issuerId: str
    authorisationTarId: str
    holderName: str = Field(description="kept off-chain; only a salted hash is registered")
    methods: list[str] = Field(min_length=1)
    qualificationId: str | None = None
    effectiveFrom: datetime | None = None


class QualificationChangeIn(BaseModel):
    items: list[str] | None = None
    effectiveFrom: datetime | None = None
    note: str | None = None


class IssueIn(BaseModel):
    issuerId: str
    authorisationTarId: str
    signerTarId: str | None = None
    fields: dict[str, Any]
    effectiveFrom: datetime | None = None


class EndPeriodIn(BaseModel):
    endDate: date
    issueDate: date | None = Field(default=None, description="date of the new version; defaults to today")
    effectiveFrom: datetime | None = None


class RevokeIn(BaseModel):
    reason: str
    effectiveFrom: datetime | None = None


# --- discovery --------------------------------------------------------------------------------

@router.get("/domains")
async def domains(c: AppContext = Depends(get_ctx)) -> list[dict]:
    return [{
        "name": d.name, "label": d.label, "authority": d.trust_anchor_id,
        "authorisationType": d.authorisation_type, "qualificationType": d.qualification_type,
        "credentialType": d.credential_type, "registrationWindowDays": d.registration_window_days,
        "credentialFields": d.credential_input.model_json_schema(),
        "profiles": {t: c.store.get_profile(f"{d.name}.{t}") for t in d.profile_types()},
    } for d in all_domains()]


@router.get("/records")
async def records(domain: str | None = None, kind: str | None = None, issuer: str | None = None,
                  c: AppContext = Depends(get_ctx)) -> list[dict]:
    return c.store.list_records(domain=domain, kind=kind, issuer_id=issuer)


@router.get("/queue")
async def queue_status(c: AppContext = Depends(get_ctx)) -> dict:
    return c.queue.status()


@router.post("/{domain}/profiles")
async def register_profiles(domain: str, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.ensure_profiles(domain_or_404(domain))


# --- authority: authorisations -------------------------------------------------------------------

@router.post("/{domain}/authorisations", status_code=201)
async def grant(domain: str, body: GrantIn, svc: IssuanceService = Depends(issuance)) -> dict:
    d = domain_or_404(domain)
    if d.signup_authority and (body.authorityId or d.trust_anchor_id) == d.signup_authority[0]:
        raise HTTPException(400, "ScopeCheck only registers a business after its owner confirms it with a code.")
    return await svc.grant(domain, subject_id=body.subjectId, subject_name=body.subjectName, scope=body.scope,
                           valid_from=body.validFrom, valid_to=body.validTo, basis=body.basis,
                           reference=body.reference, authority_id=body.authorityId,
                           authority_name=body.authorityName, effective_from=body.effectiveFrom, note=body.note)


@router.post("/authorisations/{tar_id}/extend-scope")
async def extend_scope(tar_id: str, body: ScopeChangeIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.transition(tar_id, AE.SCOPE_EXTENSION, items=body.items,
                                effective_from=body.effectiveFrom, note=body.note)


@router.post("/authorisations/{tar_id}/reduce-scope")
async def reduce_scope(tar_id: str, body: ScopeChangeIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.transition(tar_id, AE.SCOPE_REDUCTION, items=body.items,
                                effective_from=body.effectiveFrom, note=body.note)


@router.post("/authorisations/{tar_id}/suspend")
async def suspend(tar_id: str, body: StatusChangeIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.transition(tar_id, AE.SUSPENSION, effective_from=body.effectiveFrom, note=body.note)


@router.post("/authorisations/{tar_id}/reinstate")
async def reinstate(tar_id: str, body: StatusChangeIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.transition(tar_id, AE.REINSTATEMENT, effective_from=body.effectiveFrom, note=body.note)


@router.post("/authorisations/{tar_id}/renew")
async def renew(tar_id: str, body: RenewIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.transition(tar_id, AE.RENEWAL, valid_to=body.validTo, valid_from=body.validFrom,
                                items=body.scope, effective_from=body.effectiveFrom, note=body.note)


@router.post("/authorisations/{tar_id}/withdraw")
async def withdraw(tar_id: str, body: StatusChangeIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.transition(tar_id, AE.WITHDRAWAL, effective_from=body.effectiveFrom, note=body.note)


# --- issuer: qualifications ---------------------------------------------------------------------------

@router.post("/{domain}/qualifications", status_code=201)
async def qualify(domain: str, body: QualifyIn, svc: IssuanceService = Depends(issuance)) -> dict:
    domain_or_404(domain)
    return await svc.qualify(domain, issuer_id=body.issuerId, authorisation_tar_id=body.authorisationTarId,
                             holder_name=body.holderName, methods=body.methods,
                             qualification_id=body.qualificationId, effective_from=body.effectiveFrom)


@router.post("/qualifications/{tar_id}/{action}")
async def change_qualification(tar_id: str, action: str, body: QualificationChangeIn,
                               svc: IssuanceService = Depends(issuance)) -> dict:
    events = {"extend": "scope_extension", "reduce": "scope_reduction", "revoke": "revocation"}
    if action not in events:
        raise HTTPException(404, f"unknown action {action!r}; use one of {', '.join(events)}")
    return await svc.transition_qualification(tar_id, events[action], items=body.items,
                                              effective_from=body.effectiveFrom, note=body.note)


# --- issuer: credentials --------------------------------------------------------------------------------

@router.post("/{domain}/credentials", status_code=201)
async def issue(domain: str, body: IssueIn, svc: IssuanceService = Depends(issuance),
                c: AppContext = Depends(get_ctx)) -> dict:
    domain_or_404(domain)
    result = await svc.issue(domain, issuer_id=body.issuerId, authorisation_tar_id=body.authorisationTarId,
                             signer_tar_id=body.signerTarId, fields=body.fields, effective_from=body.effectiveFrom)
    result["verifyUrl"] = qr.verify_url(c.settings.public_base_url, result["tarId"], result["version"],
                                        result["checksum"])
    return result


@router.post("/credentials/{tar_id}/end")
async def end_period(tar_id: str, body: EndPeriodIn, svc: IssuanceService = Depends(issuance),
                     c: AppContext = Depends(get_ctx)) -> dict:
    """Employment: record the end date on a record opened when the job started."""
    result = await svc.end_period(tar_id, end=body.endDate, issued=body.issueDate, effective_from=body.effectiveFrom)
    result["verifyUrl"] = qr.verify_url(c.settings.public_base_url, result["tarId"], result["version"],
                                        result["checksum"])
    return result


@router.post("/credentials/{tar_id}/revoke")
async def revoke(tar_id: str, body: RevokeIn, svc: IssuanceService = Depends(issuance)) -> dict:
    return await svc.revoke(tar_id, reason=body.reason, effective_from=body.effectiveFrom)


async def _credential_version(c: AppContext, tar_id: str, version: int | None):
    rec = await (c.registry.get_version(tar_id, version) if version else c.registry.get_latest(tar_id))
    if rec is None:
        raise HTTPException(404, f"TAR {tar_id} not found")
    return rec


@router.get("/credentials/{tar_id}/qr.svg")
async def credential_qr(tar_id: str, v: int | None = Query(default=None),
                        c: AppContext = Depends(get_ctx)) -> Response:
    rec = await _credential_version(c, tar_id, v)
    url = qr.verify_url(c.settings.public_base_url, tar_id, rec.version, rec.checksum)
    return Response(qr.qr_svg(url), media_type="image/svg+xml")


@router.get("/credentials/{tar_id}/pdf")
async def credential_pdf(tar_id: str, v: int | None = Query(default=None),
                         c: AppContext = Depends(get_ctx)) -> Response:
    history = await Collector(c.registry, c.chain, c.store, c.settings.chain_id).history(tar_id)
    if history is None:
        raise HTTPException(404, f"TAR {tar_id} not found")
    latest = history.latest.data
    try:
        domain = get_domain(latest.get("domain", ""))
    except KeyError:
        raise HTTPException(400, "not a ScopeCheck credential")
    if latest.get("type") != domain.credential_type:
        raise HTTPException(400, f"{tar_id} is a {latest.get('type')}, not a credential")
    # Print the requested version, or the issued one (a revocation version is shown as a watermark).
    printed = history.get(v) if v else next(
        (x for x in reversed(history.versions) if x.data.get("status") != "revoked"), history.versions[0])
    if printed is None:
        raise HTTPException(404, f"version {v} not found")
    data = printed.data
    auth = await c.registry.get_latest(data["authorisation"])
    auth_data = auth.data if auth else {}
    signer_id = signer_name = None
    signer_methods: list[str] = []
    if data.get("signer"):
        q = await c.registry.get_latest(data["signer"])
        if q:
            signer_id, signer_methods = q.data.get("qualificationId"), q.data.get("scope", [])
            signer_name = c.store.get_private(data["signer"]).get("holderName")
    body = pdf.credential_pdf(domain.name, pdf.PrintData(
        fields=data, issuer_name=data["issuer"]["name"],
        authority_name=auth_data.get("authority", {}).get("name", "unknown"),
        signed_up=bool(domain.signup_authority and auth_data.get("authority", {}).get("id") == domain.signup_authority[0]),
        accreditation_ref=auth_data.get("reference", ""), accreditation_basis=auth_data.get("basis", ""),
        tar_id=tar_id, version=printed.version, checksum=(printed.registry_checksum or "0x" + printed.computed_checksum).lower(),
        verify_url=qr.verify_url(c.settings.public_base_url, tar_id, printed.version, printed.registry_checksum),
        status=latest.get("status", "issued"), issued_on=printed.registered_at, private=c.store.get_private(tar_id),
        signer_id=signer_id, signer_name=signer_name, signer_methods=signer_methods,
    ))
    number = data.get("certificateNumber") or data.get("diplomaNumber") or "credential"
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{number}.pdf"'})

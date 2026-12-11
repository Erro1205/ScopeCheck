"""Lifecycle transitions, as pure functions on payloads.

Each function returns the next unsigned payload; the issuance service signs it
and sends it to the Registry (POST for a new TAR, PUT for a new version).
Nothing here does I/O, so every rule is easy to test.

Authorisation: grant -> extend/reduce scope -> suspend <-> reinstate -> renew -> withdraw
Qualification: grant -> extend/reduce methods -> revoke
Credential:    issue -> (period domains: end the period) -> revoke
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.core.domain import Domain
from app.core.models import (
    AuthorisationEvent as AE,
    AuthorisationStatus as AS,
    CredentialStatus,
    QualificationStatus,
    iso,
    parse_date,
    start_of_day,
    utcnow,
)
from app.core.signing import unsigned


class LifecycleError(ValueError):
    pass


def _clean_scope(items: list[str]) -> list[str]:
    out = []
    for i in items:
        i = (i or "").strip()
        if i and i not in out:
            out.append(i)
    return out


def _when(effective_from: datetime | None) -> str:
    return iso(effective_from or utcnow())


# --- authorisation (accreditation) -------------------------------------------------------

def new_authorisation(domain: Domain, *, profile_id: str, authority: dict, subject: dict,
                      scope: list[str], valid_from: date, valid_to: date, basis: str,
                      reference: str, effective_from: datetime | None = None,
                      note: str | None = None) -> dict[str, Any]:
    scope = _clean_scope(scope)
    if not scope:
        raise LifecycleError("an authorisation needs at least one scope item")
    if valid_to <= valid_from:
        raise LifecycleError("validTo must be after validFrom")
    for key in ("id", "name", "publicKeyJwk", "keyId"):
        if key not in subject:
            raise LifecycleError(f"subject.{key} is required")
    return {
        "@context": profile_id,
        "type": domain.authorisation_type,
        "domain": domain.name,
        "authority": {"id": authority["id"], "name": authority["name"]},
        "subject": {k: subject[k] for k in ("id", "name", "publicKeyJwk", "keyId")},
        "basis": basis,
        "reference": reference,
        "scope": scope,
        "validFrom": valid_from.isoformat(),
        "validTo": valid_to.isoformat(),
        "status": AS.ACTIVE.value,
        "event": AE.INITIAL_GRANT.value,
        # The grant takes effect on validFrom unless stated otherwise.
        "effectiveFrom": iso(effective_from or start_of_day(valid_from)),
        **({"note": note} if note else {}),
    }


def transition_authorisation(domain: Domain, previous: dict, event: AE | str, *,
                             items: list[str] | None = None, valid_to: date | None = None,
                             valid_from: date | None = None, effective_from: datetime | None = None,
                             note: str | None = None) -> dict[str, Any]:
    event = AE(event)
    prev = unsigned(previous)
    status = AS(prev["status"])
    nxt = {k: v for k, v in prev.items() if k != "note"}
    nxt["event"] = event.value
    nxt["effectiveFrom"] = _when(effective_from)
    if note:
        nxt["note"] = note

    if status == AS.WITHDRAWN:
        raise LifecycleError("a withdrawn authorisation cannot change")

    if event == AE.SCOPE_EXTENSION:
        new_items = _clean_scope(items or [])
        if not new_items:
            raise LifecycleError("scope extension needs items")
        nxt["scope"] = domain.merge_scope(prev["scope"], new_items)
    elif event == AE.SCOPE_REDUCTION:
        drop = _clean_scope(items or [])
        if not drop:
            raise LifecycleError("scope reduction needs items")
        missing = [i for i in drop if not domain.in_scope(prev["scope"], i)]
        if missing:
            raise LifecycleError(f"not in scope: {', '.join(missing)}")
        nxt["scope"] = domain.remove_from_scope(prev["scope"], drop)
        if not nxt["scope"]:
            raise LifecycleError("reducing the whole scope is a withdrawal")
    elif event == AE.SUSPENSION:
        if status != AS.ACTIVE:
            raise LifecycleError("only an active authorisation can be suspended")
        nxt["status"] = AS.SUSPENDED.value
    elif event == AE.REINSTATEMENT:
        if status != AS.SUSPENDED:
            raise LifecycleError("only a suspended authorisation can be reinstated")
        nxt["status"] = AS.ACTIVE.value
    elif event == AE.RENEWAL:
        if valid_to is None:
            raise LifecycleError("renewal needs a new validTo")
        new_from = valid_from or parse_date(prev["validFrom"])
        if valid_to <= new_from or valid_to <= parse_date(prev["validTo"]):
            raise LifecycleError("renewal must extend validTo")
        nxt["validFrom"] = new_from.isoformat()
        nxt["validTo"] = valid_to.isoformat()
        nxt["status"] = AS.ACTIVE.value
        if items:
            nxt["scope"] = _clean_scope(items)
    elif event == AE.WITHDRAWAL:
        nxt["status"] = AS.WITHDRAWN.value
    else:
        raise LifecycleError(f"{event.value} is not a transition")
    return nxt


# --- qualification (technician) ------------------------------------------------------------

def new_qualification(domain: Domain, *, profile_id: str, issuer: dict, authorisation_tar_id: str,
                      qualification_id: str, holder_hash: str, scope: list[str],
                      effective_from: datetime | None = None) -> dict[str, Any]:
    if not domain.qualification_type:
        raise LifecycleError(f"domain {domain.name} has no qualifications")
    scope = _clean_scope(scope)
    if not scope:
        raise LifecycleError("a qualification needs at least one method")
    return {
        "@context": profile_id,
        "type": domain.qualification_type,
        "domain": domain.name,
        "issuer": {"id": issuer["id"], "name": issuer["name"]},
        "authorisation": authorisation_tar_id,
        "qualificationId": qualification_id,
        "holderHash": holder_hash,
        "scope": scope,
        "status": QualificationStatus.ACTIVE.value,
        "event": "granted",
        "effectiveFrom": _when(effective_from),
    }


def transition_qualification(domain: Domain, previous: dict, event: str, *,
                             items: list[str] | None = None, effective_from: datetime | None = None,
                             note: str | None = None) -> dict[str, Any]:
    prev = unsigned(previous)
    if prev["status"] == QualificationStatus.REVOKED.value:
        raise LifecycleError("a revoked qualification cannot change")
    nxt = {k: v for k, v in prev.items() if k != "note"}
    nxt["event"] = event
    nxt["effectiveFrom"] = _when(effective_from)
    if note:
        nxt["note"] = note
    if event == "scope_extension":
        nxt["scope"] = domain.merge_scope(prev["scope"], _clean_scope(items or []))
    elif event == "scope_reduction":
        nxt["scope"] = domain.remove_from_scope(prev["scope"], _clean_scope(items or []))
        if not nxt["scope"]:
            raise LifecycleError("removing every method is a revocation")
    elif event == "revocation":
        nxt["status"] = QualificationStatus.REVOKED.value
    else:
        raise LifecycleError(f"unknown qualification event {event!r}")
    return nxt


# --- credential (test certificate, diploma) -----------------------------------------------------

def new_credential(domain: Domain, *, profile_id: str, issuer: dict, authorisation_tar_id: str,
                   fields: dict[str, Any], signer_tar_id: str | None = None,
                   effective_from: datetime | None = None) -> dict[str, Any]:
    if domain.requires_signer and not signer_tar_id:
        raise LifecycleError(f"a {domain.credential_noun} in {domain.name} needs a signer qualification")
    reserved = {"@context", "type", "domain", "issuer", "authorisation", "signer", "status",
                "event", "effectiveFrom", "proof"}
    clash = reserved & set(fields)
    if clash:
        raise LifecycleError(f"domain fields may not use reserved names: {', '.join(sorted(clash))}")
    payload = {
        "@context": profile_id,
        "type": domain.credential_type,
        "domain": domain.name,
        "issuer": {"id": issuer["id"], "name": issuer["name"]},
        "authorisation": authorisation_tar_id,
        **({"signer": signer_tar_id} if signer_tar_id else {}),
        **fields,
        "status": CredentialStatus.ISSUED.value,
        "event": "issued",
        "effectiveFrom": _when(effective_from),
    }
    return payload


def end_period(domain: Domain, previous: dict, *, end: date, issued: date,
               effective_from: datetime | None = None) -> dict[str, Any]:
    """Put the end date on a record that was opened when the period started ("still
    employed"). The new version is dated `issued` (normally today) and must be
    registered within the window of that date, like any credential version; whether
    the end itself was recorded in time is the recorded_at_time check's finding."""
    if not domain.period_fields:
        raise LifecycleError(f"{domain.label} credentials have no period")
    prev = unsigned(previous)
    if prev["status"] == CredentialStatus.REVOKED.value:
        raise LifecycleError("a revoked credential cannot change")
    start_field, end_field = domain.period_fields
    if prev.get(end_field):
        raise LifecycleError(f"the {domain.period_noun} already ended on {prev[end_field]}")
    if end < parse_date(prev[start_field]):
        raise LifecycleError(f"the {domain.period_noun} cannot end before it starts")
    if end > issued:
        raise LifecycleError(f"the {domain.period_noun} must end on or before the {domain.date_noun}")
    if issued < parse_date(prev[domain.date_field]):
        raise LifecycleError(f"the new {domain.date_noun} cannot be earlier than the current one")
    return {**prev, end_field: end.isoformat(), domain.date_field: issued.isoformat(),
            "event": "ended", "effectiveFrom": _when(effective_from)}


def revoke_credential(previous: dict, *, reason: str, effective_from: datetime | None = None) -> dict[str, Any]:
    prev = unsigned(previous)
    if prev["status"] == CredentialStatus.REVOKED.value:
        raise LifecycleError("already revoked")
    return {**prev, "status": CredentialStatus.REVOKED.value, "event": "revocation",
            "effectiveFrom": _when(effective_from), "note": reason}

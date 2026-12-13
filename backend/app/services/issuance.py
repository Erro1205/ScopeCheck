"""Issuer actions: build the payload (core.lifecycle), sign it, register it
through the single-worker queue, and index it locally."""
from __future__ import annotations

import secrets
from datetime import date, datetime
from typing import Any

from pydantic import ValidationError

from app.context import ACTOR_NAMES, AppContext
from app.core import lifecycle
from app.core.canonical import salted_hash
from app.core.domain import Domain, get_domain
from app.core.models import AuthorisationEvent, Kind, utcnow
from app.core.signing import sign_payload
from app.domains import root_profile, with_root
from app.registry.chain import ChainError
from app.registry.client import RegistryError, TarRecord


class IssuanceError(ValueError):
    pass


def _result(rec: TarRecord) -> dict[str, Any]:
    return {"tarId": rec.id, "version": rec.version, "checksum": rec.checksum.lower(), "data": rec.data}


class IssuanceService:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx

    # --- registry access ---------------------------------------------------------------------
    async def _block_hint(self) -> int | None:
        try:
            return await self.ctx.chain.block_number()
        except ChainError:
            return None

    async def _create(self, label: str, payload: dict) -> tuple[TarRecord, int | None]:
        hint = await self._block_hint()
        rec = await self.ctx.queue.submit(label, lambda: self.ctx.registry.create(payload))
        return rec, hint

    async def _update(self, label: str, tar_id: str, payload: dict) -> TarRecord:
        return await self.ctx.queue.submit(label, lambda: self.ctx.registry.update(tar_id, payload))

    async def _latest(self, tar_id: str) -> dict:
        rec = await self.ctx.registry.get_latest(tar_id)
        if rec is None:
            raise IssuanceError(f"TAR {tar_id} not found in the Registry")
        return rec.data

    # --- profiles ------------------------------------------------------------------------------
    async def ensure_profiles(self, domain: Domain) -> dict[str, str]:
        """Register the root profile and the domain's TAR Profiles once."""
        store = self.ctx.store
        root_id = store.get_profile("root")
        if root_id is None:
            rec, hint = await self._create("profile root", root_profile())
            root_id = rec.id
            store.set_profile("root", root_id)
            store.add_record(tar_id=root_id, domain="core", kind="profile", label="Root profile", from_block=hint)
        ids = {}
        for type_name in domain.profile_types():
            key = f"{domain.name}.{type_name}"
            tar_id = store.get_profile(key)
            if tar_id is None:
                rec, hint = await self._create(f"profile {key}", with_root(domain.load_profile(type_name), root_id))
                tar_id = rec.id
                store.set_profile(key, tar_id)
                store.add_record(tar_id=tar_id, domain=domain.name, kind="profile", label=f"{type_name} profile",
                                 from_block=hint)
            ids[type_name] = tar_id
        return ids

    # --- authority: authorisations ----------------------------------------------------------------
    async def grant(self, domain_name: str, *, subject_id: str, subject_name: str, scope: list[str],
                    valid_from: date, valid_to: date, basis: str, reference: str,
                    authority_id: str | None = None, authority_name: str | None = None,
                    effective_from: datetime | None = None, note: str | None = None) -> dict:
        domain = get_domain(domain_name)
        authority_id = authority_id or domain.trust_anchor_id
        authority = {"id": authority_id, "name": authority_name or ACTOR_NAMES.get(authority_id, authority_id)}
        authority_key = self.ctx.keys.get_or_create(authority_id)
        subject_key = self.ctx.keys.get_or_create(subject_id)  # in production the issuer sends its public key
        profiles = await self.ensure_profiles(domain)
        payload = lifecycle.new_authorisation(
            domain, profile_id=profiles[domain.authorisation_type], authority=authority,
            subject={"id": subject_id, "name": subject_name, "publicKeyJwk": subject_key.public_jwk,
                     "keyId": subject_key.key_id},
            scope=scope, valid_from=valid_from, valid_to=valid_to, basis=basis, reference=reference,
            effective_from=effective_from, note=note)
        rec, hint = await self._create(f"grant {reference}", sign_payload(payload, authority_key))
        self.ctx.store.add_record(tar_id=rec.id, domain=domain.name, kind=Kind.AUTHORISATION.value,
                                  label=f"{reference} – {subject_name}", issuer_id=authority_id,
                                  subject_id=subject_id, from_block=hint,
                                  extra={"subjectName": subject_name, "reference": reference,
                                         "authorityName": authority["name"]})
        return _result(rec)

    async def transition(self, tar_id: str, event: AuthorisationEvent | str, *, items: list[str] | None = None,
                         valid_from: date | None = None, valid_to: date | None = None,
                         effective_from: datetime | None = None, note: str | None = None) -> dict:
        current = await self._latest(tar_id)
        domain = get_domain(current["domain"])
        if current.get("type") != domain.authorisation_type:
            raise IssuanceError(f"{tar_id} is not a {domain.authorisation_type}")
        event = AuthorisationEvent(event)
        if (domain.signup_authority and current["authority"]["id"] == domain.signup_authority[0]
                and event in (AuthorisationEvent.SCOPE_EXTENSION, AuthorisationEvent.RENEWAL)):
            raise IssuanceError("This employer registered itself, so its activity and dates come from the business "
                                "register's data and cannot be added to by hand.")
        authority_key = self.ctx.keys.get_or_create(current["authority"]["id"])
        payload = lifecycle.transition_authorisation(
            domain, current, event, items=items, valid_from=valid_from, valid_to=valid_to,
            effective_from=effective_from, note=note)
        rec = await self._update(f"{event.value} {tar_id}", tar_id,
                                 sign_payload(payload, authority_key))
        return _result(rec)

    # --- issuer: qualifications ------------------------------------------------------------------------
    async def qualify(self, domain_name: str, *, issuer_id: str, authorisation_tar_id: str, holder_name: str,
                      methods: list[str], qualification_id: str | None = None,
                      effective_from: datetime | None = None) -> dict:
        domain = get_domain(domain_name)
        if not domain.qualification_type:
            raise IssuanceError(f"{domain.label} has no signer qualifications")
        auth = await self._latest(authorisation_tar_id)
        if auth.get("subject", {}).get("id") != issuer_id:
            raise IssuanceError(f"{authorisation_tar_id} is not {issuer_id}'s accreditation")
        issuer = {"id": issuer_id, "name": auth["subject"]["name"]}
        profiles = await self.ensure_profiles(domain)
        salt = secrets.token_hex(16)
        qid = qualification_id or f"TQ-{secrets.token_hex(4).upper()}"
        payload = lifecycle.new_qualification(
            domain, profile_id=profiles[domain.qualification_type], issuer=issuer,
            authorisation_tar_id=authorisation_tar_id, qualification_id=qid,
            holder_hash=salted_hash(holder_name.strip(), salt), scope=methods, effective_from=effective_from)
        rec, hint = await self._create(f"qualify {qid}", sign_payload(payload, self.ctx.keys.get_or_create(issuer_id)))
        self.ctx.store.add_record(tar_id=rec.id, domain=domain.name, kind=Kind.QUALIFICATION.value,
                                  label=qid, issuer_id=issuer_id, from_block=hint)
        self.ctx.store.set_private(rec.id, {"holderName": holder_name.strip(), "salt": salt})
        return _result(rec)

    async def transition_qualification(self, tar_id: str, event: str, *, items: list[str] | None = None,
                                       effective_from: datetime | None = None, note: str | None = None) -> dict:
        current = await self._latest(tar_id)
        domain = get_domain(current["domain"])
        payload = lifecycle.transition_qualification(domain, current, event, items=items,
                                                     effective_from=effective_from, note=note)
        key = self.ctx.keys.get_or_create(current["issuer"]["id"])
        rec = await self._update(f"{event} {tar_id}", tar_id, sign_payload(payload, key))
        return _result(rec)

    # --- issuer: credentials ------------------------------------------------------------------------------
    async def issue(self, domain_name: str, *, issuer_id: str, authorisation_tar_id: str,
                    fields: dict[str, Any], signer_tar_id: str | None = None,
                    effective_from: datetime | None = None) -> dict:
        """Issue a credential. Deliberately no policy check against the accreditation
        here: verification is where that is decided, and the demo needs to show a
        suspended lab issuing anyway."""
        domain = get_domain(domain_name)
        try:
            data = domain.credential_input.model_validate(fields)
        except ValidationError as exc:
            raise IssuanceError(str(exc)) from exc
        auth = await self._latest(authorisation_tar_id)
        if auth.get("subject", {}).get("id") != issuer_id:
            raise IssuanceError(f"{authorisation_tar_id} is not {issuer_id}'s accreditation")
        if signer_tar_id:
            signer = await self._latest(signer_tar_id)
            if signer.get("issuer", {}).get("id") != issuer_id:
                raise IssuanceError(f"{signer_tar_id} was not issued by {issuer_id}")
        issuer = {"id": issuer_id, "name": auth["subject"]["name"]}
        profiles = await self.ensure_profiles(domain)
        salt = secrets.token_hex(16)
        public, private = domain.build_credential_fields(data, salt=salt)
        payload = lifecycle.new_credential(
            domain, profile_id=profiles[domain.credential_type], issuer=issuer,
            authorisation_tar_id=authorisation_tar_id, signer_tar_id=signer_tar_id, fields=public,
            effective_from=effective_from)
        number = public.get("certificateNumber") or public.get("diplomaNumber") or ""
        rec, hint = await self._create(f"issue {number}", sign_payload(payload, self.ctx.keys.get_or_create(issuer_id)))
        self.ctx.store.add_record(tar_id=rec.id, domain=domain.name, kind=Kind.CREDENTIAL.value,
                                  label=f"{number} – {domain.credential_scope_item(public)}",
                                  issuer_id=issuer_id, from_block=hint)
        if private:
            self.ctx.store.set_private(rec.id, private)
        return _result(rec)

    async def end_period(self, tar_id: str, *, end: date, issued: date | None = None,
                         effective_from: datetime | None = None) -> dict:
        """Record the end of an employment that was put on record when it started."""
        current = await self._latest(tar_id)
        domain = get_domain(current["domain"])
        if current.get("type") != domain.credential_type:
            raise IssuanceError(f"{tar_id} is not a {domain.credential_noun}")
        try:
            payload = lifecycle.end_period(domain, current, end=end, issued=issued or utcnow().date(),
                                           effective_from=effective_from)
        except lifecycle.LifecycleError as exc:
            raise IssuanceError(str(exc)) from exc
        key = self.ctx.keys.get_or_create(current["issuer"]["id"])
        rec = await self._update(f"end {tar_id}", tar_id, sign_payload(payload, key))
        return _result(rec)

    async def revoke(self, tar_id: str, *, reason: str, effective_from: datetime | None = None) -> dict:
        current = await self._latest(tar_id)
        payload = lifecycle.revoke_credential(current, reason=reason, effective_from=effective_from)
        key = self.ctx.keys.get_or_create(current["issuer"]["id"])
        rec = await self._update(f"revoke {tar_id}", tar_id, sign_payload(payload, key))
        return _result(rec)


__all__ = ["IssuanceService", "IssuanceError", "RegistryError"]

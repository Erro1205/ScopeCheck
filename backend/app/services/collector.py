"""Gathers everything the six checks need: every version of the credential and
of the records it points to, from the Registry, plus on-chain checksums and
registration times read directly from the TAR contracts."""
from __future__ import annotations

from app.core.checks import VerificationBundle
from app.core.domain import Domain, domain_for_type
from app.core.versions import TarHistory, TarVersion
from app.registry.chain import ChainError, ChainReader, parse_tar_id
from app.registry.client import RegistryClient
from app.store import LocalStore


class NotFound(LookupError):
    pass


class NotACredential(ValueError):
    pass


class Collector:
    def __init__(self, registry: RegistryClient, chain: ChainReader, store: LocalStore, chain_id: int):
        self.registry = registry
        self.chain = chain
        self.store = store
        self.chain_id = chain_id

    async def history(self, tar_id: str) -> TarHistory | None:
        try:
            chain_id, address = parse_tar_id(tar_id)
        except ValueError:
            return None
        records = await self.registry.get_all_versions(tar_id)
        if not records:
            return None
        hint = (self.store.get_record(tar_id) or {}).get("fromBlock") or 0
        events = {}
        owner = None
        if chain_id == self.chain_id:
            try:
                events = {e.version: e for e in await self.chain.version_events(address, hint)}
                owner = await self.chain.owner(address)
            except ChainError:
                events = {}
        versions = []
        for rec in records:
            onchain = None
            if chain_id == self.chain_id:
                try:
                    onchain = await self.chain.get_checksum(address, rec.version)
                except ChainError:
                    onchain = None
            event = events.get(rec.version)
            versions.append(TarVersion(
                tar_id=tar_id, version=rec.version, data=rec.data,
                registry_checksum=rec.checksum.lower() if rec.checksum else None,
                onchain_checksum=onchain,
                registered_at=event.registered_at if event else None,
                block_number=event.block_number if event else None,
            ))
        return TarHistory(tar_id, versions, owner)

    async def bundle(self, tar_id: str, *, claims_version: int | None = None,
                     presented: dict | None = None, hash_hint: str | None = None) -> tuple[VerificationBundle, Domain]:
        credential = await self.history(tar_id)
        if credential is None:
            raise NotFound(f"No TAR {tar_id} in the Registry")
        data = credential.latest.data if isinstance(credential.latest.data, dict) else {}
        domain = domain_for_type(data.get("type", ""))
        if domain is None or data.get("type") != domain.credential_type:
            raise NotACredential(f"{tar_id} is a {data.get('type', 'record')}, not a credential")

        problems: list[str] = []
        record_chain = parse_tar_id(tar_id)[0]  # valid: history() parsed it
        if record_chain != self.chain_id:
            problems.append(f"This record lives on chain {record_chain}, not on the configured chain {self.chain_id}.")

        authorisation = None
        if data.get("authorisation"):
            authorisation = await self.history(data["authorisation"])
            if authorisation is None:
                problems.append(f"Accreditation TAR {data['authorisation']} not found.")
        qualification = None
        if data.get("signer"):
            qualification = await self.history(data["signer"])
            if qualification is None:
                problems.append(f"Signer TAR {data['signer']} not found.")

        return VerificationBundle(
            credential=credential, authorisation=authorisation, qualification=qualification,
            claims_version=claims_version, presented=presented, hash_hint=hash_hint, problems=problems,
        ), domain

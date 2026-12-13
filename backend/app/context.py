"""Everything the app shares between requests, built once at startup."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.config import Settings
from app.core.domain import all_domains
from app.core.signing import KeyStore
from app.core.trust import TrustAnchor, TrustAnchors
from app.registry.chain import ChainReader
from app.registry.client import RegistryClient
from app.registry.queue import RegistrationQueue
from app.services.signup import SignupCodes
from app.store import LocalStore

# Display names of the demo authorities and issuers (ids are what counts).
ACTOR_NAMES = {
    "dak": "DAK – Kosovo Accreditation Directorate",
    "kaa": "Kosovo Accreditation Agency (KAA)",
    "scopecheck": "ScopeCheck",
}


@dataclass
class AppContext:
    settings: Settings
    store: LocalStore
    keys: KeyStore
    registry: RegistryClient
    chain: ChainReader
    queue: RegistrationQueue
    anchors: TrustAnchors
    signups: SignupCodes = field(default_factory=SignupCodes)

    async def aclose(self) -> None:
        await self.queue.stop()
        await self.registry.aclose()
        await self.chain.aclose()


def build_context(settings: Settings) -> AppContext:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return AppContext(
        settings=settings,
        store=LocalStore(settings.state_file),
        keys=KeyStore(settings.keys_dir),
        registry=RegistryClient(settings.registry_url, timeout=settings.registry_timeout_seconds),
        chain=ChainReader(settings.chain_rpc_url),
        queue=RegistrationQueue(),
        anchors=TrustAnchors(),
    )


def ensure_trust_anchors(ctx: AppContext) -> TrustAnchors:
    """Create each domain's authority key if needed and publish trust-anchors.json.

    Each anchor is pinned with its authority type (accreditation body, quality-
    assurance agency, business registry), so a verifier knows what it vouches for.
    Demo shortcut: the authorities' keys live with this app. In production DAK and
    KAA keep their own keys and publish this file themselves.
    """
    anchors = TrustAnchors()
    for domain in all_domains():
        pinned = [(domain.trust_anchor_id, domain.authority_kind)]
        if domain.signup_authority and not domain.self_registration_only:
            pinned.append(domain.signup_authority)
        for actor_id, kind in pinned:
            key = ctx.keys.get_or_create(actor_id)
            anchors.add(TrustAnchor(
                id=actor_id,
                name=ACTOR_NAMES.get(actor_id, actor_id),
                domain=domain.name,
                keyId=key.key_id,
                publicKeyJwk=key.public_jwk,
                registryOwner=ctx.settings.registry_owner_address.lower(),
                kind=kind,
            ))
    anchors.save(ctx.settings.trust_anchors_file)
    ctx.anchors = anchors
    return anchors

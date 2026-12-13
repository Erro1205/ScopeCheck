"""Pinned trust anchors: which authority a verifier trusts for which domain.

A trust anchor is the registry identity of an authority (an accreditation body,
a quality-assurance agency, a business registry): its id, its type, its public
signing key (pinned by thumbprint) and, optionally, the wallet that must own the
TAR contracts. An authorisation passes the "accredited issuer" check
only if every version of it is signed with the anchor's key.

The verify page loads the same file (trust-anchors.json). In production the
authority publishes it itself, so verifiers do not have to take it from us.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from app.core.signing import jwk_thumbprint


@dataclass(frozen=True)
class TrustAnchor:
    id: str
    name: str
    domain: str
    keyId: str
    publicKeyJwk: dict
    registryOwner: str = ""   # optional: 0x address that must own the TAR contracts
    kind: str = ""            # authority type (app.core.authority), pinned with the key

    def __post_init__(self) -> None:
        if jwk_thumbprint(self.publicKeyJwk) != self.keyId:
            raise ValueError(f"trust anchor {self.id}: keyId does not match the public key")


class TrustAnchors:
    def __init__(self, anchors: list[TrustAnchor] | None = None):
        # Usually one per domain. The first is the domain's own authority; employment also
        # trusts ScopeCheck's register check, so a record is matched by the id it names.
        self._anchors: dict[tuple[str, str], TrustAnchor] = {}
        for a in anchors or []:
            self.add(a)

    def add(self, anchor: TrustAnchor) -> None:
        self._anchors[(anchor.domain, anchor.id)] = anchor

    def for_domain(self, domain: str, authority_id: str | None = None) -> TrustAnchor | None:
        """The anchor with this id, or else the domain's own authority."""
        pinned = [a for a in self._anchors.values() if a.domain == domain]
        return next((a for a in pinned if a.id == authority_id), pinned[0] if pinned else None)

    def all(self) -> list[TrustAnchor]:
        return list(self._anchors.values())

    def to_json(self) -> dict:
        return {"anchors": [asdict(a) for a in self._anchors.values()]}

    @classmethod
    def from_json(cls, data: dict) -> "TrustAnchors":
        return cls([TrustAnchor(**a) for a in data.get("anchors", [])])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_json(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "TrustAnchors":
        if not path.exists():
            return cls()
        return cls.from_json(json.loads(path.read_text(encoding="utf-8")))

"""Shared fixtures. Tests run without Docker: the checks are pure functions, and
the Registry client is exercised against a mock transport."""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if BACKEND.exists() and str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.core import lifecycle  # noqa: E402
from app.core.canonical import checksum  # noqa: E402
from app.core.domain import get_domain  # noqa: E402
from app.domains.employment.domain import EmploymentDomain  # noqa: E402
from app.core.models import AuthorisationEvent as AE, iso  # noqa: E402
from app.core.signing import KeyStore, sign_payload  # noqa: E402
from app.core.trust import TrustAnchor, TrustAnchors  # noqa: E402
from app.core.versions import TarHistory, TarVersion  # noqa: E402
from app.domains import load_domains  # noqa: E402

load_domains(Settings())

UTC = timezone.utc
AUTH_ID = "urn:tar:eip155.31337:aaaa000000000000000000000000000000000001"
QUAL_ID = "urn:tar:eip155.31337:aaaa000000000000000000000000000000000002"
CERT_ID = "urn:tar:eip155.31337:aaaa000000000000000000000000000000000003"


def dt(y, m, d, h=12) -> datetime:
    return datetime(y, m, d, h, tzinfo=UTC)


def tv(tar_id: str, version: int, data: dict, registered_at: datetime, onchain: str | None = None) -> TarVersion:
    """A TAR version whose on-chain checksum matches its data (unless overridden)."""
    return TarVersion(tar_id=tar_id, version=version, data=data, registry_checksum=checksum(data),
                      onchain_checksum=onchain or checksum(data), registered_at=registered_at, block_number=version)


@pytest.fixture
def labs():
    return get_domain("labs")


@pytest.fixture
def academia():
    return get_domain("academia")


@pytest.fixture
def employment():
    """With a business registry that takes part (TRUST_ANCHOR_EMPLOYMENT=arbk)."""
    return EmploymentDomain(trust_anchor_id="arbk", registration_window_days=30)


@pytest.fixture
def self_registration():
    """The default: no registry takes part, employers register themselves."""
    return get_domain("employment")


@pytest.fixture
def only_scopecheck(anchors):
    """What the default deployment pins for employment."""
    return TrustAnchors([a for a in anchors.all() if a.id != "arbk"])


@pytest.fixture
def keys(tmp_path):
    return KeyStore(tmp_path / "keys")


@pytest.fixture
def anchors(keys):
    out = TrustAnchors()
    for domain, actor, name, kind in (("labs", "dak", "DAK", "accreditation-body"),
                                      ("academia", "kaa", "KAA", "quality-assurance-agency"),
                                      ("employment", "arbk", "ARBK", "business-registry"),
                                      ("employment", "scopecheck", "ScopeCheck", "public-register-check")):
        k = keys.get_or_create(actor)
        out.add(TrustAnchor(id=actor, name=name, domain=domain, keyId=k.key_id, publicKeyJwk=k.public_jwk,
                            kind=kind))
    return out


class LabWorld:
    """A lab accredited by DAK on 27 Jan 2025 for three standards, one technician,
    and helpers to add lifecycle versions and issue certificates."""

    def __init__(self, labs, keys):
        self.domain = labs
        self.keys = keys
        self.dak = keys.get_or_create("dak")
        self.lab = keys.get_or_create("lab-ubt")
        grant = lifecycle.new_authorisation(
            labs, profile_id="urn:profile:acc", authority={"id": "dak", "name": "DAK"},
            subject={"id": "lab-ubt", "name": "UBT Construction Materials Lab",
                     "publicKeyJwk": self.lab.public_jwk, "keyId": self.lab.key_id},
            scope=["EN 12390-3:2019", "EN 933-1", "EN 1097-6"],
            valid_from=date(2025, 1, 27), valid_to=date(2029, 1, 26),
            basis="ISO/IEC 17025:2017", reference="LT-021")
        self.auth_versions = [tv(AUTH_ID, 1, sign_payload(grant, self.dak), dt(2025, 1, 27, 9))]
        qual = lifecycle.new_qualification(
            labs, profile_id="urn:profile:tq", issuer={"id": "lab-ubt", "name": "UBT Construction Materials Lab"},
            authorisation_tar_id=AUTH_ID, qualification_id="TQ-0001", holder_hash="sha256:abc",
            scope=["EN 12390-3", "EN 933-1"], effective_from=dt(2025, 2, 1, 0))
        self.qual_versions = [tv(QUAL_ID, 1, sign_payload(qual, self.lab), dt(2025, 2, 1, 9))]

    def auth_event(self, event, at: datetime, registered_at: datetime | None = None, **kw):
        prev = self.auth_versions[-1].data
        nxt = lifecycle.transition_authorisation(self.domain, prev, event, effective_from=at, **kw)
        n = len(self.auth_versions) + 1
        self.auth_versions.append(tv(AUTH_ID, n, sign_payload(nxt, self.dak), registered_at or at))

    def qual_event(self, event, at: datetime, **kw):
        prev = self.qual_versions[-1].data
        nxt = lifecycle.transition_qualification(self.domain, prev, event, effective_from=at, **kw)
        n = len(self.qual_versions) + 1
        self.qual_versions.append(tv(QUAL_ID, n, sign_payload(nxt, self.lab), at))

    def certificate(self, *, standard="EN 12390-3", test_date=date(2026, 11, 20),
                    registered_at: datetime | None = None, signer=QUAL_ID, key=None, issuer_id="lab-ubt",
                    authorisation=AUTH_ID) -> list[TarVersion]:
        fields = {"certificateNumber": "UBT-2026-0042", "testStandard": standard,
                  "testDate": test_date.isoformat(), "sample": "Concrete cubes 150 mm, C30/37",
                  "result": "Compressive strength 38.2 MPa"}
        reg = registered_at or datetime.combine(test_date, datetime.min.time(), UTC) + timedelta(days=2)
        payload = lifecycle.new_credential(
            self.domain, profile_id="urn:profile:tc", issuer={"id": issuer_id, "name": "UBT Construction Materials Lab"},
            authorisation_tar_id=authorisation, signer_tar_id=signer, fields=fields, effective_from=reg)
        return [tv(CERT_ID, 1, sign_payload(payload, key or self.lab), reg)]

    def histories(self, cert_versions):
        return (TarHistory(CERT_ID, cert_versions),
                TarHistory(AUTH_ID, list(self.auth_versions)),
                TarHistory(QUAL_ID, list(self.qual_versions)))


@pytest.fixture
def world(labs, keys):
    return LabWorld(labs, keys)


__all__ = ["dt", "tv", "iso", "AE", "AUTH_ID", "QUAL_ID", "CERT_ID"]

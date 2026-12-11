"""Generic model: Authority -> ScopedIssuer -> Credential.

* An Authority (DAK, KAA) issues an *authorisation* TAR to an issuer: an
  accreditation with a scope (standards, study programmes...). Every lifecycle
  step (scope extension, suspension, renewal...) is a new version of that TAR.
* A ScopedIssuer (a lab, a university) issues *credentials* (test certificates,
  diplomas) that point to its authorisation TAR, and optionally *qualifications*
  for the people who sign them.
* Nothing here knows about labs or diplomas: domains (app/domains) supply the
  type names and the scope rule.

All payloads are plain JSON dicts so they hash the same everywhere. Field names
shared by every domain:

    authorisation: type, domain, authority{id,name}, subject{id,name,publicKeyJwk,keyId},
                   basis, reference, scope[], validFrom, validTo, status, event,
                   effectiveFrom, note, proof
    qualification: type, domain, issuer{id,name}, authorisation, qualificationId,
                   holderHash, scope[], status, event, effectiveFrom, proof
    credential:    type, domain, issuer{id,name}, authorisation, signer?, status,
                   effectiveFrom, <domain fields>, proof
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Any


class Kind(str, Enum):
    AUTHORISATION = "authorisation"
    QUALIFICATION = "qualification"
    CREDENTIAL = "credential"


class AuthorisationStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    WITHDRAWN = "withdrawn"


class AuthorisationEvent(str, Enum):
    INITIAL_GRANT = "initial_grant"
    SCOPE_EXTENSION = "scope_extension"
    SCOPE_REDUCTION = "scope_reduction"
    SUSPENSION = "suspension"
    REINSTATEMENT = "reinstatement"
    RENEWAL = "renewal"
    WITHDRAWAL = "withdrawal"


class QualificationStatus(str, Enum):
    ACTIVE = "active"
    REVOKED = "revoked"


class CredentialStatus(str, Enum):
    ISSUED = "issued"
    REVOKED = "revoked"


class CheckStatus(str, Enum):
    PASS = "pass"
    WARN = "warn"      # passes, with a notice (e.g. lab suspended after the test date)
    FAIL = "fail"
    NA = "na"          # not used by this domain


# --- time helpers ------------------------------------------------------------------

def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_datetime(value: str | datetime | date) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    text = value.strip()
    if len(text) == 10:  # plain date
        return datetime.combine(date.fromisoformat(text), time.min, tzinfo=timezone.utc)
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value.strip()[:10])


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def start_of_day(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def end_of_day(d: date) -> datetime:
    """A credential date is judged by the state at the end of that day (UTC):
    a suspension that takes effect during the test day counts against it."""
    return start_of_day(d) + timedelta(days=1) - timedelta(microseconds=1)


def human_date(value: datetime | date | str) -> str:
    d = parse_date(value) if not isinstance(value, datetime) else value.astimezone(timezone.utc).date()
    return f"{d.day} {d.strftime('%b %Y')}"


# --- verification results --------------------------------------------------------

CHECK_IDS = ("authentic", "accredited_issuer", "in_scope", "valid_on_date", "not_withdrawn", "qualified_signer",
             "recorded_at_time")


@dataclass
class CheckResult:
    id: str
    label: str
    status: CheckStatus
    message: str
    details: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "status": self.status.value,
                "message": self.message, "details": self.details}


@dataclass
class Verdict:
    verdict: str                  # "valid" | "valid_with_notice" | "invalid"
    headline: str
    checks: list[CheckResult]
    credential: dict[str, Any]    # summary for display

    def to_dict(self) -> dict[str, Any]:
        return {"verdict": self.verdict, "headline": self.headline,
                "checks": [c.to_dict() for c in self.checks], "credential": self.credential}

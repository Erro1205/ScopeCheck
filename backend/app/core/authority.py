"""Types of authority at the top of a chain of trust.

Each domain names the type of body it trusts, and each trust anchor is pinned
with its type. Each type says plainly what it confirms and what it does not, so
a verifier never reads a business registration as if it were an accreditation.
The verify page shows these texts next to every result.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AuthorityKind:
    id: str
    label: str
    confirms: str
    does_not_confirm: str
    authorised_by: str = ""   # how a verdict says it, when the domain's own words would claim too much

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label, "confirms": self.confirms,
                "doesNotConfirm": self.does_not_confirm, "authorisedBy": self.authorised_by}


AUTHORITY_KINDS: dict[str, AuthorityKind] = {k.id: k for k in (
    AuthorityKind(
        "accreditation-body", "Accreditation body",
        "The laboratory is competent to carry out the listed test methods (ISO/IEC 17025).",
        "That a particular test result is correct: the laboratory stands behind its own results."),
    AuthorityKind(
        "quality-assurance-agency", "Quality-assurance agency",
        "The institution may award degrees in the listed study programmes.",
        "How well an individual graduate performed."),
    AuthorityKind(
        "business-registry", "Business registry",
        "The employer legally existed, was active and was registered for the listed business activities.",
        "That the person actually worked there: the employer alone vouches for that."),
    # Employers that sign themselves up (services/signup.py): ScopeCheck reads the register's
    # public data and signs what it found. The registry itself takes no part.
    AuthorityKind(
        "public-register-check", "Public register check",
        "When the employer registered here, the business register's public data listed it as open with this main activity, "
        "and ScopeCheck checked that the request came from the business.",
        "Approval by the business registry, which took no part. Nor that the person actually worked there: "
        "the employer alone vouches for that.",
        "listed in the business register, as checked by"),
)}


def authority_kind(kind_id: str) -> AuthorityKind:
    try:
        return AUTHORITY_KINDS[kind_id]
    except KeyError:
        raise KeyError(f"unknown authority type {kind_id!r}; known: {', '.join(AUTHORITY_KINDS)}") from None

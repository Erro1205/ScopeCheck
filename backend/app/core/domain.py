"""The interface every domain implements.

A domain is a set of TAR Profiles plus the rules its checks apply: the type of
authority it trusts, how scope items match, whether a credential speaks for one
day or a period, and the words its verdicts use. The six checks, the lifecycle
and the verify page are shared; a new domain (calibration labs, licensed
engineers...) only subclasses Domain.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel

from app.core.authority import authority_kind


class Domain(ABC):
    # --- identity -------------------------------------------------------------------
    name: ClassVar[str]                 # "labs"
    label: ClassVar[str]                # "Testing laboratories"

    # --- TAR Profile type names ---------------------------------------------------------
    authorisation_type: ClassVar[str]   # "Accreditation"
    credential_type: ClassVar[str]      # "TestCertificate"
    qualification_type: ClassVar[str | None] = None   # "TechnicianQualification", or None

    # --- the authority at the top of the chain ---------------------------------------------
    # Its type (app.core.authority): what it confirms and what it does not.
    authority_kind: str = "accreditation-body"
    # A second trusted signer for issuers that sign themselves up: (authority id, its type).
    signup_authority: ClassVar[tuple[str, str] | None] = None

    # --- wording used in verdicts ------------------------------------------------------
    authority_noun: str = "accreditation body"
    authorisation_noun: ClassVar[str] = "accreditation"   # "registration"
    authorised_word: ClassVar[str] = "accredited"         # "registered"
    authorised_by: ClassVar[str] = "accredited by"        # "registered with"
    issuer_noun: ClassVar[str] = "Issuer"           # "Lab"
    scope_noun: ClassVar[str] = "scope item"        # "standard"
    credential_noun: ClassVar[str] = "credential"   # "certificate"
    date_noun: ClassVar[str] = "credential date"    # "test date"
    signer_noun: ClassVar[str] = "signatory"        # "technician"
    period_noun: ClassVar[str] = "period"           # "employment period"

    # The six checks this domain runs, in order (ids from core/checks.py LABELS), and
    # labels that differ from the shared ones (e.g. "Registered employer").
    check_ids: ClassVar[tuple[str, ...]] = ("authentic", "accredited_issuer", "in_scope", "valid_on_date",
                                            "not_withdrawn", "qualified_signer")
    check_labels: ClassVar[dict[str, str]] = {}

    # Where a credential keeps its scope item and its date, and which scope rule
    # applies. The verify page (frontend/src/lib/engine.js) implements each rule by name.
    scope_field: ClassVar[str]
    date_field: ClassVar[str]
    scope_rule: ClassVar[str] = "identifier"
    # A credential that speaks for a period (employment) names its start and end
    # fields; the end may be empty ("still employed"), meaning up to the credential
    # date. The issuer must then be authorised for the whole period, not one day.
    period_fields: ClassVar[tuple[str, str] | None] = None
    # [label, payload field] pairs shown on the verify page (values come from verified data).
    display_fields: ClassVar[list[tuple[str, str]]] = []
    # How many times the printed PDF (services/pdf.py) shows each display field, when more
    # than once. An uploaded PDF must show the on-chain value every time, so editing one
    # spot is caught. tests/test_pdf_layout.py keeps these in step with the layouts.
    printed_counts: ClassVar[dict[str, int]] = {}

    # Default legal basis shown in the grant form.
    default_basis: ClassVar[str] = ""
    # Wording and examples for the portal's grant form (title, placeholders, hints).
    grant_form: ClassVar[dict[str, Any]] = {}

    # Folder with one @context JSON per profile: <type name>.json
    profiles_dir: ClassVar[Path]

    # Input accepted when an issuer creates a credential.
    credential_input: ClassVar[type[BaseModel]]

    def __init__(self, *, trust_anchor_id: str, registration_window_days: int):
        self.trust_anchor_id = trust_anchor_id
        self.registration_window_days = registration_window_days
        if self.self_registration_only:
            self.authority_kind = self.signup_authority[1]
            self.authority_noun = "authority"

    @property
    def self_registration_only(self) -> bool:
        """No registry takes part: the sign-up authority is the domain's only one."""
        return bool(self.signup_authority) and self.trust_anchor_id == self.signup_authority[0]

    @property
    def requires_signer(self) -> bool:
        return self.qualification_type is not None

    def authority_kinds(self) -> tuple[str, ...]:
        kinds = (self.authority_kind, *([self.signup_authority[1]] if self.signup_authority else []))
        return tuple(dict.fromkeys(kinds))

    def profile_types(self) -> list[str]:
        types = [self.authorisation_type, self.credential_type]
        if self.qualification_type:
            types.insert(1, self.qualification_type)
        return types

    def load_profile(self, type_name: str) -> dict:
        return json.loads((self.profiles_dir / f"{type_name}.json").read_text(encoding="utf-8"))

    # --- the scope rule ------------------------------------------------------------------
    @abstractmethod
    def normalise(self, item: str) -> str:
        """Canonical form of a scope identifier (stated rule, see each domain)."""

    def matches(self, scope_entry: str, item: str) -> bool:
        """Does `item` (cited by a credential) fall under `scope_entry`?"""
        return self.normalise(scope_entry) == self.normalise(item)

    def in_scope(self, scope: list[str], item: str) -> bool:
        return any(self.matches(entry, item) for entry in scope or [])

    def merge_scope(self, scope: list[str], items: list[str]) -> list[str]:
        merged = list(scope)
        for item in items:
            if not any(self.normalise(e) == self.normalise(item) for e in merged):
                merged.append(item.strip())
        return merged

    def remove_from_scope(self, scope: list[str], items: list[str]) -> list[str]:
        drop = {self.normalise(i) for i in items}
        return [e for e in scope if self.normalise(e) not in drop]

    # --- reading credentials -------------------------------------------------------------
    def credential_scope_item(self, credential: dict) -> str:
        """The scope identifier a credential relies on (test standard, programme id)."""
        return credential[self.scope_field]

    def credential_date(self, credential: dict) -> date:
        """The date the credential speaks for (test date, award date, issue date)."""
        return date.fromisoformat(str(credential[self.date_field])[:10])

    def credential_period(self, credential: dict) -> tuple[date, date] | None:
        """(start, end) for period credentials; the end defaults to the credential date."""
        if not self.period_fields:
            return None
        start_field, end_field = self.period_fields
        start = date.fromisoformat(str(credential[start_field])[:10])
        end = credential.get(end_field)
        return start, (date.fromisoformat(str(end)[:10]) if end else self.credential_date(credential))

    def check_label(self, check_id: str, default: str) -> str:
        return self.check_labels.get(check_id, default)

    def describe(self) -> dict[str, Any]:
        """Everything a client needs to run the checks for this domain."""
        return {
            "name": self.name, "label": self.label,
            "authorisationType": self.authorisation_type, "credentialType": self.credential_type,
            "qualificationType": self.qualification_type,
            "registrationWindowDays": self.registration_window_days,
            "scopeField": self.scope_field, "dateField": self.date_field, "scopeRule": self.scope_rule,
            "periodFields": list(self.period_fields) if self.period_fields else None,
            "displayFields": [list(p) for p in self.display_fields],
            "printedCounts": dict(self.printed_counts),
            "authorityKind": authority_kind(self.authority_kind).to_dict(),
            "authorityKinds": [authority_kind(k).to_dict() for k in self.authority_kinds()],
            "checkIds": list(self.check_ids),
            "checkLabels": dict(self.check_labels),
            "nouns": {"authority": self.authority_noun, "issuer": self.issuer_noun, "scope": self.scope_noun,
                      "credential": self.credential_noun, "date": self.date_noun, "signer": self.signer_noun,
                      "authorisation": self.authorisation_noun, "authorised": self.authorised_word,
                      "authorisedBy": self.authorised_by, "period": self.period_noun},
        }

    @abstractmethod
    def build_credential_fields(self, data: BaseModel, *, salt: str) -> tuple[dict, dict]:
        """Domain fields for the payload, and private fields kept off-chain."""

    @abstractmethod
    def describe_credential(self, credential: dict, private: dict) -> dict[str, Any]:
        """Title and rows for the PDF and the verify page."""


_DOMAINS: dict[str, Domain] = {}


def register_domain(domain: Domain) -> Domain:
    _DOMAINS[domain.name] = domain
    return domain


def get_domain(name: str) -> Domain:
    try:
        return _DOMAINS[name]
    except KeyError:
        raise KeyError(f"unknown domain {name!r}; known: {', '.join(_DOMAINS)}") from None


def all_domains() -> list[Domain]:
    return list(_DOMAINS.values())


def domain_for_type(type_name: str) -> Domain | None:
    for d in _DOMAINS.values():
        if type_name in d.profile_types():
            return d
    return None

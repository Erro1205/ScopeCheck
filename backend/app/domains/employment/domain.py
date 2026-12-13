"""Work experience: the business register -> employer registered for business activities ->
work-experience certificate. No registry takes part for now: employers register themselves and
ScopeCheck checks the register's public data (TRUST_ANCHOR_EMPLOYMENT, services/signup.py).

What it proves: the employer signed the certificate, and the employer legally
existed, was active and was registered for the activity of the job on every day
of the employment period. What it does not prove: that the person really worked
there. The employer alone vouches for that (pension contribution records would
be the stronger source, see the README).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.core.canonical import salted_hash
from app.core.domain import Domain
from app.domains.employment.scope import nace_matches, normalise_nace


class WorkExperienceInput(BaseModel):
    certificateNumber: str = Field(title="Certificate number", min_length=1, max_length=64)
    employeeName: str = Field(title="Employee name", min_length=2, max_length=200,
                              description="kept off-chain; only a salted hash is registered")
    jobTitle: str = Field(title="Job title", min_length=2, max_length=120, description="e.g. 'Site engineer'")
    activityCode: str = Field(title="Business activity (NACE)", min_length=2, max_length=80,
                              description="e.g. 41.20, one of the employer's registered activities")
    startDate: date = Field(title="Employed from")
    endDate: date | None = Field(title="Employed until", default=None,
                                 description="leave empty if still employed on the issue date")
    workingTime: str = Field(title="Working time", min_length=2, max_length=80,
                             description="e.g. 'Full-time, 40 hours a week'")
    duties: str | None = Field(title="Main duties", default=None, max_length=500)
    issueDate: date = Field(title="Issue date")

    @model_validator(mode="after")
    def _period(self) -> "WorkExperienceInput":
        end = self.endDate or self.issueDate
        if end < self.startDate:
            raise ValueError("the employment cannot end before it starts")
        if end > self.issueDate:
            raise ValueError("the employment must end on or before the issue date")
        return self


class EmploymentDomain(Domain):
    name = "employment"
    label = "Work experience"
    authorisation_type = "BusinessRegistration"
    qualification_type = None
    credential_type = "WorkExperienceCertificate"
    authority_kind = "business-registry"
    signup_authority = ("scopecheck", "public-register-check")
    authority_noun = "business registry"
    authorisation_noun = "registration"
    authorised_word = "registered"
    authorised_by = "registered with"
    issuer_noun = "Employer"
    scope_noun = "activity code"
    credential_noun = "work-experience certificate"
    date_noun = "issue date"
    signer_noun = "signatory"
    period_noun = "employment period"
    # No signer qualification here; the sixth check asks whether the dates were recorded at the time.
    check_ids = ("authentic", "accredited_issuer", "in_scope", "valid_on_date", "not_withdrawn", "recorded_at_time")
    check_labels = {"accredited_issuer": "Registered employer", "in_scope": "Registered activity",
                    "valid_on_date": "Active for the period"}
    scope_field = "activityCode"
    date_field = "issueDate"
    scope_rule = "nace"
    period_fields = ("startDate", "endDate")
    display_fields = [("Certificate no.", "certificateNumber"), ("Job title", "jobTitle"),
                      ("Business activity", "activityCode"), ("Employed from", "startDate"),
                      ("Employed until", "endDate"), ("Working time", "workingTime"), ("Main duties", "duties"),
                      ("Issue date", "issueDate"), ("Employee reference", "employeeHash")]
    printed_counts = {"certificateNumber": 2, "jobTitle": 2, "startDate": 2, "endDate": 2, "issueDate": 3}
    default_basis = "Law on Business Organizations"
    grant_form = {
        "title": "Register an employer", "subjectPlaceholder": "e.g. Dardania Web Studio LLC",
        "referenceLabel": "Business number", "referencePlaceholder": "810123456",
        "scopePlaceholder": "41.20",
        "scopeHint": "Type a NACE activity code and press Enter, e.g. 41.20. A division such as 41 covers every class in it.",
        "validFromLabel": "Registered on",
        "validFromHint": "The date the business was registered: work before it cannot be certified.",
        "validTo": "2099-12-31",
        "validToHint": "Business registrations do not expire: keep the far date unless the registry set an end.",
    }
    profiles_dir = Path(__file__).parent / "profiles"
    credential_input = WorkExperienceInput

    def normalise(self, item: str) -> str:
        return normalise_nace(item)

    def matches(self, scope_entry: str, item: str) -> bool:
        return nace_matches(scope_entry, item)

    def build_credential_fields(self, data: BaseModel, *, salt: str) -> tuple[dict, dict]:
        assert isinstance(data, WorkExperienceInput)
        fields: dict[str, Any] = {
            "certificateNumber": data.certificateNumber.strip(),
            "jobTitle": data.jobTitle.strip(),
            "activityCode": data.activityCode.strip(),
            "startDate": data.startDate.isoformat(),
            "workingTime": data.workingTime.strip(),
            "issueDate": data.issueDate.isoformat(),
            "employeeHash": salted_hash(data.employeeName.strip(), salt),
        }
        if data.endDate:
            fields["endDate"] = data.endDate.isoformat()
        if data.duties and data.duties.strip():
            fields["duties"] = data.duties.strip()
        return fields, {"employeeName": data.employeeName.strip(), "salt": salt}

    def describe_credential(self, credential: dict, private: dict) -> dict[str, Any]:
        rows = []
        if private.get("employeeName"):
            rows.append(["Employee", private["employeeName"]])
        until = credential.get("endDate") or f"still employed on {credential.get('issueDate', '')}"
        rows += [
            ["Certificate no.", credential.get("certificateNumber", "")],
            ["Job title", credential.get("jobTitle", "")],
            ["Business activity", credential.get("activityCode", "")],
            ["Employed", f"{credential.get('startDate', '')} to {until}"],
            ["Working time", credential.get("workingTime", "")],
        ]
        if credential.get("duties"):
            rows.append(["Main duties", credential["duties"]])
        rows += [
            ["Issue date", credential.get("issueDate", "")],
            ["Employee reference", credential.get("employeeHash", "")[:23] + "…"],
        ]
        return {"title": "Work-experience certificate", "rows": rows}

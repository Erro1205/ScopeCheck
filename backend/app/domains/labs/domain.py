"""Testing laboratories: DAK -> lab accredited for EN/ISO standards -> test certificate."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.core.domain import Domain
from app.domains.labs.scope import normalise_standard, standard_matches


class TestCertificateInput(BaseModel):
    __test__ = False  # not a pytest class

    certificateNumber: str = Field(title="Certificate number", min_length=1, max_length=64)
    testStandard: str = Field(title="Test standard", description="e.g. EN 12390-3:2019", min_length=2, max_length=120)
    testDate: date = Field(title="Test date")
    sample: str = Field(title="Sample", min_length=1, max_length=200, description="e.g. 'Concrete cubes 150 mm, C30/37'")
    result: str = Field(title="Result", min_length=1, max_length=500, description="e.g. 'Compressive strength 38.2 MPa'")
    conformity: str | None = Field(title="Conformity statement", default=None, max_length=200)
    client: str | None = Field(title="Client", default=None, max_length=200, description="kept off-chain")


class LabsDomain(Domain):
    name = "labs"
    label = "Testing laboratories"
    authorisation_type = "Accreditation"
    qualification_type = "TechnicianQualification"
    credential_type = "TestCertificate"
    authority_kind = "accreditation-body"
    authority_noun = "accreditation body"
    issuer_noun = "Lab"
    scope_noun = "standard"
    credential_noun = "certificate"
    date_noun = "test date"
    signer_noun = "technician"
    scope_field = "testStandard"
    date_field = "testDate"
    scope_rule = "en-standard"
    display_fields = [("Certificate no.", "certificateNumber"), ("Test standard", "testStandard"),
                      ("Test date", "testDate"), ("Sample", "sample"), ("Result", "result"),
                      ("Conformity", "conformity")]
    printed_counts = {"certificateNumber": 2}
    default_basis = "ISO/IEC 17025:2017"
    grant_form = {
        "title": "Grant an accreditation", "subjectPlaceholder": "e.g. Prishtina Concrete Testing Laboratory",
        "referenceLabel": "Accreditation number", "referencePlaceholder": "LT-021",
        "scopePlaceholder": "EN 12390-3:2019",
        "scopeHint": "Type a standard and press Enter, e.g. EN 12390-3:2019. National prefixes are matched automatically.",
        "validYears": 4,
    }
    profiles_dir = Path(__file__).parent / "profiles"
    credential_input = TestCertificateInput

    def normalise(self, item: str) -> str:
        return normalise_standard(item)

    def matches(self, scope_entry: str, item: str) -> bool:
        return standard_matches(scope_entry, item)

    def build_credential_fields(self, data: BaseModel, *, salt: str) -> tuple[dict, dict]:
        assert isinstance(data, TestCertificateInput)
        fields: dict[str, Any] = {
            "certificateNumber": data.certificateNumber.strip(),
            "testStandard": data.testStandard.strip(),
            "testDate": data.testDate.isoformat(),
            "sample": data.sample.strip(),
            "result": data.result.strip(),
        }
        if data.conformity:
            fields["conformity"] = data.conformity.strip()
        private = {"client": data.client} if data.client else {}
        return fields, private

    def describe_credential(self, credential: dict, private: dict) -> dict[str, Any]:
        rows = [
            ["Certificate no.", credential.get("certificateNumber", "")],
            ["Test standard", credential.get("testStandard", "")],
            ["Test date", credential.get("testDate", "")],
            ["Sample", credential.get("sample", "")],
            ["Result", credential.get("result", "")],
        ]
        if credential.get("conformity"):
            rows.append(["Conformity", credential["conformity"]])
        if private.get("client"):
            rows.append(["Client", private["client"]])
        return {"title": "Test certificate", "rows": rows}

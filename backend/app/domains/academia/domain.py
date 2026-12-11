"""Academia: KAA -> university accredited for study programmes -> diploma."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.core.canonical import salted_hash
from app.core.domain import Domain
from app.domains.academia.scope import normalise_programme


class DiplomaInput(BaseModel):
    diplomaNumber: str = Field(title="Diploma number", min_length=1, max_length=64)
    programmeId: str = Field(title="Programme id", description="e.g. UBT-CSE-BSC", min_length=2, max_length=80)
    programmeName: str = Field(title="Programme name", min_length=2, max_length=200)
    degree: str = Field(title="Degree", min_length=2, max_length=120, description="e.g. 'Bachelor of Science'")
    awardDate: date = Field(title="Award date")
    graduateName: str = Field(title="Graduate name", min_length=2, max_length=200, description="kept off-chain; only a salted hash is registered")


class AcademiaDomain(Domain):
    name = "academia"
    label = "Higher education"
    authorisation_type = "ProgrammeAccreditation"
    qualification_type = None
    credential_type = "Diploma"
    authority_kind = "quality-assurance-agency"
    authority_noun = "accreditation agency"
    issuer_noun = "University"
    scope_noun = "study programme"
    credential_noun = "diploma"
    date_noun = "award date"
    signer_noun = "signatory"
    scope_field = "programmeId"
    date_field = "awardDate"
    scope_rule = "identifier"
    display_fields = [("Diploma no.", "diplomaNumber"), ("Degree", "degree"), ("Study programme", "programmeName"),
                      ("Programme id", "programmeId"), ("Award date", "awardDate"),
                      ("Graduate reference", "graduateHash")]
    default_basis = "KAA programme accreditation"
    grant_form = {
        "title": "Grant an accreditation", "subjectPlaceholder": "e.g. University of Prishtina",
        "referenceLabel": "Accreditation number", "referencePlaceholder": "KAA-2026-014",
        "scopePlaceholder": "UP-CSE-BSC", "scopeHint": "Type a programme id and press Enter, e.g. UP-CSE-BSC.",
        "validYears": 4,
    }
    profiles_dir = Path(__file__).parent / "profiles"
    credential_input = DiplomaInput

    def normalise(self, item: str) -> str:
        return normalise_programme(item)

    def build_credential_fields(self, data: BaseModel, *, salt: str) -> tuple[dict, dict]:
        assert isinstance(data, DiplomaInput)
        fields = {
            "diplomaNumber": data.diplomaNumber.strip(),
            "programmeId": data.programmeId.strip(),
            "programmeName": data.programmeName.strip(),
            "degree": data.degree.strip(),
            "awardDate": data.awardDate.isoformat(),
            "graduateHash": salted_hash(data.graduateName.strip(), salt),
        }
        return fields, {"graduateName": data.graduateName.strip(), "salt": salt}

    def describe_credential(self, credential: dict, private: dict) -> dict[str, Any]:
        rows = []
        if private.get("graduateName"):
            rows.append(["Graduate", private["graduateName"]])
        rows += [
            ["Diploma no.", credential.get("diplomaNumber", "")],
            ["Degree", credential.get("degree", "")],
            ["Study programme", f"{credential.get('programmeName', '')} ({credential.get('programmeId', '')})"],
            ["Award date", credential.get("awardDate", "")],
            ["Graduate reference", credential.get("graduateHash", "")[:23] + "…"],
        ]
        return {"title": "Diploma", "rows": rows}

"""Each domain = TAR Profiles + the rules its checks apply, on the same core."""
from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings
from app.core.domain import all_domains, register_domain

ROOT_PROFILE_FILE = Path(__file__).parent / "root-profile.json"
ROOT_PLACEHOLDER = "{{ROOT_PROFILE}}"


def load_domains(settings: Settings) -> None:
    from app.domains.academia.domain import AcademiaDomain
    from app.domains.employment.domain import EmploymentDomain
    from app.domains.labs.domain import LabsDomain

    if all_domains():
        return
    register_domain(LabsDomain(trust_anchor_id=settings.trust_anchor_labs,
                               registration_window_days=settings.labs_registration_window_days))
    register_domain(AcademiaDomain(trust_anchor_id=settings.trust_anchor_academia,
                                   registration_window_days=settings.academia_registration_window_days))
    register_domain(EmploymentDomain(trust_anchor_id=settings.trust_anchor_employment,
                                     registration_window_days=settings.employment_registration_window_days))


def root_profile() -> dict:
    return json.loads(ROOT_PROFILE_FILE.read_text(encoding="utf-8"))


def with_root(profile: dict, root_tar_id: str) -> dict:
    """Replace the root-profile placeholder in a profile's @context with its TAR id."""
    text = json.dumps(profile, ensure_ascii=False).replace(ROOT_PLACEHOLDER, root_tar_id)
    return json.loads(text)

"""Point-in-time resolution and lifecycle transitions."""
from __future__ import annotations

from datetime import date

import pytest

from app.core import lifecycle
from app.core.lifecycle import LifecycleError
from app.core.models import AuthorisationEvent as AE, end_of_day
from app.core.versions import changes_after, effective_version, start_of_state

from conftest import dt


def test_effective_version_follows_effective_dates(world):
    world.auth_event(AE.SCOPE_EXTENSION, dt(2026, 3, 1, 0), items=["EN 14342"])
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0))
    world.auth_event(AE.REINSTATEMENT, dt(2026, 12, 20, 0))
    v = world.auth_versions

    assert effective_version(v, dt(2025, 1, 1)) is None                  # before the grant
    assert effective_version(v, dt(2025, 6, 1)).version == 1
    assert effective_version(v, dt(2026, 6, 1)).version == 2              # after the extension
    assert effective_version(v, end_of_day(date(2026, 12, 1))).data["status"] == "suspended"
    assert effective_version(v, dt(2026, 12, 25)).data["status"] == "active"


def test_retroactive_change_registered_later_still_applies(world):
    # Registered on 9 Dec, effective from 1 Dec: the state on 5 Dec is "suspended".
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0), registered_at=dt(2026, 12, 9))
    assert effective_version(world.auth_versions, dt(2026, 12, 5)).data["status"] == "suspended"


def test_ties_go_to_the_higher_version(world):
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0))
    world.auth_event(AE.REINSTATEMENT, dt(2026, 12, 1, 0))   # correction, same instant
    assert effective_version(world.auth_versions, dt(2026, 12, 2)).data["status"] == "active"


def test_changes_after_and_start_of_state(world):
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0))
    world.auth_event(AE.SCOPE_REDUCTION, dt(2026, 12, 5, 0), items=["EN 933-1"])
    later = changes_after(world.auth_versions, end_of_day(date(2026, 11, 20)))
    assert [v.data["event"] for v in later] == ["suspension", "scope_reduction"]
    current = effective_version(world.auth_versions, dt(2026, 12, 6))
    assert start_of_state(world.auth_versions, current, "status").data["event"] == "suspension"


def test_lifecycle_rules(labs, world):
    grant = world.auth_versions[0].data
    with pytest.raises(LifecycleError):
        lifecycle.transition_authorisation(labs, grant, AE.REINSTATEMENT)          # not suspended
    suspended = lifecycle.transition_authorisation(labs, grant, AE.SUSPENSION)
    with pytest.raises(LifecycleError):
        lifecycle.transition_authorisation(labs, suspended, AE.SUSPENSION)         # already suspended
    with pytest.raises(LifecycleError):
        lifecycle.transition_authorisation(labs, grant, AE.SCOPE_REDUCTION, items=["EN 14342"])  # not in scope
    with pytest.raises(LifecycleError):
        lifecycle.transition_authorisation(labs, grant, AE.RENEWAL, valid_to=date(2028, 1, 1))   # shortens
    renewed = lifecycle.transition_authorisation(labs, suspended, AE.RENEWAL, valid_to=date(2033, 1, 26))
    assert renewed["status"] == "active" and renewed["validTo"] == "2033-01-26"
    withdrawn = lifecycle.transition_authorisation(labs, grant, AE.WITHDRAWAL)
    with pytest.raises(LifecycleError):
        lifecycle.transition_authorisation(labs, withdrawn, AE.REINSTATEMENT)
    assert "proof" not in suspended  # transitions start from the unsigned payload


def test_extension_deduplicates_by_normalised_form(labs, world):
    grant = world.auth_versions[0].data
    nxt = lifecycle.transition_authorisation(labs, grant, AE.SCOPE_EXTENSION, items=["SK EN 933-1", "EN 14342"])
    assert nxt["scope"] == ["EN 12390-3:2019", "EN 933-1", "EN 1097-6", "EN 14342"]


def test_credential_rejects_reserved_fields(labs):
    with pytest.raises(LifecycleError):
        lifecycle.new_credential(labs, profile_id="p", issuer={"id": "l", "name": "L"},
                                 authorisation_tar_id="a", signer_tar_id="s", fields={"status": "x"})
    with pytest.raises(LifecycleError):
        lifecycle.new_credential(labs, profile_id="p", issuer={"id": "l", "name": "L"},
                                 authorisation_tar_id="a", fields={})                     # labs need a signer

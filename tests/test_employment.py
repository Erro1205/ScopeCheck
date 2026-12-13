"""Work experience: the employer must be registered, active and registered for the
job's business activity on every day of the employment period."""
from __future__ import annotations

import copy
from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from app.core import lifecycle
from app.core.canonical import salted_hash
from app.core.checks import VerificationBundle, verify
from app.core.models import AuthorisationEvent as AE
from app.core.signing import sign_payload
from app.core.trust import TrustAnchor, TrustAnchors
from app.core.versions import TarHistory
from app.domains.employment.scope import nace_matches, normalise_nace

from conftest import AUTH_ID, CERT_ID, dt, tv

NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)


class EmployerWorld:
    """Prishtina Builders, registered with ARBK on 1 Mar 2018 for division 41 (construction
    of buildings) and class 43.21 (electrical installation)."""

    def __init__(self, employment, keys, *, scope=("41", "43.21"), valid_from=date(2018, 3, 1),
                 joined: datetime | None = None, authority=("arbk", "ARBK"), key: str | None = None):
        self.domain = employment
        self.arbk = keys.get_or_create(key or authority[0])
        self.employer = keys.get_or_create("emp-pb")
        reg = lifecycle.new_authorisation(
            employment, profile_id="urn:profile:br", authority={"id": authority[0], "name": authority[1]},
            subject={"id": "emp-pb", "name": "Prishtina Builders LLC",
                     "publicKeyJwk": self.employer.public_jwk, "keyId": self.employer.key_id},
            scope=list(scope), valid_from=valid_from, valid_to=date(2099, 12, 31),
            basis="Law on Business Organizations", reference="810123456")
        # anchored on ScopeCheck ("joined") on 1 Nov 2026 unless stated otherwise
        self.versions = [tv(AUTH_ID, 1, sign_payload(reg, self.arbk), joined or dt(2026, 11, 1))]

    def event(self, event, at: datetime, **kw):
        nxt = lifecycle.transition_authorisation(self.domain, self.versions[-1].data, event, effective_from=at, **kw)
        self.versions.append(tv(AUTH_ID, len(self.versions) + 1, sign_payload(nxt, self.arbk), at))

    def certificate(self, *, activity="41.20", start=date(2021, 4, 1), end: date | None = date(2024, 6, 30),
                    issue=date(2024, 7, 1), registered: datetime | None = None, raw: dict | None = None):
        if raw is None:
            data = self.domain.credential_input(
                certificateNumber="PB-WE-2024-007", employeeName="Arta Gashi", jobTitle="Site engineer",
                activityCode=activity, startDate=start, endDate=end, workingTime="Full-time, 40 hours a week",
                duties="Supervision of reinforced-concrete works", issueDate=issue)
            fields, _ = self.domain.build_credential_fields(data, salt="s")
        else:
            fields = raw
        reg = registered or datetime.combine(issue, datetime.min.time(), timezone.utc).replace(hour=10)
        payload = lifecycle.new_credential(
            self.domain, profile_id="urn:profile:we", issuer={"id": "emp-pb", "name": "Prishtina Builders LLC"},
            authorisation_tar_id=AUTH_ID, fields=fields, effective_from=reg)
        return TarHistory(CERT_ID, [tv(CERT_ID, 1, sign_payload(payload, self.employer), reg)])

    def record(self, *, start: date, recorded: date, end: date | None = None, end_recorded: date | None = None,
               activity="41.20") -> TarHistory:
        """A record opened when the job started (still employed), and optionally a second
        version that puts the end date on it."""
        data = self.domain.credential_input(
            certificateNumber="PB-WE-2026-011", employeeName="Arta Gashi", jobTitle="Site engineer",
            activityCode=activity, startDate=start, workingTime="Full-time, 40 hours a week", issueDate=recorded)
        fields, _ = self.domain.build_credential_fields(data, salt="s")
        at = datetime.combine(recorded, datetime.min.time(), timezone.utc).replace(hour=10)
        first = lifecycle.new_credential(
            self.domain, profile_id="urn:profile:we", issuer={"id": "emp-pb", "name": "Prishtina Builders LLC"},
            authorisation_tar_id=AUTH_ID, fields=fields, effective_from=at)
        versions = [tv(CERT_ID, 1, sign_payload(first, self.employer), at)]
        if end:
            at2 = datetime.combine(end_recorded, datetime.min.time(), timezone.utc).replace(hour=10)
            ended = lifecycle.end_period(self.domain, first, end=end, issued=end_recorded, effective_from=at2)
            versions.append(tv(CERT_ID, 2, sign_payload(ended, self.employer), at2))
        return TarHistory(CERT_ID, versions)

    def bundle(self, cert):
        return VerificationBundle(cert, TarHistory(AUTH_ID, list(self.versions)))


@pytest.fixture
def employer(employment, keys):
    return EmployerWorld(employment, keys)


def run(world, anchors, cert):
    return verify(world.bundle(cert), world.domain, anchors, now=NOW)


def check(v, check_id):
    return next(c for c in v.checks if c.id == check_id)


# --- scope rule -----------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("41.20", "41.20"), ("4120", "41.20"), ("F 41.20", "41.20"), ("f41.20", "41.20"),
    ("41.20 Construction of buildings", "41.20"), ("41", "41"), ("41.2", "41.2"), ("43.21", "43.21"),
    ("41.203", "41.203"), ("Retail", "RETAIL"),
])
def test_nace_normalisation(raw, expected):
    assert normalise_nace(raw) == expected


@pytest.mark.parametrize("entry,item,ok", [
    ("41", "41.20", True), ("41.2", "41.20", True), ("41.20", "4120", True), ("F 41", "41.10", True),
    ("41.20", "41", False), ("41.20", "41.2", False), ("41", "42.11", False), ("43.21", "43.22", False),
])
def test_nace_hierarchy(entry, item, ok):
    assert nace_matches(entry, item) is ok


# --- the input --------------------------------------------------------------------------------------

def test_period_must_end_by_the_issue_date(employment):
    base = dict(certificateNumber="X", employeeName="Arta Gashi", jobTitle="Engineer", activityCode="41.20",
                workingTime="Full-time", startDate=date(2021, 4, 1), issueDate=date(2024, 7, 1))
    with pytest.raises(ValidationError, match="end on or before the issue date"):
        employment.credential_input(**base, endDate=date(2024, 8, 1))
    with pytest.raises(ValidationError, match="cannot end before it starts"):
        employment.credential_input(**base, endDate=date(2020, 1, 1))


def test_employee_name_stays_off_chain(employer):
    cert = employer.certificate()
    data = cert.latest.data
    assert data["employeeHash"] == salted_hash("Arta Gashi", "s")
    assert "Arta Gashi" not in str(data)


# --- verdicts ------------------------------------------------------------------------------------------

def statuses(v):
    return {c.id: c.status.value for c in v.checks}


def test_work_from_before_the_system_is_valid_with_a_notice(employer, anchors):
    """Certified in 2024 for work since 2021, by an employer that joined ScopeCheck in Nov 2026."""
    v = run(employer, anchors, employer.certificate())
    assert v.verdict == "valid_with_notice", v.to_dict()
    assert v.headline == ("Recorded afterwards: the employment period began before the employer joined "
                          "ScopeCheck (1 Nov 2026), so its dates rest on the employer's word.")
    assert statuses(v) == {"authentic": "pass", "accredited_issuer": "pass", "in_scope": "pass",
                           "valid_on_date": "pass", "not_withdrawn": "pass", "recorded_at_time": "warn"}
    assert check(v, "in_scope").message == "41.20 is in the registered scope from 1 Apr 2021 to 30 Jun 2024."
    assert check(v, "accredited_issuer").message == "Prishtina Builders LLC is registered with ARBK (810123456)."
    assert "Authority type: Business registry" in check(v, "accredited_issuer").details
    labels = {c.id: c.label for c in v.checks}
    assert labels["accredited_issuer"] == "Registered employer"
    assert labels["in_scope"] == "Registered activity"
    assert labels["valid_on_date"] == "Active for the period"
    assert labels["recorded_at_time"] == "Recorded at the time"
    assert v.credential["period"] == ["2021-04-01", "2024-06-30"]


def test_still_employed_runs_to_the_issue_date(employer, anchors):
    v = run(employer, anchors, employer.certificate(end=None))
    assert v.verdict == "valid_with_notice"
    assert check(v, "in_scope").message.endswith("from 1 Apr 2021 to 1 Jul 2024.")


# --- recorded at the time ------------------------------------------------------------------------------

def test_recorded_when_the_job_started(employer, anchors):
    v = run(employer, anchors, employer.record(start=date(2026, 11, 10), recorded=date(2026, 11, 12)))
    assert v.verdict == "valid", v.to_dict()
    assert v.headline == ("Authentic work-experience certificate from a registered employer, "
                          "in scope for the whole employment period.")
    assert check(v, "recorded_at_time").message == "Recorded at the time: the start was anchored on 12 Nov 2026."


def test_start_and_end_recorded_at_the_time(employer, anchors):
    cert = employer.record(start=date(2026, 11, 10), recorded=date(2026, 11, 12),
                           end=date(2026, 12, 5), end_recorded=date(2026, 12, 6))
    v = run(employer, anchors, cert)
    assert v.verdict == "valid", v.to_dict()
    assert check(v, "recorded_at_time").message == \
        "Recorded at the time: the start was anchored on 12 Nov 2026 and the end on 6 Dec 2026."
    assert check(v, "in_scope").message.endswith("from 10 Nov 2026 to 5 Dec 2026.")
    # the QR code printed when the job started still verifies, with a notice that it has ended since
    first = verify(VerificationBundle(cert, TarHistory(AUTH_ID, list(employer.versions)), claims_version=1),
                   employer.domain, anchors, now=NOW)
    assert first.verdict == "valid_with_notice"
    assert check(first, "not_withdrawn").message == \
        "Changed since the issue date: A newer version (v2) of this work-experience certificate exists."


def test_end_recorded_late(employer, anchors):
    cert = employer.record(start=date(2026, 11, 2), recorded=date(2026, 11, 3),
                           end=date(2026, 11, 6), end_recorded=date(2026, 12, 8))
    v = run(employer, anchors, cert)
    assert v.verdict == "valid_with_notice"
    assert v.headline == ("Recorded afterwards: the end of the employment period was anchored 32 days after it, "
                          "so it rests on the employer's word.")


def test_start_recorded_late_after_joining(employer, anchors):
    v = run(employer, anchors, employer.record(start=date(2026, 11, 2), recorded=date(2026, 12, 8)))
    assert v.headline == ("Recorded afterwards: the start of the employment period was anchored 36 days after it, "
                          "so it rests on the employer's word.")


def test_moving_the_start_earlier_later_is_not_recorded_at_the_time(employer, anchors):
    cert = employer.record(start=date(2026, 11, 10), recorded=date(2026, 11, 12))
    moved = {**cert.latest.data, "startDate": "2026-11-02", "issueDate": "2026-12-08",
             "effectiveFrom": "2026-12-08T10:00:00Z"}
    moved.pop("proof")
    cert.versions.append(tv(CERT_ID, 2, sign_payload(moved, employer.employer), dt(2026, 12, 8, 10)))
    v = run(employer, anchors, cert)
    assert check(v, "recorded_at_time").status.value == "warn"
    assert "start of the employment period was anchored 36 days after it" in check(v, "recorded_at_time").message


def test_end_period_rules(employment, employer):
    first = employer.record(start=date(2026, 11, 10), recorded=date(2026, 11, 12)).latest.data
    with pytest.raises(lifecycle.LifecycleError, match="cannot end before it starts"):
        lifecycle.end_period(employment, first, end=date(2026, 11, 1), issued=date(2026, 12, 1))
    with pytest.raises(lifecycle.LifecycleError, match="on or before the issue date"):
        lifecycle.end_period(employment, first, end=date(2026, 12, 5), issued=date(2026, 12, 1))
    ended = lifecycle.end_period(employment, first, end=date(2026, 12, 5), issued=date(2026, 12, 6))
    assert ended["endDate"] == "2026-12-05" and ended["issueDate"] == "2026-12-06" and ended["event"] == "ended"
    with pytest.raises(lifecycle.LifecycleError, match="already ended"):
        lifecycle.end_period(employment, ended, end=date(2026, 12, 7), issued=date(2026, 12, 7))


def test_activity_never_registered(employer, anchors):
    v = run(employer, anchors, employer.certificate(activity="47.11"))
    assert v.verdict == "invalid"
    assert v.headline == "Employer not registered for 47.11 during the whole employment period."


def test_activity_added_during_the_period(employer, anchors):
    employer.event(AE.SCOPE_EXTENSION, dt(2022, 1, 1, 0), items=["47.11"])
    v = run(employer, anchors, employer.certificate(activity="47.11"))
    assert check(v, "in_scope").status.value == "fail"
    assert check(v, "in_scope").details == ["Scope from 1 Apr 2021 (version 1): 41, 43.21"]
    later = run(employer, anchors, employer.certificate(activity="47.11", start=date(2022, 2, 1)))
    assert check(later, "in_scope").status.value == "pass", later.to_dict()


def test_activity_dropped_during_the_period(employer, anchors):
    employer.event(AE.SCOPE_REDUCTION, dt(2023, 1, 1, 0), items=["43.21"])
    v = run(employer, anchors, employer.certificate(activity="43.21"))
    assert v.headline == "Employer not registered for 43.21 during the whole employment period."
    assert check(v, "in_scope").details == ["Scope from 1 Jan 2023 (version 2): 41"]


def test_suspended_during_the_period(employer, anchors):
    employer.event(AE.SUSPENSION, dt(2022, 5, 1, 0))
    employer.event(AE.REINSTATEMENT, dt(2022, 8, 1, 0))
    v = run(employer, anchors, employer.certificate())
    assert v.verdict == "invalid"
    assert check(v, "valid_on_date").message == \
        "Employer registration was suspended during the employment period (since 1 May 2022)."


def test_company_founded_after_the_start(employment, keys, anchors):
    world = EmployerWorld(employment, keys, valid_from=date(2022, 6, 1))
    v = run(world, anchors, world.certificate())
    assert v.headline == "Employer had no registration in effect at the start of the employment period (1 Apr 2021)."
    assert check(v, "valid_on_date").message == \
        "Employer was not yet registered at the start of the employment period (1 Apr 2021)."


def test_certificate_survives_a_later_closure(employer, anchors):
    cert = employer.certificate()
    employer.event(AE.WITHDRAWAL, dt(2025, 3, 1, 0))
    v = run(employer, anchors, cert)
    assert v.verdict == "valid_with_notice"
    assert v.headline == "Changed since the issue date: Registration withdrawn on 1 Mar 2025."


def test_closed_company_cannot_backdate(employer, anchors):
    employer.event(AE.WITHDRAWAL, dt(2025, 3, 1, 0))
    cert = employer.certificate(end=date(2025, 2, 10), issue=date(2025, 2, 20), registered=dt(2025, 3, 5))
    v = run(employer, anchors, cert)
    assert v.verdict == "invalid"
    assert check(v, "valid_on_date").message == \
        "Work-experience certificate registered after employer withdrawal on 1 Mar 2025."


def test_period_ending_after_the_issue_date(employer, anchors):
    fields = employer.certificate().latest.data
    raw = {k: fields[k] for k in ("certificateNumber", "jobTitle", "activityCode", "startDate", "workingTime",
                                  "issueDate", "employeeHash")}
    raw["endDate"] = "2024-09-30"
    v = run(employer, anchors, employer.certificate(raw=raw))
    assert check(v, "valid_on_date").message == \
        "The employment period ends (30 Sep 2024) after the issue date (1 Jul 2024)."


def test_malformed_period(employer, anchors):
    cert = employer.certificate()
    data = copy.deepcopy(cert.latest.data)
    del data["startDate"]
    v = run(employer, anchors, employer.certificate(raw={k: v for k, v in data.items()
                                                         if k not in ("@context", "type", "domain", "issuer",
                                                                      "authorisation", "status", "event",
                                                                      "effectiveFrom", "proof")}))
    assert v.verdict == "invalid"
    assert v.headline == "The record is malformed: 'startDate'"


# --- authority types ---------------------------------------------------------------------------------

def test_anchor_of_the_wrong_type_is_refused(employer, keys):
    k = keys.get_or_create("arbk")
    wrong = TrustAnchors([TrustAnchor(id="arbk", name="ARBK", domain="employment", keyId=k.key_id,
                                      publicKeyJwk=k.public_jwk, kind="accreditation-body")])
    v = run(employer, wrong, employer.certificate())
    assert check(v, "accredited_issuer").message == \
        "ARBK is pinned as an accreditation body, but the work experience domain needs a business registry."


def test_each_domain_names_its_authority_type(labs, academia, employment):
    kinds = {d.name: d.describe()["authorityKind"] for d in (labs, academia, employment)}
    assert kinds["labs"]["label"] == "Accreditation body"
    assert kinds["academia"]["label"] == "Quality-assurance agency"
    assert kinds["employment"]["label"] == "Business registry"
    assert all(k["confirms"] and k["doesNotConfirm"] for k in kinds.values())

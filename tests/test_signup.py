"""Employers signing themselves up: what is found in the register, who may register it,
and what verifiers are told. The Registry is a fake; every business here is made up."""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.checks import verify
from app.core.signing import verify_payload
from app.core.trust import TrustAnchor, TrustAnchors
from app.registry.client import RegistryClient
from app.services import signup
from app.services.register import Business, RegisterFile
from app.services.signup import MAX_CODES_PER_HOUR, MAX_TRIES, SignupCodes, SignupError

from conftest import dt
from test_employment import EmployerWorld, check, run
from test_register import FILE_DATE, import_arbk, row

WEB = "DEMO-810000003"


def business(**kw):
    return Business(**{"nui": WEB, "name": "X", "status": "Regjistruar", "registered": "2021-06", "closed": None,
                       "activity_code": "6201", "activity": "Programming", **kw})


# --- who may sign up --------------------------------------------------------------------------------------

@pytest.mark.parametrize("kw, words", [
    ({}, None),
    ({"status": "Shuar", "closed": "2023-03-01"}, "as open"), ({"status": "Shuar"}, "as open"),
    ({"status": "Pasiv-09/06/2022"}, "as open"), ({"closed": "2023-03-01"}, "as open"),
    ({"registered": None}, "when this business"), ({"registered": "2021-13"}, "when this business"),
    ({"activity_code": None}, "no main activity"), ({"activity_code": "Other"}, "no main activity"),
    ({"nui": "810999999"}, "no contact details"),     # a real business: nobody can prove it is theirs
])
def test_who_can_sign_up(kw, words):
    why = signup.problem(business(**kw), FILE_DATE, FILE_DATE)
    assert (why is None) if words is None else (words in why)


def test_old_file_is_refused():
    assert signup.problem(business(), FILE_DATE, FILE_DATE + timedelta(days=30)) is None
    assert "31 days old" in signup.problem(business(), FILE_DATE, FILE_DATE + timedelta(days=31))


@pytest.mark.parametrize("registered, expected", [
    ("2021-06", date(2021, 7, 1)), ("2021-12", date(2022, 1, 1)),
    ("2026-12", FILE_DATE),          # registered this month: listed by the date of the file
])
def test_no_day_before_the_business_existed_is_covered(registered, expected):
    assert signup.valid_from(business(registered=registered), FILE_DATE) == expected


# --- codes ------------------------------------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)

    def __call__(self):
        return self.t


def wrong(code):
    return f"{(int(code) + 1) % 10**6:06d}"


def test_code_works_once_and_allows_spaces():
    codes = SignupCodes()
    s, code = codes.create("A")
    assert codes.check(s, f" {code[:3]} {code[3:]} ") == "A"
    codes.finish(s)
    with pytest.raises(SignupError, match="already used"):
        codes.check(s, code)


def test_code_expires():
    clock = Clock()
    codes = SignupCodes(clock)
    s, code = codes.create("A")
    clock.t += timedelta(minutes=9, seconds=59)
    assert codes.check(s, code) == "A"
    clock.t += timedelta(seconds=1)
    with pytest.raises(SignupError, match="expired"):
        codes.check(s, code)


def test_guessing_is_stopped():
    codes = SignupCodes()
    s, code = codes.create("A")
    for _ in range(MAX_TRIES):
        with pytest.raises(SignupError):
            codes.check(s, wrong(code))
    with pytest.raises(SignupError):
        codes.check(s, code)                       # even the right code is too late


def test_a_code_belongs_to_one_session_and_one_business():
    codes = SignupCodes()
    a, code_a = codes.create("A")
    b, code_b = codes.create("B")
    assert codes.check(b, code_b) == "B"
    if code_a != code_b:
        with pytest.raises(SignupError):
            codes.check(b, code_a)
    assert codes.check(a, code_a) == "A"


def test_a_new_code_replaces_the_old_one_and_requests_are_limited():
    clock = Clock()
    codes = SignupCodes(clock)
    s, code = codes.create("A")
    for _ in range(MAX_CODES_PER_HOUR - 1):
        codes.create("A")
    with pytest.raises(SignupError):
        codes.check(s, code)
    with pytest.raises(SignupError, match="Too many codes"):
        codes.create("A")
    codes.create("B")                              # other businesses are not affected
    clock.t += timedelta(hours=1, seconds=1)
    codes.create("A")


# --- the search -------------------------------------------------------------------------------------------

def test_search_by_number_or_name(tmp_path):
    rows = [row("810000010"), row("810000011"), {**row("810000012"), "Emri i biznesit": "Ndërtimi Çelik 100%_ SH.P.K."}]
    (tmp_path / "b.json").write_text(json.dumps(rows), encoding="utf-8-sig")
    import_arbk.build(tmp_path / "b.json", tmp_path / "a.sqlite", FILE_DATE)
    register = RegisterFile(tmp_path / "a.sqlite")
    found = lambda text: [b.nui for b in register.search(text, 8)]  # noqa: E731
    assert found("810000011") == ["810000011"]
    assert found("ndertimi celik") == ["810000012"]           # accents and case don't matter
    assert found("100%_") == ["810000012"] and found("%%%") == []   # no wildcards
    assert found("' OR 1=1 --") == []
    assert len(register.search("test", 1)) == 1


# --- the API, end to end -------------------------------------------------------------------------------------

@pytest.fixture
def api(tmp_path, monkeypatch):
    """The real app with a fake Registry. `api.down` makes the Registry refuse writes."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    from app.main import app
    store: dict[str, list] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            tar = request.url.path.split("/")[-1]
            return httpx.Response(200, json=store[tar][-1]) if tar in store else httpx.Response(404)
        if client.down:
            return httpx.Response(500, text="down")
        tar = f"urn:tar:eip155.31337:0x{len(store) + 1:040x}" if request.method == "POST" else request.url.path.split("/")[-1]
        versions = store.setdefault(tar, [])
        versions.append({"id": tar, "receipt": "r", "data": json.loads(request.content), "version": len(versions) + 1,
                         "checksum": "0x" + hashlib.sha256(request.content).hexdigest()})
        return httpx.Response(201, json=versions[-1])

    with TestClient(app) as client:
        client.down, client.records = False, store
        app.state.ctx.registry = RegistryClient("http://registry", transport=httpx.MockTransport(handler))
        yield client
    get_settings.cache_clear()


def send(api, number=WEB):
    return api.post("/api/portal/employers/code", json={"number": number})


def join(api, number=WEB):
    r = send(api, number).json()
    return api.post("/api/portal/employers", json={"session": r["session"], "code": r["demoCode"]})


def find(api, q):
    return api.get("/api/portal/employers/search", params={"q": q}).json()["businesses"]


def test_sign_up_registers_what_the_register_says(api):
    r = join(api)
    assert r.status_code == 201, r.text
    data, ctx = r.json()["data"], api.app.state.ctx
    assert r.json()["issuerId"] == data["subject"]["id"] == f"biz-{WEB}"
    assert data["scope"] == ["62.01"] and data["validFrom"] == "2021-07-01" and data["reference"] == WEB
    assert data["basis"].startswith("Made-up demo register")
    # Signed by ScopeCheck, never as ARBK.
    assert data["authority"] == {"id": "scopecheck", "name": "ScopeCheck"}
    anchor = {a.id: a for a in ctx.anchors.all()}
    assert verify_payload(data, anchor["scopecheck"].publicKeyJwk)
    assert {a.id for a in ctx.anchors.all() if a.domain == "employment"} == {"scopecheck"}
    assert [b["issuerId"] for b in find(api, WEB)] == [f"biz-{WEB}"]
    cert = api.post("/api/issuer/employment/credentials", json={
        "issuerId": f"biz-{WEB}", "authorisationTarId": r.json()["tarId"], "fields": {
            "certificateNumber": "DW-1", "employeeName": "Demo Person", "jobTitle": "Developer", "activityCode": "62.01",
            "startDate": "2024-01-01", "workingTime": "Full-time", "issueDate": date.today().isoformat()}})
    assert cert.status_code == 201, cert.text


def test_a_business_signs_up_once(api):
    assert join(api).status_code == 201
    assert "already on ScopeCheck" in send(api).json()["detail"]


def test_double_click_registers_once(api):
    s = send(api).json()
    body = {"session": s["session"], "code": s["demoCode"]}

    async def twice():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c:
            return await asyncio.gather(*(c.post("/api/portal/employers", json=body) for _ in range(2)))
    results = api.portal.call(twice)
    assert sorted(r.status_code for r in results) == [201, 400]
    assert len(api.app.state.ctx.store.list_records(kind="authorisation")) == 1


def test_wrong_code_registers_nothing(api):
    s = send(api).json()
    r = api.post("/api/portal/employers", json={"session": s["session"], "code": wrong(s["demoCode"])})
    assert r.status_code == 400 and "Tries left: 4" in r.json()["detail"]
    assert api.post("/api/portal/employers", json={"session": "made-up", "code": "123456"}).status_code == 400
    assert api.app.state.ctx.store.list_records(kind="authorisation") == []


def test_a_failed_registration_can_be_retried_with_the_same_code(api):
    s = send(api).json()
    body = {"session": s["session"], "code": s["demoCode"]}
    api.down = True
    assert api.post("/api/portal/employers", json=body).status_code == 502
    api.down = False
    assert api.post("/api/portal/employers", json=body).status_code == 201


def test_closed_unknown_and_real_businesses_get_no_code(api, tmp_path):
    (tmp_path / "b.json").write_text(json.dumps([row("810000010")]), encoding="utf-8-sig")
    import_arbk.build(tmp_path / "b.json", tmp_path / "data/arbk.sqlite", date.today())
    for number, words in (("DEMO-810000002", "as open"), ("DEMO-404", "No business"), ("810000099", "No business"),
                          ("810000010", "no contact details")):
        r = send(api, number)
        assert r.status_code == 400 and words in r.json()["detail"], (number, r.text)
    real = find(api, "810000010")[0]
    assert real["demo"] is False and "no contact details" in real["problem"]


def test_search_without_the_file_and_with_short_text(api):
    r = api.get("/api/portal/employers/search", params={"q": "demo"}).json()
    assert r["file"] is False and len(r["businesses"]) == 3
    assert api.get("/api/portal/employers/search", params={"q": "ab"}).status_code == 422
    assert api.get("/api/portal/employers/search", params={"q": "   a"}).status_code == 400


def grant(api, **kw):
    return api.post("/api/issuer/employment/authorisations", json={
        "subjectId": "x", "subjectName": "X", "scope": ["62.01"], "validFrom": "2021-01-01", "validTo": "2099-12-31",
        "reference": WEB, "basis": "b", **kw})


def test_the_code_cannot_be_skipped(api):
    assert grant(api, authorityId="scopecheck").status_code == 400
    assert grant(api).status_code == 400                     # no authority named: would default to ScopeCheck
    assert grant(api, authorityId="").status_code == 400
    assert api.app.state.ctx.store.list_records(kind="authorisation") == []


def test_an_untrusted_body_cannot_block_a_business(api):
    assert grant(api, authorityId="fake", authorityName="Fake").status_code == 201
    assert join(api).status_code == 201


def test_arbk_is_not_an_authority(api):
    """No registry takes part, so someone using its name is just another untrusted body."""
    o = api.get("/api/portal/overview").json()
    assert [a["id"] for a in o["authorities"]] == ["dak", "kaa", "scopecheck"]
    d = next(d for d in o["domains"] if d["name"] == "employment")
    assert d["authority"] == d["signupAuthority"] == "scopecheck"
    assert [k["id"] for k in d["authorityKinds"]] == ["public-register-check"] == [d["authorityKind"]["id"]]
    assert grant(api, authorityId="arbk", authorityName="ARBK").status_code == 201
    assert {a["id"]: a["trusted"] for a in api.get("/api/portal/overview").json()["authorities"]}["arbk"] is False


def test_activity_and_dates_cannot_be_added_by_hand(api):
    tar = join(api).json()["tarId"]
    url = f"/api/issuer/authorisations/{tar}"
    assert api.post(f"{url}/extend-scope", json={"items": ["41.20"]}).status_code == 400
    assert api.post(f"{url}/renew", json={"validTo": "2100-12-31", "scope": ["41.20"]}).status_code == 400
    assert api.post(f"{url}/suspend", json={}).status_code == 200
    assert api.post(f"{url}/reinstate", json={}).status_code == 200
    assert api.post(f"{url}/withdraw", json={}).status_code == 200
    assert "already on ScopeCheck" in send(api).json()["detail"]   # signing up again can't undo a withdrawal


# --- what verifiers see ---------------------------------------------------------------------------------------

SIGNED_UP = {"authority": ("scopecheck", "ScopeCheck")}


def test_verifiers_are_told_who_checked(employment, keys, anchors):
    w = EmployerWorld(employment, keys, **SIGNED_UP)
    v = run(w, anchors, w.certificate())
    c = check(v, "accredited_issuer")
    assert c.status.value == "pass" and "Authority type: Public register check" in c.details
    assert c.message == "Prishtina Builders LLC is listed in the business register, as checked by ScopeCheck (810123456)."


def test_only_scopecheck_is_trusted_by_default(self_registration, keys, only_scopecheck):
    w = EmployerWorld(self_registration, keys, **SIGNED_UP)
    assert run(w, only_scopecheck, w.certificate()).verdict != "invalid"
    w = EmployerWorld(self_registration, keys)               # signed by a registry nobody pinned
    c = check(run(w, only_scopecheck, w.certificate()), "accredited_issuer")
    assert (c.status.value, c.message) == ("fail", "Registration not issued by the trusted authority ScopeCheck.")


def test_records_signed_by_arbk_are_unchanged(employment, keys, anchors):
    w = EmployerWorld(employment, keys)
    c = check(run(w, anchors, w.certificate()), "accredited_issuer")
    assert c.message == "Prishtina Builders LLC is registered with ARBK (810123456)."


@pytest.mark.parametrize("kw", [
    {**SIGNED_UP, "key": "rogue"}, {**SIGNED_UP, "key": "arbk"}, {"key": "scopecheck"}, {"authority": ("fake", "Fake")},
])
def test_neither_authority_can_be_impersonated(employment, keys, anchors, kw):
    w = EmployerWorld(employment, keys, **kw)
    assert check(run(w, anchors, w.certificate()), "accredited_issuer").status.value == "fail"


def test_an_authority_cannot_change_between_versions(employment, keys, anchors):
    from app.core import lifecycle
    from app.core.signing import sign_payload
    from conftest import AUTH_ID, tv
    w = EmployerWorld(employment, keys, **SIGNED_UP)
    nxt = lifecycle.transition_authorisation(employment, w.versions[0].data, "scope_extension", items=["47.11"],
                                             effective_from=dt(2021, 1, 1))
    nxt["authority"] = {"id": "arbk", "name": "ARBK"}
    w.versions.append(tv(AUTH_ID, 2, sign_payload(nxt, keys.get_or_create("arbk")), dt(2026, 11, 2)))
    assert check(run(w, anchors, w.certificate()), "accredited_issuer").status.value == "fail"


def test_scopecheck_cannot_accredit_labs(world, keys, anchors):
    """Its type of check is accepted for employers only, even if someone pins it for labs."""
    k = keys.get_or_create("scopecheck")
    wrong_pin = TrustAnchors([TrustAnchor("scopecheck", "ScopeCheck", "labs", k.key_id, k.public_jwk,
                                          kind="public-register-check")])
    from app.core.checks import VerificationBundle
    v = verify(VerificationBundle(*world.histories(world.certificate())), world.domain, wrong_pin, now=dt(2026, 12, 9))
    assert "needs an accreditation body" in check(v, "accredited_issuer").message

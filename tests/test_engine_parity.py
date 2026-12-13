"""The verify page re-runs the six checks in the browser (frontend/src/lib/engine.js).
Both implementations must reach the same verdict with the same messages."""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app.core import lifecycle
from app.core.checks import VerificationBundle, verify
from app.core.models import AuthorisationEvent as AE
from app.core.signing import sign_payload
from app.core.versions import TarHistory

from conftest import AUTH_ID, CERT_ID, dt, tv
from test_checks import _diploma, _diploma_world
from test_employment import EmployerWorld

ENGINE = Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "engine.js"
NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _case(name, bundle, domain):
    return name, bundle, domain


def employment_cases(employment, keys):
    cases = []

    def add(name, world, cert):
        cases.append(_case(name, world.bundle(cert), employment))

    w = EmployerWorld(employment, keys)
    add("work pass", w, w.certificate())
    add("work still employed", w, w.certificate(end=None))
    add("work activity group", w, w.certificate(activity="F 41.20 Construction of buildings"))
    add("work unregistered activity", w, w.certificate(activity="47.11"))
    w.event(AE.SCOPE_EXTENSION, dt(2022, 1, 1, 0), items=["47.11"])
    add("work activity added mid-period", w, w.certificate(activity="47.11"))
    add("work activity added before", w, w.certificate(activity="47.11", start=date(2022, 2, 1)))

    w = EmployerWorld(employment, keys)
    w.event(AE.SCOPE_REDUCTION, dt(2023, 1, 1, 0), items=["43.21"])
    add("work activity dropped", w, w.certificate(activity="43.21"))

    w = EmployerWorld(employment, keys)
    w.event(AE.SUSPENSION, dt(2022, 5, 1, 0))
    w.event(AE.REINSTATEMENT, dt(2022, 8, 1, 0))
    add("work suspended mid-period", w, w.certificate())

    w = EmployerWorld(employment, keys, valid_from=date(2022, 6, 1))
    add("work founded after start", w, w.certificate())

    w = EmployerWorld(employment, keys)
    before = w.certificate()
    w.event(AE.WITHDRAWAL, dt(2025, 3, 1, 0))
    add("work closed later (notice)", w, before)
    add("work backdated after closure", w, w.certificate(end=date(2025, 2, 10), issue=date(2025, 2, 20),
                                                         registered=dt(2025, 3, 5)))
    raw = {k: v for k, v in before.latest.data.items()
           if k in ("certificateNumber", "jobTitle", "activityCode", "startDate", "workingTime", "issueDate",
                    "employeeHash")}
    add("work ends after issue", w, w.certificate(raw={**raw, "endDate": "2024-09-30"}))
    add("work ends before start", w, w.certificate(raw={**raw, "endDate": "2020-09-30"}))

    w = EmployerWorld(employment, keys)
    add("work recorded at start", w, w.record(start=date(2026, 11, 10), recorded=date(2026, 11, 12)))
    add("work start and end recorded", w, w.record(start=date(2026, 11, 10), recorded=date(2026, 11, 12),
                                                   end=date(2026, 12, 5), end_recorded=date(2026, 12, 6)))
    add("work end recorded late", w, w.record(start=date(2026, 11, 2), recorded=date(2026, 11, 3),
                                              end=date(2026, 11, 6), end_recorded=date(2026, 12, 8)))
    add("work start recorded late", w, w.record(start=date(2026, 11, 2), recorded=date(2026, 12, 8)))

    for name, kw in (("signed up", {"authority": ("scopecheck", "ScopeCheck")}),
                     ("signed up, forged key", {"authority": ("scopecheck", "ScopeCheck"), "key": "rogue"}),
                     ("scopecheck key claiming ARBK", {"authority": ("arbk", "ARBK"), "key": "scopecheck"}),
                     ("arbk key claiming ScopeCheck", {"authority": ("scopecheck", "ScopeCheck"), "key": "arbk"}),
                     ("unknown body", {"authority": ("fake", "Fake registry")})):
        w = EmployerWorld(employment, keys, **kw)
        add(f"work {name}", w, w.certificate())
    return cases


def build_cases(world, keys, academia):
    cases = []

    def lab(name, cert, **kw):
        cred, auth, qual = world.histories(cert)
        cases.append(_case(name, VerificationBundle(cred, auth, qual, **kw), world.domain))

    lab("pass", world.certificate())
    lab("wrong scope", world.certificate(standard="EN 14342"))
    lab("national prefix and edition", world.certificate(standard="BS EN 12390-3:2019"))
    lab("other edition", world.certificate(standard="EN 12390-3:2009"))
    lab("technician not authorised", world.certificate(standard="EN 1097-6"))
    lab("too late", world.certificate(test_date=date(2026, 10, 1), registered_at=dt(2026, 11, 15)))
    lab("before test date", world.certificate(test_date=date(2026, 11, 20), registered_at=dt(2026, 11, 10)))
    lab("before accreditation", world.certificate(test_date=date(2024, 12, 1), registered_at=dt(2024, 12, 2)))
    lab("qr hash", world.certificate(), hash_hint="deadbeef")
    lab("missing version", world.certificate(), claims_version=4)

    cert = world.certificate()
    tampered = copy.deepcopy(cert[0].data)
    tampered["result"] = "Compressive strength 39.2 MPa"
    lab("tampered", cert, presented=tampered)
    lab("presented original", world.certificate(), presented=world.certificate()[0].data)

    lab("other key", world.certificate(key=keys.get_or_create("someone-else")))
    lab("other issuer", world.certificate(issuer_id="lab-other"))

    revoked_cert = world.certificate()
    revoked = lifecycle.revoke_credential(revoked_cert[0].data, reason="sample mix-up", effective_from=dt(2026, 12, 2))
    revoked_cert.append(tv(CERT_ID, 2, sign_payload(revoked, world.lab), dt(2026, 12, 2)))
    lab("revoked", revoked_cert)
    lab("old version presented", revoked_cert, claims_version=1)

    # lifecycle changes, then certificates around them
    early = world.certificate(test_date=date(2026, 11, 20), registered_at=dt(2026, 11, 22))
    world.auth_event(AE.SCOPE_REDUCTION, dt(2026, 11, 25, 0), items=["EN 933-1"])
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0))
    world.qual_event("revocation", dt(2026, 12, 3, 0))
    lab("suspended later (notice)", early)
    lab("backdated", world.certificate(test_date=date(2026, 11, 25), registered_at=dt(2026, 12, 3)))
    lab("after scope reduction", world.certificate(standard="EN 933-1", test_date=date(2026, 11, 20),
                                                   registered_at=dt(2026, 11, 27)))
    lab("test during suspension", world.certificate(test_date=date(2026, 12, 2), registered_at=dt(2026, 12, 2, 18)))

    forged = sign_payload(world.auth_versions[0].data, keys.get_or_create("rogue"))
    world.auth_versions = [tv(AUTH_ID, 1, forged, dt(2025, 1, 27, 9))]
    lab("self-accredited", world.certificate())

    malformed = world.certificate()
    del malformed[0].data["testDate"]
    lab("malformed", malformed)

    uni, auth = _diploma_world(academia, keys, valid_to=date(2028, 9, 30))
    cases.append(_case("diploma", VerificationBundle(_diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28)), auth), academia))
    uni, auth = _diploma_world(academia, keys, valid_to=date(2025, 9, 30))
    cases.append(_case("diploma lapsed", VerificationBundle(_diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28)), auth), academia))
    uni, auth = _diploma_world(academia, keys, valid_to=date(2026, 12, 1))
    cases.append(_case("diploma expired after", VerificationBundle(_diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28)), auth), academia))
    uni, auth = _diploma_world(academia, keys, valid_to=date(2028, 9, 30))
    cases.append(_case("diploma other programme", VerificationBundle(
        _diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28), programme="UBT-CSE-MSC"), auth), academia))
    return cases


def _history(h: TarHistory | None):
    return h.to_dict() if h else None


def test_browser_engine_matches_python(world, keys, academia, employment, anchors):
    _compare(build_cases(world, keys, academia) + employment_cases(employment, keys), anchors)


def test_engines_match_when_no_registry_takes_part(world, keys, academia, self_registration, only_scopecheck):
    _compare(build_cases(world, keys, academia) + employment_cases(self_registration, keys), only_scopecheck)


def _compare(cases, anchors):
    payload = []
    expected = {}
    for name, bundle, domain in cases:
        expected[name] = verify(bundle, domain, anchors, now=NOW).to_dict()
        payload.append({
            "name": name,
            "input": {
                "domain": domain.describe(),
                "credential": _history(bundle.credential),
                "authorisation": _history(bundle.authorisation),
                "qualification": _history(bundle.qualification),
                "claimsVersion": bundle.claims_version,
                "presented": bundle.presented,
                "hashHint": bundle.hash_hint,
            },
        })
    script = (
        f"import {{ verify }} from {json.dumps(ENGINE.as_uri())};\n"
        "let raw = ''; process.stdin.on('data', (c) => raw += c);\n"
        "process.stdin.on('end', async () => {\n"
        "  const { cases, anchors, now } = JSON.parse(raw); const out = {};\n"
        "  for (const c of cases) { const v = await verify(c.input, anchors, now);\n"
        "    out[c.name] = { verdict: v.verdict, headline: v.headline,\n"
        "      checks: v.checks.map((x) => ({ id: x.id, status: x.status, message: x.message, label: x.label })) }; }\n"
        "  process.stdout.write(JSON.stringify(out)); });\n"
    )
    stdin = json.dumps({"cases": payload, "anchors": anchors.to_json()["anchors"],
                        "now": int(NOW.timestamp() * 1000)}, ensure_ascii=True)
    proc = subprocess.run(["node", "--input-type=module", "-e", script], input=stdin, capture_output=True,
                          text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    js = json.loads(proc.stdout)

    mismatches = []
    for name, py in expected.items():
        got = js[name]
        if py["verdict"] != got["verdict"] or py["headline"] != got["headline"]:
            mismatches.append(f"{name}: python={py['verdict']} '{py['headline']}' js={got['verdict']} '{got['headline']}'")
        for pc, jc in zip(py["checks"], got["checks"]):
            if (pc["id"], pc["status"], pc["message"], pc["label"]) != (jc["id"], jc["status"], jc["message"], jc["label"]):
                mismatches.append(f"{name}/{pc['id']}: python=({pc['status']}) {pc['message']} | "
                                  f"js=({jc['status']}) {jc['message']}")
    assert not mismatches, "\n".join(mismatches)
    # the scenarios really cover every outcome
    assert {v["verdict"] for v in expected.values()} == {"valid", "valid_with_notice", "invalid"}

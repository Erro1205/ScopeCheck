"""The demo: one pass and four failures in the lab domain, then the same checks
in academia. Run after seed_demo.py:

    docker compose exec app python scripts/demo_scenarios.py

Each scenario prints the verdict and the six check results, and the script
exits non-zero if any verdict differs from what the scenario expects.

Note: scenario 4 suspends the demo lab (a new on-chain version). Running the
script again first reinstates the lab, so the history keeps growing; use
`make reset && make up && make seed` for a clean chain.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import httpx

BASE = os.environ.get("SCOPECHECK_URL", "http://localhost:8000").rstrip("/")
DEMO_FILE = Path(os.environ.get("DATA_DIR", "data")) / "demo.json"
TODAY = date.today()
ICON = {"pass": "PASS", "warn": "NOTE", "fail": "FAIL", "na": " n/a"}
failures: list[str] = []


def call(client: httpx.Client, method: str, path: str, body: dict | None = None) -> dict:
    resp = client.request(method, BASE + path, json=body)
    if resp.status_code >= 400:
        sys.exit(f"{method} {path} -> {resp.status_code}: {resp.text}")
    return resp.json()


def show(title: str, verdict: dict, expect: str, expect_check: str | None = None) -> None:
    print(f"\n=== {title}")
    print(f"    verdict: {verdict['verdict'].upper()} – {verdict['headline']}")
    for c in verdict["checks"]:
        print(f"    [{ICON[c['status']]}] {c['label']:<18} {c['message']}")
    ok = verdict["verdict"] == expect
    if expect_check:
        ok = ok and any(c["id"] == expect_check and c["status"] in ("fail", "warn") for c in verdict["checks"])
    print(f"    expected {expect}{' via ' + expect_check if expect_check else ''}: {'OK' if ok else 'MISMATCH'}")
    if not ok:
        failures.append(title)


def verify(client: httpx.Client, tar_id: str) -> dict:
    return call(client, "GET", f"/api/public/verify/{tar_id}")


def certificate(client, demo, *, number, standard, test_date, result="Mean compressive strength 36.9 MPa"):
    return call(client, "POST", "/api/issuer/labs/credentials", {
        "issuerId": "lab-ubt-cml", "authorisationTarId": demo["labs"]["accreditation"],
        "signerTarId": demo["labs"]["technician"],
        "fields": {"certificateNumber": number, "testStandard": standard, "testDate": test_date.isoformat(),
                   "sample": "Demo sample", "result": result},
    })


def main() -> None:
    if not DEMO_FILE.exists():
        sys.exit(f"{DEMO_FILE} not found: run scripts/seed_demo.py first.")
    demo = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    acc = demo["labs"]["accreditation"]

    with httpx.Client(timeout=300) as client:
        versions = call(client, "GET", f"/api/public/tar/{acc}")["versions"]
        rerun = len(versions) > 1
        if versions[-1]["data"]["status"] == "suspended":
            print("(Lab is suspended from a previous run: reinstating it first.)")
            call(client, "POST", f"/api/issuer/authorisations/{acc}/reinstate", {"note": "demo re-run"})

        # 1. Pass. On a re-run the earlier suspension postdates the seeded test date, so the
        # certificate is still historically valid but now correctly carries a notice.
        if rerun:
            print("(Re-run: the lab's earlier suspension came after this test date, so expect a notice.)")
        show("1. Valid certificate", verify(client, demo["labs"]["certificate"]),
             "valid_with_notice" if rerun else "valid")

        # 2. Wrong scope
        print("\n... issuing a certificate for EN 14342 (not in the lab's scope)")
        wrong = certificate(client, demo, number=f"UBT-CML-{TODAY.year}-0050", standard="EN 14342:2013",
                            test_date=TODAY - timedelta(days=2))
        show("2. Wrong scope", verify(client, wrong["tarId"]), "invalid", "in_scope")

        # 3. Tampered: change one character of the result and present the document
        original = call(client, "GET", f"/api/public/tar/{demo['labs']['certificate']}")["versions"][-1]["data"]
        tampered = copy.deepcopy(original)
        tampered["result"] = tampered["result"].replace("38.2", "39.2")
        show("3. Tampered document (38.2 -> 39.2 MPa)",
             call(client, "POST", "/api/public/verify", {"tarId": demo["labs"]["certificate"], "document": tampered}),
             "invalid", "authentic")

        # 4. Suspension: earlier certificates stay historically valid, with a notice
        print("\n... DAK suspends the lab, effective now")
        call(client, "POST", f"/api/issuer/authorisations/{acc}/suspend",
             {"note": "Demo: surveillance found an open major nonconformity"})
        show("4. Certificate tested before the suspension", verify(client, demo["labs"]["certificate"]),
             "valid_with_notice", "not_withdrawn")

        # 5. Backdated: suspended lab registers a certificate with an earlier test date
        print("\n... the suspended lab registers a certificate dated 3 days ago")
        back = certificate(client, demo, number=f"UBT-CML-{TODAY.year}-0051", standard="EN 12390-3:2019",
                           test_date=TODAY - timedelta(days=3))
        show("5. Backdated certificate", verify(client, back["tarId"]), "invalid", "valid_on_date")

        # 6. Self-registered accreditation: same name, not DAK's key
        print("\n... someone registers their own 'DAK' accreditation and a certificate under it")
        fake = call(client, "POST", "/api/issuer/labs/authorisations", {
            "authorityId": "rogue-issuer", "authorityName": "DAK – Kosovo Accreditation Directorate",
            "subjectId": "lab-fake", "subjectName": "Fake Testing Lab", "reference": "LT-999",
            "scope": ["EN 12390-3:2019"], "validFrom": "2025-01-01", "validTo": "2029-01-01"})
        fake_tq = call(client, "POST", "/api/issuer/labs/qualifications", {
            "issuerId": "lab-fake", "authorisationTarId": fake["tarId"], "holderName": "Nobody",
            "methods": ["EN 12390-3"], "effectiveFrom": "2025-01-01T00:00:00Z"})
        fake_cert = call(client, "POST", "/api/issuer/labs/credentials", {
            "issuerId": "lab-fake", "authorisationTarId": fake["tarId"], "signerTarId": fake_tq["tarId"],
            "fields": {"certificateNumber": "FAKE-1", "testStandard": "EN 12390-3:2019",
                       "testDate": (TODAY - timedelta(days=1)).isoformat(), "sample": "x", "result": "40 MPa"}})
        show("6. Self-registered accreditation", verify(client, fake_cert["tarId"]), "invalid", "accredited_issuer")

        # 7. Second domain: same verify engine
        show("7a. Diploma, programme accredited on the award date", verify(client, demo["academia"]["diploma"]), "valid")
        print("\n... UBT issues a diploma under the programme accreditation that lapsed on 30 Sep 2025")
        late = call(client, "POST", "/api/issuer/academia/credentials", {
            "issuerId": "ubt", "authorisationTarId": demo["academia"]["lapsedAccreditation"],
            "fields": {"diplomaNumber": f"UBT-D-{TODAY.year}-0999", "programmeId": "UBT-MECH-BSC",
                       "programmeName": "Mechatronics", "degree": "Bachelor of Science",
                       "awardDate": (TODAY - timedelta(days=5)).isoformat(), "graduateName": "Demo Graduate 2"}})
        show("7b. Diploma after the programme accreditation lapsed", verify(client, late["tarId"]),
             "invalid", "valid_on_date")

    print("\nVerify pages:")
    print(f"  certificate: {demo['labs']['certificateVerifyUrl']}")
    print(f"  diploma:     {demo['academia']['diplomaVerifyUrl']}")
    if failures:
        sys.exit(f"\n{len(failures)} scenario(s) did not match: {', '.join(failures)}")
    print("\nAll scenarios matched.")


if __name__ == "__main__":
    main()

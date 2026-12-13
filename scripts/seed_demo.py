"""Create the demo data for the three domains through the app's issuer API.

    docker compose exec app python scripts/seed_demo.py          # inside Docker
    SCOPECHECK_URL=http://localhost:8000 python scripts/seed_demo.py

Labs:     DAK accredits the UBT construction-materials lab (demo) for six EN
          standards; the lab qualifies a technician and issues a test certificate.
Academia: KAA accredits two UBT study programmes (one current, one lapsed in
          Sep 2025); UBT issues a diploma under the current one.
Employment: a demo restaurant registers itself with a one-time code; it issues
          a work-experience certificate. No business registry takes part.

Already seeded? Domains missing from demo.json are added; the rest is kept.

Writes the TAR ids to DATA_DIR/demo.json for demo_scenarios.py. Every write
waits for the Registry's single-worker queue, so this takes a minute or two.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

BASE = os.environ.get("SCOPECHECK_URL", "http://localhost:8000").rstrip("/")
DEMO_FILE = Path(os.environ.get("DATA_DIR", "data")) / "demo.json"
TODAY = date.today()
EMPLOYER = "DEMO-810000004"   # Rugova Kitchen LLC (demo)


def call(client: httpx.Client, method: str, path: str, body: dict | None = None) -> dict:
    resp = client.request(method, BASE + path, json=body)
    if resp.status_code >= 400:
        sys.exit(f"{method} {path} -> {resp.status_code}: {resp.text}")
    return resp.json()


def wait_until_ready(client: httpx.Client, seconds: int = 180) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            health = client.get(BASE + "/api/health").json()
            if health.get("registry") and health.get("chain"):
                return
            print(f"  waiting: registry={health.get('registry')} chain={health.get('chain')}")
        except httpx.HTTPError as exc:
            print(f"  waiting for the app: {exc.__class__.__name__}")
        time.sleep(3)
    sys.exit("The Registry or the chain is not ready. Check: docker compose ps / docker compose logs registry-api")


def step(text: str) -> None:
    print(f"- {text}", flush=True)


def main() -> None:
    force = "--force" in sys.argv
    out: dict = {}
    if DEMO_FILE.exists() and not force:
        out = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    todo = [d for d in ("labs", "academia", "employment") if d not in out]
    live = "employment" in todo or "liveRecordVerifyUrl" not in out.get("employment", {})
    if not todo and not live:
        print(f"Already seeded ({DEMO_FILE}). Use --force to create another set.")
        print(DEMO_FILE.read_text(encoding="utf-8"))
        return

    with httpx.Client(timeout=300) as client:
        wait_until_ready(client)
        for name in todo:
            out[name] = {}
            {"labs": seed_labs, "academia": seed_academia, "employment": seed_employment}[name](client, out[name])
        if live:
            seed_live_record(client, out["employment"])

    DEMO_FILE.parent.mkdir(parents=True, exist_ok=True)
    DEMO_FILE.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSeeded {', '.join(todo + (['a job recorded at its start'] if live else []))}. TAR ids saved to {DEMO_FILE}")
    for name, key in (("labs", "certificateVerifyUrl"), ("academia", "diplomaVerifyUrl"),
                      ("employment", "certificateVerifyUrl")):
        if name in todo:
            print(f"{name:<11} {out[name][key]}")
    if live:
        print(f"{'recorded':<11} {out['employment']['liveRecordVerifyUrl']}")


def seed_labs(client: httpx.Client, out: dict) -> None:
    step("Registering TAR Profiles (root, Accreditation, TechnicianQualification, TestCertificate)")
    out["profiles"] = call(client, "POST", "/api/issuer/labs/profiles")

    step("DAK accredits the UBT construction-materials lab (demo) under ISO/IEC 17025")
    acc = call(client, "POST", "/api/issuer/labs/authorisations", {
        "subjectId": "lab-ubt-cml",
        "subjectName": "UBT Construction Materials Laboratory (demo)",
        "reference": "DAK-DEMO-LT-001",
        "basis": "ISO/IEC 17025:2017",
        "scope": ["EN 12390-3:2019", "EN 12390-7:2019", "EN 12350-2:2019",
                  "EN 933-1:2012", "EN 1097-6:2013", "EN 206:2013+A2:2021"],
        "validFrom": "2025-01-27",
        "validTo": "2029-01-26",
    })
    out["accreditation"] = acc["tarId"]

    step("The lab qualifies a technician (only a salted hash of the name goes on-chain)")
    tq = call(client, "POST", "/api/issuer/labs/qualifications", {
        "issuerId": "lab-ubt-cml",
        "authorisationTarId": acc["tarId"],
        "holderName": "Demo Technician",
        "qualificationId": "TQ-DEMO-01",
        "methods": ["EN 12390-3", "EN 12390-7", "EN 12350-2", "EN 933-1"],
        "effectiveFrom": "2025-02-01T00:00:00Z",
    })
    out["technician"] = tq["tarId"]

    step("The lab issues a test certificate (EN 12390-3, tested 6 days ago)")
    cert = call(client, "POST", "/api/issuer/labs/credentials", {
        "issuerId": "lab-ubt-cml",
        "authorisationTarId": acc["tarId"],
        "signerTarId": tq["tarId"],
        "fields": {
            "certificateNumber": f"UBT-CML-{TODAY.year}-0042",
            "testStandard": "SK EN 12390-3:2019",
            "testDate": (TODAY - timedelta(days=6)).isoformat(),
            "sample": "Concrete cubes 150 mm, class C30/37, 28 days",
            "result": "Mean compressive strength 38.2 MPa",
            "conformity": "Conforms to C30/37",
            "client": "Demo Construction LLC",
        },
    })
    out["certificate"] = cert["tarId"]
    out["certificateVerifyUrl"] = cert["verifyUrl"]


def seed_academia(client: httpx.Client, out: dict) -> None:
    step("Registering TAR Profiles (ProgrammeAccreditation, Diploma)")
    out["profiles"] = call(client, "POST", "/api/issuer/academia/profiles")

    step("KAA accredits UBT's Computer Science and Engineering BSc (valid to 2028)")
    prog = call(client, "POST", "/api/issuer/academia/authorisations", {
        "subjectId": "ubt", "subjectName": "UBT – Higher Education Institution (demo)",
        "reference": "KAA-DEMO-2023-07", "basis": "KAA programme accreditation",
        "scope": ["UBT-CSE-BSC", "UBT-ARCH-BSC"],
        "validFrom": "2023-10-01", "validTo": "2028-09-30",
    })
    out["accreditation"] = prog["tarId"]

    step("KAA's earlier accreditation of the Mechatronics BSc, which lapsed on 30 Sep 2025")
    lapsed = call(client, "POST", "/api/issuer/academia/authorisations", {
        "subjectId": "ubt", "subjectName": "UBT – Higher Education Institution (demo)",
        "reference": "KAA-DEMO-2020-03", "basis": "KAA programme accreditation",
        "scope": ["UBT-MECH-BSC"],
        "validFrom": "2020-10-01", "validTo": "2025-09-30",
    })
    out["lapsedAccreditation"] = lapsed["tarId"]

    step("UBT issues a diploma (award date 10 days ago)")
    dip = call(client, "POST", "/api/issuer/academia/credentials", {
        "issuerId": "ubt",
        "authorisationTarId": prog["tarId"],
        "fields": {
            "diplomaNumber": f"UBT-D-{TODAY.year}-0117",
            "programmeId": "UBT-CSE-BSC",
            "programmeName": "Computer Science and Engineering",
            "degree": "Bachelor of Science",
            "awardDate": (TODAY - timedelta(days=10)).isoformat(),
            "graduateName": "Demo Graduate",
        },
    })
    out["diploma"] = dip["tarId"]
    out["diplomaVerifyUrl"] = dip["verifyUrl"]



def seed_employment(client: httpx.Client, out: dict) -> None:
    step("Registering TAR Profiles (BusinessRegistration, WorkExperienceCertificate)")
    out["profiles"] = call(client, "POST", "/api/issuer/employment/profiles")

    step("A restaurant (demo) registers itself: ScopeCheck finds it in the register and checks a one-time code")
    found = call(client, "GET", f"/api/portal/employers/search?q={EMPLOYER}")["businesses"][0]
    if found["issuerId"]:
        mine = call(client, "GET", "/api/issuer/records?domain=employment&kind=authorisation")
        out["registration"] = next(r["tarId"] for r in mine if r["subjectId"] == found["issuerId"])
    else:
        sent = call(client, "POST", "/api/portal/employers/code", {"number": EMPLOYER})
        out["registration"] = call(client, "POST", "/api/portal/employers",
                                   {"session": sent["session"], "code": sent["demoCode"]})["tarId"]

    step("The company issues a work-experience certificate (head chef since April 2021)")
    cert = call(client, "POST", "/api/issuer/employment/credentials", {
        "issuerId": f"biz-{EMPLOYER}",
        "authorisationTarId": out["registration"],
        "fields": {
            "certificateNumber": f"RK-WE-{TODAY.year}-0007",
            "employeeName": "Demo Employee",
            "jobTitle": "Head chef",
            "activityCode": "56.10",
            "startDate": "2021-04-01",
            "endDate": (TODAY - timedelta(days=14)).isoformat(),
            "workingTime": "Full-time, 40 hours a week",
            "duties": "Menu planning, kitchen supervision and food-safety records",
            "issueDate": (TODAY - timedelta(days=2)).isoformat(),
        },
    })
    out["certificate"] = cert["tarId"]
    out["certificateVerifyUrl"] = cert["verifyUrl"]


def seed_live_record(client: httpx.Client, out: dict) -> None:
    step("The company records a new hire when the job starts (still employed; end date added later)")
    rec = call(client, "POST", "/api/issuer/employment/credentials", {
        "issuerId": f"biz-{EMPLOYER}",
        "authorisationTarId": out["registration"],
        "fields": {
            "certificateNumber": f"RK-WE-{TODAY.year}-0012",
            "employeeName": "Demo New Hire",
            "jobTitle": "Waiter",
            "activityCode": "56.10",
            "startDate": (TODAY - timedelta(days=5)).isoformat(),
            "workingTime": "Full-time, 40 hours a week",
            "issueDate": TODAY.isoformat(),
        },
    })
    out["liveRecord"] = rec["tarId"]
    out["liveRecordVerifyUrl"] = rec["verifyUrl"]


if __name__ == "__main__":
    main()

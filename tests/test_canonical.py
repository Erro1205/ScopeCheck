"""RFC 8785 canonical JSON: known vectors, and the same bytes from Python and JS."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.canonical import CanonicalizationError, canonicalize, checksum, sha256_hex

JCS_JS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "jcs.js"


def test_rfc8785_example():
    # RFC 8785, section 3.2.2 (input written with the RFC's number literals).
    value = {
        "numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 0.000000000000000000000000001],
        "string": chr(0x20AC) + "$" + chr(0x0F) + chr(0x0A) + "A'" + chr(0x42) + chr(0x22) + chr(0x5C) + chr(0x5C) + chr(0x22) + "/",
        "literals": [None, True, False],
    }
    expected = ('{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
                '"string":"€$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}')
    assert canonicalize(value) == expected


@pytest.mark.parametrize("number,text", [
    (0, "0"), (-0.0, "0"), (1, "1"), (-1, "-1"), (100.0, "100"), (1.5, "1.5"),
    (1e21, "1e+21"), (1e20, "100000000000000000000"), (123456789012345680000.0, "123456789012345680000"),
    (0.000001, "0.000001"), (1e-7, "1e-7"), (5e-324, "5e-324"), (1.7976931348623157e308, "1.7976931348623157e+308"),
    (9007199254740993, "9007199254740992"),  # beyond 2**53: treated as a double, like JS
])
def test_numbers_follow_ecmascript(number, text):
    assert canonicalize(number) == text


def test_keys_sorted_by_utf16_code_units():
    # U+1F600 is a surrogate pair (D83D DE00), which sorts before U+FB01 in UTF-16.
    value = {chr(0xFB01): 1, chr(0x1F600): 2, "a": 3, "B": 4, "": 5}
    assert canonicalize(value) == '{"":5,"B":4,"a":3,"' + chr(0x1F600) + '":2,"' + chr(0xFB01) + '":1}'


def test_whitespace_and_order_do_not_change_the_hash():
    a = json.loads('{"b": 1, "a": {"y": [1, 2], "x": "é"}}')
    b = json.loads('{\n  "a": {"x": "\\u00e9", "y": [1,2]},\n  "b": 1\n}')
    assert sha256_hex(a) == sha256_hex(b)
    assert checksum(a) == "0x" + hashlib.sha256(canonicalize(a).encode()).hexdigest()


def test_one_changed_character_changes_the_hash():
    a = {"result": "Compressive strength 38.2 MPa"}
    b = {"result": "Compressive strength 39.2 MPa"}
    assert sha256_hex(a) != sha256_hex(b)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), {1: "x"}, {"a": object()}])
def test_rejects_non_json(bad):
    with pytest.raises(CanonicalizationError):
        canonicalize(bad)


SAMPLES = [
    {"@context": "urn:tar:eip155.31337:abc", "type": "TestCertificate", "issuer": {"id": "lab", "name": "Laboratori ë Ç"},
     "testStandard": "SK EN 12390-3:2019", "scope": ["EN 933-1", "EN 1097-6"], "n": 3, "f": 0.1, "ok": True, "x": None},
    {"numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 1e-27, -0.0, 1e21, 1e-7], "ctrl": chr(0) + chr(0x1F) + chr(0x7F) + chr(0x2028)},
    {chr(0xFB01): 1, chr(0x1F600): 2, "a": [{"z": 1, "y": [True, False]}], "emoji": chr(0x1F600) + " " + chr(0x2713)},
]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("sample", SAMPLES)
def test_python_and_js_produce_the_same_hash(sample):
    script = (
        f"import {{ canonicalize, sha256Hex }} from {json.dumps(JCS_JS.as_uri())};\n"
        "let raw = ''; process.stdin.on('data', (c) => raw += c);\n"
        "process.stdin.on('end', async () => { const v = JSON.parse(raw); const c = canonicalize(v);\n"
        "  process.stdout.write(JSON.stringify({ c, h: await sha256Hex(c) })); });\n"
    )
    # Send the sample as ASCII JSON with full float precision, so both sides parse the same numbers.
    proc = subprocess.run(["node", "--input-type=module", "-e", script],
                          input=json.dumps(sample, ensure_ascii=True), capture_output=True, text=True,
                          encoding="utf-8", check=True)
    js = json.loads(proc.stdout)
    assert js["c"] == canonicalize(sample)
    assert js["h"] == sha256_hex(sample)

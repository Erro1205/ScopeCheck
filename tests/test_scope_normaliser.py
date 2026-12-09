"""Scope matching rules for both domains."""
from __future__ import annotations

import pytest

from app.domains.academia.scope import normalise_programme
from app.domains.labs.scope import normalise_standard, parse_standard, standard_matches


@pytest.mark.parametrize("raw,expected", [
    ("EN 12390-3:2019", "EN 12390-3:2019"),
    ("SK EN 12390-3:2019", "EN 12390-3:2019"),      # Kosovo adoption prefix
    ("BS EN 12390-3:2019", "EN 12390-3:2019"),
    ("PN-EN 12390-3:2019", "EN 12390-3:2019"),
    ("DS/EN 12390-3:2019", "EN 12390-3:2019"),
    ("I.S. EN 197-1:2011", "EN 197-1:2011"),
    ("ÖNORM EN 206", "EN 206"),
    ("en12390-3", "EN 12390-3"),
    ("EN 12390 - 3 : 2019", "EN 12390-3:2019"),
    ("EN  12390" + chr(0x2011) + "3", "EN 12390-3"),  # non-breaking hyphen, double space
    ("EN 206:2013+A2:2021", "EN 206:2013"),         # amendment ignored
    ("EN 1097-6:2013/AC:2016", "EN 1097-6:2013"),   # corrigendum ignored
    ("EN 12390-3 (2019)", "EN 12390-3:2019"),
    ("ISO/IEC 17025:2017", "ISO/IEC 17025:2017"),   # body designators kept
    ("SK EN ISO 17892-1:2014", "EN ISO 17892-1:2014"),
    ("ISO 17892-1", "ISO 17892-1"),
])
def test_standard_normalisation(raw, expected):
    assert normalise_standard(raw) == expected


def test_en_iso_and_iso_are_different_publications():
    assert not standard_matches("EN ISO 17892-1", "ISO 17892-1")


@pytest.mark.parametrize("entry,cited,ok", [
    ("EN 12390-3:2019", "SK EN 12390-3:2019", True),
    ("EN 12390-3:2019", "EN 12390-3", True),          # certificate cites no year
    ("EN 12390-3:2019", "EN 12390-3:2009", False),    # scope names a different edition
    ("EN 12390-3", "EN 12390-3:2009", True),          # scope has no year: any edition
    ("EN 12390-3", "EN 12390-4", False),
    ("EN 12390-3", "EN 12390-30", False),
    ("EN 933-1", "EN 14342", False),
])
def test_edition_rule(entry, cited, ok):
    assert standard_matches(entry, cited) is ok


def test_parse_keeps_base_and_year_apart():
    ref = parse_standard("BS EN 12390-3:2019+A1:2020")
    assert (ref.base, ref.year) == ("EN 12390-3", "2019")


@pytest.mark.parametrize("raw,expected", [
    ("UBT-CSE-BSC", "UBT-CSE-BSC"),
    ("ubt cse bsc", "UBT-CSE-BSC"),
    ("UBT_CSE.BSc", "UBT-CSE-BSC"),
    ("  ubt--cse  bsc ", "UBT-CSE-BSC"),
    ("Arkitekturë-BA", "ARKITEKTURE-BA"),
])
def test_programme_normalisation(raw, expected):
    assert normalise_programme(raw) == expected


def test_domain_scope_helpers(labs):
    scope = ["EN 12390-3:2019", "EN 933-1"]
    assert labs.in_scope(scope, "SK EN 933-1:2012")
    assert labs.merge_scope(scope, ["BS EN 933-1", "EN 1097-6"]) == ["EN 12390-3:2019", "EN 933-1", "EN 1097-6"]
    assert labs.remove_from_scope(scope, ["en 933-1"]) == ["EN 12390-3:2019"]

"""The employer check against ARBK's Open Data file. All businesses here are made up."""
from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from app.services.register import RegisterFile, check_employer, compare

FILE_DATE = date(2026, 12, 13)
spec = importlib.util.spec_from_file_location("import_arbk", Path(__file__).parents[1] / "scripts/import_arbk.py")
import_arbk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(import_arbk)


def row(nui, status="Regjistruar", closed="", activity="4120-Ndërtimi i objekteve"):
    return {"Nr. i biznesit": nui, "Emri i biznesit": f"Test {nui}", "Statusi i biznesit": status, "Years": 2018.0,
            "Months": "March", "Data Shuarjes": closed, "Aktiv. Nace2 - Përshkrimi": activity, "Total F": 1.0}


@pytest.fixture(scope="module")
def register(tmp_path_factory):
    d = tmp_path_factory.mktemp("arbk")
    (d / "b.json").write_text(json.dumps([
        row("1"), row("2", "Shuar", "01/03/2023"), row("3", "Shuar"), row("4", "Pasiv-09/06/2022"),
        row("5", activity=""), row("6", "Regjistruar", "01/03/2023"), row("")]), encoding="utf-8-sig")
    assert import_arbk.build(d / "b.json", d / "a.sqlite", FILE_DATE) == 6
    return RegisterFile(d / "a.sqlite")


def check(register, nui, start=date(2021, 4, 1), end=date(2024, 6, 30), activity="41.20", today=FILE_DATE):
    return compare(register.find(nui), start=start, end=end, activity=activity, file_date=FILE_DATE, today=today)


@pytest.mark.parametrize("nui, kw, expected", [
    ("1", {}, "ok"),
    ("1", {"end": None}, "ok"),
    ("1", {"start": date(2018, 2, 28)}, "conflict"),       # before the company existed
    ("1", {"start": date(2018, 3, 20)}, "unknown"),        # same month: the file has no day
    ("1", {"activity": "47.11"}, "unknown"),               # only the main activity is in the file
    ("1", {"today": date(2027, 2, 1)}, "unknown"),         # file too old
    ("1", {"end": None, "today": date(2026, 12, 20)}, "unknown"),
    ("2", {}, "conflict"),                                 # closed during the job
    ("2", {"end": date(2023, 2, 1)}, "ok"),
    ("3", {}, "unknown"), ("4", {}, "unknown"), ("4", {"end": date(2022, 1, 1)}, "ok"),
    ("5", {}, "unknown"), ("6", {}, "unknown"), ("404", {}, "conflict"),
])
def test_compare(register, nui, kw, expected):
    r = check(register, nui, **kw)
    assert r["result"] == expected, r


def test_only_needed_columns_are_kept(register):
    assert set(vars(register.find("1"))) == {"nui", "name", "status", "registered", "closed", "activity_code", "activity"}


def test_impossible_dates(register):
    with pytest.raises(ValueError):
        check(register, "1", end=date(2020, 1, 1))
    with pytest.raises(ValueError):
        check(register, "1", end=date(2027, 1, 1))


def test_missing_file(tmp_path):
    assert RegisterFile(tmp_path / "none.sqlite").info() is None


@pytest.mark.parametrize("number, kw, expected", [
    ("DEMO-810000004", {"activity": "56.10"}, "ok"),
    ("DEMO-810000004", {"activity": "56.10", "start": date(2016, 1, 1)}, "conflict"),
    ("DEMO-810000004", {"activity": "43.21"}, "unknown"),
    ("DEMO-810123456", {}, "unchecked"),                     # removed with ARBK
    ("DEMO-810000002", {}, "conflict"),                      # closed on 1 Mar 2023
    ("DEMO-810000002", {"end": None, "as_of": date(2022, 1, 1)}, "ok"),   # judged up to the issue date
    ("DEMO-404", {}, "unchecked"),
    ("810123456", {}, "unchecked"),                          # no file imported
    ("not a number", {}, "unchecked"),
])
def test_check_employer(tmp_path, number, kw, expected):
    args = {"start": date(2021, 4, 1), "end": date(2024, 6, 30), "as_of": FILE_DATE, "activity": "41.20",
            "today": FILE_DATE, **kw}
    assert check_employer(RegisterFile(tmp_path / "none.sqlite"), number, **args)["result"] == expected


def test_real_numbers_use_the_file(register, monkeypatch):
    monkeypatch.setattr(register, "find", lambda nui: None)
    r = check_employer(register, "812345678", start=date(2021, 4, 1), end=None, as_of=FILE_DATE, activity="41.20",
                       today=FILE_DATE)
    assert (r["result"], r["source"]) == ("conflict", "arbk-open-data")

"""Turn ARBK's Open Data file (Bizneset.json) into a small local lookup database.

    python scripts/import_arbk.py <Bizneset.json> --date 2026-12-13 --out out/arbk.sqlite

Keeps only what the employer check needs: number, name, status, registration month,
closing date and main activity. The file and the database hold ARBK's data: never commit
them, and get ARBK's permission before using them outside your own computer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

MONTHS = {m: i for i, m in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August", "September",
     "October", "November", "December"), 1)}


def convert(row: dict) -> tuple | None:
    nui = str(row.get("Nr. i biznesit") or "").strip()
    if not nui:
        return None
    closed = row.get("Data Shuarjes") or None
    activity = (row.get("Aktiv. Nace2 - Përshkrimi") or "").strip()
    code, _, text = activity.partition("-")
    month = MONTHS.get(row.get("Months"))
    return (nui, row["Emri i biznesit"].strip(), row["Statusi i biznesit"].strip(),
            f"{int(float(row['Years'])):04d}-{month:02d}" if month and row.get("Years") else None,
            datetime.strptime(closed, "%d/%m/%Y").date().isoformat() if closed else None,
            code.strip() or None, text.strip() or None)


def build(source: Path, out: Path, file_date: date) -> int:
    raw = source.read_bytes()
    rows = [r for r in map(convert, json.loads(raw.decode("utf-8-sig"))) if r]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    db = sqlite3.connect(out)
    with db:
        db.execute("CREATE TABLE business (nui TEXT PRIMARY KEY, name TEXT, status TEXT, registered TEXT, "
                   "closed TEXT, activity_code TEXT, activity TEXT)")
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        db.executemany("INSERT INTO business VALUES (?,?,?,?,?,?,?)", rows)
        db.executemany("INSERT INTO meta VALUES (?,?)", [
            ("fileDate", file_date.isoformat()), ("rows", str(len(rows))),
            ("sha256", hashlib.sha256(raw).hexdigest())])
    db.close()
    return len(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--date", type=date.fromisoformat, required=True, help="day the file was downloaded")
    p.add_argument("--out", type=Path, default=Path("out/arbk.sqlite"))
    a = p.parse_args()
    print(f"Imported {build(a.source, a.out, a.date)} businesses into {a.out}")

"""Small local index kept next to the Registry.

The Registry and the chain are the source of truth for every record. This file
only remembers what the portal needs to list and print: which TARs we created,
the profile TAR ids, and private data that must never go on-chain (names and
the salts behind their hashes).
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class LocalStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({"profiles": {}, "records": [], "private": {}})

    # --- low level ---------------------------------------------------------------
    def _read(self) -> dict[str, Any]:
        with self.path.open(encoding="utf-8") as fh:
            return json.load(fh)

    def _write(self, state: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)
        tmp.replace(self.path)

    # --- profiles ----------------------------------------------------------------
    def get_profile(self, key: str) -> str | None:
        with self._lock:
            return self._read()["profiles"].get(key)

    def set_profile(self, key: str, tar_id: str) -> None:
        with self._lock:
            state = self._read()
            state["profiles"][key] = tar_id
            self._write(state)

    def profiles(self) -> dict[str, str]:
        with self._lock:
            return dict(self._read()["profiles"])

    # --- records -----------------------------------------------------------------
    def add_record(self, *, tar_id: str, domain: str, kind: str, label: str,
                   issuer_id: str | None = None, subject_id: str | None = None,
                   from_block: int | None = None, extra: dict | None = None) -> None:
        with self._lock:
            state = self._read()
            state["records"].append({
                "tarId": tar_id,
                "domain": domain,
                "kind": kind,
                "label": label,
                "issuerId": issuer_id,
                "subjectId": subject_id,
                "fromBlock": from_block,
                "createdAt": datetime.now(timezone.utc).isoformat(),
                **(extra or {}),
            })
            self._write(state)

    def list_records(self, *, domain: str | None = None, kind: str | None = None,
                     issuer_id: str | None = None) -> list[dict]:
        with self._lock:
            records = self._read()["records"]
        return [
            r for r in records
            if (domain is None or r["domain"] == domain)
            and (kind is None or r["kind"] == kind)
            and (issuer_id is None or r.get("issuerId") == issuer_id or r.get("subjectId") == issuer_id)
        ]

    def get_record(self, tar_id: str) -> dict | None:
        with self._lock:
            for r in self._read()["records"]:
                if r["tarId"] == tar_id:
                    return r
        return None

    # --- private, off-chain data --------------------------------------------------
    def set_private(self, tar_id: str, data: dict) -> None:
        with self._lock:
            state = self._read()
            state["private"][tar_id] = data
            self._write(state)

    def get_private(self, tar_id: str) -> dict:
        with self._lock:
            return dict(self._read()["private"].get(tar_id, {}))

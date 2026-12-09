"""Point-in-time resolution: which version of a TAR was in effect at time X?

Every version carries `effectiveFrom` (when the change takes effect, set by the
issuer) and, from the chain, `registered_at` (when it was actually anchored).
The version in effect at X is the one with the latest effectiveFrom <= X; ties
go to the higher version number, so a correction registered later wins.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.canonical import normalize_checksum, sha256_hex
from app.core.models import parse_datetime


@dataclass
class TarVersion:
    tar_id: str
    version: int
    data: dict[str, Any]
    registry_checksum: str | None = None     # what the Registry reports
    onchain_checksum: str | None = None      # getChecksum(version - 1)
    registered_at: datetime | None = None    # block time of the Updated event
    block_number: int | None = None

    @property
    def computed_checksum(self) -> str:
        return sha256_hex(self.data)

    @property
    def checksum_ok(self) -> bool:
        return (self.onchain_checksum is not None
                and normalize_checksum(self.onchain_checksum) == self.computed_checksum)

    @property
    def effective_from(self) -> datetime:
        return effective_from(self.data)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tarId": self.tar_id,
            "version": self.version,
            "data": self.data,
            "registryChecksum": self.registry_checksum,
            "onchainChecksum": self.onchain_checksum,
            "computedChecksum": "0x" + self.computed_checksum,
            "registeredAt": self.registered_at.isoformat() if self.registered_at else None,
            "blockNumber": self.block_number,
        }


@dataclass
class TarHistory:
    tar_id: str
    versions: list[TarVersion]
    owner: str | None = None

    def __post_init__(self) -> None:
        self.versions.sort(key=lambda v: v.version)

    @property
    def latest(self) -> TarVersion:
        return self.versions[-1]

    def get(self, version: int) -> TarVersion | None:
        for v in self.versions:
            if v.version == version:
                return v
        return None

    def to_dict(self) -> dict[str, Any]:
        return {"tarId": self.tar_id, "owner": self.owner, "versions": [v.to_dict() for v in self.versions]}


def effective_from(data: dict[str, Any]) -> datetime:
    value = data.get("effectiveFrom") or data.get("validFrom")
    if not value:
        raise ValueError("payload has neither effectiveFrom nor validFrom")
    return parse_datetime(value)


def effective_version(versions: list[TarVersion], at: datetime) -> TarVersion | None:
    """The version in effect at `at`, or None if nothing had taken effect yet."""
    candidates = [v for v in versions if v.effective_from <= at]
    if not candidates:
        return None
    return max(candidates, key=lambda v: (v.effective_from, v.version))


def changes_after(versions: list[TarVersion], after: datetime) -> list[TarVersion]:
    """Versions that take effect after `after`, in order of effect."""
    later = [v for v in versions if v.effective_from > after]
    return sorted(later, key=lambda v: (v.effective_from, v.version))


def start_of_state(versions: list[TarVersion], current: TarVersion, field: str) -> TarVersion:
    """The earliest version in the unbroken run that leads to `current` with the same
    value of `field`: e.g. when the suspension now in force began."""
    ordered = sorted(versions, key=lambda v: (v.effective_from, v.version))
    idx = ordered.index(current)
    start = current
    for v in reversed(ordered[:idx]):
        if v.data.get(field) != current.data.get(field):
            break
        start = v
    return start

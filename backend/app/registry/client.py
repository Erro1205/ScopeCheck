"""The only code that talks to the Compellio Registry API.

Endpoints used (see github.com/compellio/DCAP.Web, RestApi/Controllers/V1/TARController.cs):

    POST /api/v1/TAR                      issue: deploys one contract, returns version 1
    PUT  /api/v1/TAR/{id}                 new version: pushes a checksum to the contract
    GET  /api/v1/TAR/{id}                 latest version
    GET  /api/v1/TAR/version/{id}:{n}     version n (1-based)

The Registry computes SHA-256 over the request body exactly as sent, so we
send the RFC 8785 canonical form and check the checksum it returns.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from app.core.canonical import canonical_bytes, checksum, normalize_checksum


class RegistryError(RuntimeError):
    pass


@dataclass(frozen=True)
class TarRecord:
    id: str
    version: int
    checksum: str
    data: Any
    receipt: str | None = None

    @classmethod
    def from_api(cls, body: dict) -> "TarRecord":
        return cls(
            id=body["id"],
            version=int(body["version"]),
            checksum=body.get("checksum") or "",
            data=body.get("data"),
            receipt=body.get("receipt"),
        )


def _path_id(tar_id: str) -> str:
    # TAR ids are URNs (urn:tar:eip155.<chain>:<contract>); colons are fine in a path.
    return quote(tar_id, safe=":")


class RegistryClient:
    def __init__(self, base_url: str, timeout: float = 180.0, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    # --- writes (call these through the RegistrationQueue) --------------------------
    async def create(self, payload: dict) -> TarRecord:
        resp = await self._send("POST", "/api/v1/TAR", payload)
        return self._checked(resp, payload)

    async def update(self, tar_id: str, payload: dict) -> TarRecord:
        resp = await self._send("PUT", f"/api/v1/TAR/{_path_id(tar_id)}", payload)
        return self._checked(resp, payload)

    async def _send(self, method: str, url: str, payload: dict) -> httpx.Response:
        try:
            resp = await self._client.request(
                method, url,
                content=canonical_bytes(payload),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise RegistryError(f"Registry unreachable at {self.base_url}: {exc}") from exc
        if resp.status_code not in (200, 201):
            detail = resp.text[:500]
            hint = ""
            if "Contract deployment failed" in detail or resp.status_code >= 500:
                hint = " (the Registry cannot reach the chain, or its wallet has no funds)"
            raise RegistryError(f"Registry {method} {url} returned {resp.status_code}{hint}: {detail}")
        return resp

    @staticmethod
    def _checked(resp: httpx.Response, payload: dict) -> TarRecord:
        record = TarRecord.from_api(resp.json())
        expected = checksum(payload)
        if normalize_checksum(record.checksum) != normalize_checksum(expected):
            raise RegistryError(
                f"Registry checksum {record.checksum} differs from SHA-256(JCS(payload)) {expected}; "
                "the body was not hashed as sent."
            )
        return record

    # --- reads -----------------------------------------------------------------------
    async def get_latest(self, tar_id: str) -> TarRecord | None:
        return await self._get(f"/api/v1/TAR/{_path_id(tar_id)}")

    async def get_version(self, tar_id: str, version: int) -> TarRecord | None:
        return await self._get(f"/api/v1/TAR/version/{_path_id(tar_id)}:{int(version)}")

    async def get_all_versions(self, tar_id: str) -> list[TarRecord]:
        latest = await self.get_latest(tar_id)
        if latest is None:
            return []
        versions = []
        for n in range(1, latest.version):
            rec = await self.get_version(tar_id, n)
            if rec is None:
                raise RegistryError(f"{tar_id} version {n} is missing from the Registry")
            versions.append(rec)
        versions.append(latest)
        return versions

    async def _get(self, url: str) -> TarRecord | None:
        try:
            resp = await self._client.get(url, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise RegistryError(f"Registry unreachable at {self.base_url}: {exc}") from exc
        if resp.status_code in (404, 400):
            return None
        if resp.status_code != 200:
            raise RegistryError(f"Registry GET {url} returned {resp.status_code}: {resp.text[:300]}")
        return TarRecord.from_api(resp.json())

    async def ping(self) -> bool:
        try:
            resp = await self._client.get("/swagger/v1/swagger.json")
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

"""Read-only access to the TAR contracts on the chain (JSON-RPC).

Each TAR is a contract (DCAPv2 / TAR.sol) that stores one checksum per version:

    getChecksum(uint256 version) -> bytes32      versions are 0-based on-chain
    totalVersions() -> uint256
    owner() -> address                           the Registry wallet that deployed it
    event Updated(uint256 indexed version, string checksum)

The block that holds an `Updated` event gives the on-chain registration time of
that version: the time ScopeCheck compares with test dates and suspensions.
The Registry API numbers versions from 1, so API version n = on-chain n - 1.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from Crypto.Hash import keccak


def _keccak(text: str) -> str:
    h = keccak.new(digest_bits=256)
    h.update(text.encode())
    return h.hexdigest()


SEL_GET_CHECKSUM = "0x" + _keccak("getChecksum(uint256)")[:8]
SEL_TOTAL_VERSIONS = "0x" + _keccak("totalVersions()")[:8]
SEL_OWNER = "0x" + _keccak("owner()")[:8]
TOPIC_UPDATED = "0x" + _keccak("Updated(uint256,string)")


class ChainError(RuntimeError):
    pass


def parse_tar_id(tar_id: str) -> tuple[int, str]:
    """urn:tar:eip155.<chainId>:<contract> -> (chainId, 0x-address)."""
    parts = tar_id.split(":")
    if len(parts) != 4 or parts[0] != "urn" or parts[1] != "tar" or not parts[2].startswith("eip155."):
        raise ValueError(f"not a TAR id: {tar_id}")
    chain_id = int(parts[2].split(".", 1)[1])
    address = parts[3] if parts[3].lower().startswith("0x") else "0x" + parts[3]
    return chain_id, address.lower()


@dataclass(frozen=True)
class VersionEvent:
    version: int            # API numbering (1-based)
    checksum: str           # as emitted, 0x-hex
    block_number: int
    tx_hash: str
    registered_at: datetime


def _decode_abi_string(data_hex: str) -> str:
    raw = bytes.fromhex(data_hex[2:] if data_hex.startswith("0x") else data_hex)
    offset = int.from_bytes(raw[0:32], "big")
    length = int.from_bytes(raw[offset:offset + 32], "big")
    return raw[offset + 32: offset + 32 + length].decode("utf-8")


class ChainReader:
    def __init__(self, rpc_url: str, timeout: float = 30.0, transport: httpx.AsyncBaseTransport | None = None):
        self.rpc_url = rpc_url
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        self._block_time_cache: dict[int, datetime] = {}
        self._id = 0

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _rpc(self, method: str, params: list):
        self._id += 1
        try:
            resp = await self._client.post(self.rpc_url, json={"jsonrpc": "2.0", "id": self._id,
                                                               "method": method, "params": params})
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ChainError(f"chain RPC {self.rpc_url} unreachable: {exc}") from exc
        if "error" in body:
            raise ChainError(f"{method}: {body['error'].get('message', body['error'])}")
        return body["result"]

    async def _call(self, address: str, data: str) -> str:
        return await self._rpc("eth_call", [{"to": address, "data": data}, "latest"])

    async def chain_id(self) -> int:
        return int(await self._rpc("eth_chainId", []), 16)

    async def block_number(self) -> int:
        return int(await self._rpc("eth_blockNumber", []), 16)

    async def get_checksum(self, address: str, version: int) -> str | None:
        """On-chain checksum of API version `version` (1-based); None if it does not exist."""
        data = SEL_GET_CHECKSUM + (version - 1).to_bytes(32, "big").hex()
        try:
            result = await self._call(address, data)
        except ChainError:
            return None  # reverts with "TAR: version does not exist"
        if not result or result == "0x":
            return None
        return "0x" + result[2:66].lower()

    async def total_versions(self, address: str) -> int:
        return int(await self._call(address, SEL_TOTAL_VERSIONS), 16)

    async def owner(self, address: str) -> str | None:
        try:
            result = await self._call(address, SEL_OWNER)
        except ChainError:
            return None
        if not result or result == "0x":
            return None
        return "0x" + result[-40:].lower()

    async def _block_time(self, block_number: int) -> datetime:
        if block_number not in self._block_time_cache:
            block = await self._rpc("eth_getBlockByNumber", [hex(block_number), False])
            self._block_time_cache[block_number] = datetime.fromtimestamp(int(block["timestamp"], 16), tz=timezone.utc)
        return self._block_time_cache[block_number]

    async def version_events(self, address: str, from_block: int = 0) -> list[VersionEvent]:
        logs = await self._rpc("eth_getLogs", [{
            "address": address,
            "topics": [TOPIC_UPDATED],
            "fromBlock": hex(max(from_block, 0)),
            "toBlock": "latest",
        }])
        events = []
        for log in logs:
            onchain_version = int(log["topics"][1], 16)
            block_number = int(log["blockNumber"], 16)
            events.append(VersionEvent(
                version=onchain_version + 1,
                checksum=_decode_abi_string(log["data"]).lower(),
                block_number=block_number,
                tx_hash=log["transactionHash"],
                registered_at=await self._block_time(block_number),
            ))
        events.sort(key=lambda e: e.version)
        return events

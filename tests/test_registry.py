"""Registry client against a mock of the Compellio API, the chain reader's
decoding, the single-worker queue, and signatures."""
from __future__ import annotations

import asyncio
import hashlib
import json

import httpx
import pytest

from app.core.canonical import canonicalize
from app.core.signing import jwk_thumbprint, sign_payload, verify_payload
from app.registry.chain import ChainReader, TOPIC_UPDATED, parse_tar_id
from app.registry.client import RegistryClient, RegistryError
from app.registry.queue import RegistrationQueue

TAR = "urn:tar:eip155.31337:5fbdb2315678afecb367f032d93f642f64180aa3"


def fake_registry(lie: bool = False):
    """Mimics TAR.cs: checksum = SHA-256 of the request body exactly as received."""
    store: dict[str, list[dict]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method in ("POST", "PUT"):
            body = request.content
            digest = hashlib.sha256(body + (b" " if lie else b"")).hexdigest().upper()
            tar_id = TAR if request.method == "POST" else request.url.path.split("/")[-1]
            versions = store.setdefault(tar_id, [])
            versions.append({"id": tar_id, "receipt": "r", "data": json.loads(body),
                             "checksum": "0x" + digest, "version": len(versions) + 1})
            return httpx.Response(201, json=versions[-1])
        path = request.url.path
        if "/version/" in path:
            tar_id, _, n = path.split("/version/")[1].rpartition(":")
            versions = store.get(tar_id, [])
            return httpx.Response(200, json=versions[int(n) - 1]) if 0 < int(n) <= len(versions) else httpx.Response(404)
        tar_id = path.split("/")[-1]
        return httpx.Response(200, json=store[tar_id][-1]) if tar_id in store else httpx.Response(404)

    return httpx.MockTransport(handler)


def test_client_sends_canonical_bytes_and_reads_versions():
    async def go():
        client = RegistryClient("http://registry", transport=fake_registry())
        payload = {"b": 1, "a": "ë", "@context": "urn:x"}
        rec = await client.create(payload)
        assert rec.version == 1
        assert rec.checksum.lower() == "0x" + hashlib.sha256(canonicalize(payload).encode()).hexdigest()
        await client.update(rec.id, {**payload, "status": "revoked"})
        versions = await client.get_all_versions(rec.id)
        assert [v.version for v in versions] == [1, 2]
        assert versions[1].data["status"] == "revoked"
        assert await client.get_latest("urn:tar:eip155.31337:00") is None
        await client.aclose()
    asyncio.run(go())


def test_client_rejects_a_checksum_it_cannot_reproduce():
    async def go():
        client = RegistryClient("http://registry", transport=fake_registry(lie=True))
        with pytest.raises(RegistryError):
            await client.create({"a": 1})
        await client.aclose()
    asyncio.run(go())


def test_chain_reader_decodes_events_and_checksums():
    checksum_str = "0x" + "ab" * 32
    data = (32).to_bytes(32, "big") + len(checksum_str).to_bytes(32, "big") + checksum_str.encode().ljust(96, b"\0")

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        method = body["method"]
        if method == "eth_getLogs":
            assert body["params"][0]["topics"] == [TOPIC_UPDATED]
            result = [{"topics": [TOPIC_UPDATED, "0x" + "0" * 64], "blockNumber": "0x5",
                       "transactionHash": "0xtx", "data": "0x" + data.hex()}]
        elif method == "eth_getBlockByNumber":
            result = {"timestamp": hex(1_765_000_000)}
        elif method == "eth_call":
            arg = body["params"][0]["data"]
            result = "0x" + "ab" * 32 if arg.startswith("0x4c9c2757") else "0x" + "0" * 24 + "f39fd6e51aad88f6f4ce6ab8827279cfffb92266"
        else:
            result = "0x7a69"
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})

    async def go():
        reader = ChainReader("http://chain", transport=httpx.MockTransport(handler))
        _, address = parse_tar_id(TAR)
        events = await reader.version_events(address)
        assert events[0].version == 1 and events[0].checksum == checksum_str and events[0].block_number == 5
        assert events[0].registered_at.year == 2025
        assert await reader.get_checksum(address, 1) == checksum_str
        assert await reader.owner(address) == "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
        assert await reader.chain_id() == 31337
        await reader.aclose()
    asyncio.run(go())


def test_parse_tar_id():
    assert parse_tar_id(TAR) == (31337, "0x5fbdb2315678afecb367f032d93f642f64180aa3")
    assert parse_tar_id("urn:tar:eip155.127823:0xABC")[1] == "0xabc"
    with pytest.raises(ValueError):
        parse_tar_id("not-a-tar")


def test_queue_runs_one_job_at_a_time():
    async def go():
        q = RegistrationQueue()
        q.start()
        running, peak, order = 0, 0, []

        async def job(i):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            order.append(i)
            running -= 1
            return i

        results = await asyncio.gather(*(q.submit(f"j{i}", lambda i=i: job(i)) for i in range(5)))
        assert results == [0, 1, 2, 3, 4] and order == [0, 1, 2, 3, 4] and peak == 1

        async def boom():
            raise RuntimeError("Contract deployment failed")
        with pytest.raises(RuntimeError):
            await q.submit("bad", boom)
        assert q.status()["failed"] == 1
        await q.stop()
    asyncio.run(go())


def test_signatures(keys):
    k = keys.get_or_create("dak")
    signed = sign_payload({"a": 1, "proof": {"stale": True}}, k)
    assert signed["proof"]["keyId"] == jwk_thumbprint(k.public_jwk)
    assert verify_payload(signed, k.public_jwk)
    assert not verify_payload({**signed, "a": 2}, k.public_jwk)
    assert not verify_payload(signed, keys.get_or_create("other").public_jwk)
    assert keys.get_or_create("dak").key_id == k.key_id   # persisted
    with pytest.raises(ValueError):
        keys.get_or_create("../etc")

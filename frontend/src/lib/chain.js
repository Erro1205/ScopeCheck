// Reads TAR contracts straight from the chain (JSON-RPC), so the verify page
// does not have to trust the ScopeCheck server for checksums or times.
// Same calls as backend/app/registry/chain.py; selectors are keccak-256 of the signatures.

const SEL_GET_CHECKSUM = "0x4c9c2757"; // getChecksum(uint256)
const SEL_TOTAL_VERSIONS = "0x0644f83a"; // totalVersions()
const SEL_OWNER = "0x8da5cb5b"; // owner()
const TOPIC_UPDATED = "0x869eaec8fce459b49878f56773b8620ee220e51e2b9ca34d203a6cb3c73e125f"; // Updated(uint256,string)

export function parseTarId(tarId) {
  const parts = String(tarId).split(":");
  if (parts.length !== 4 || parts[0] !== "urn" || parts[1] !== "tar" || !parts[2].startsWith("eip155.")) {
    throw new Error(`not a TAR id: ${tarId}`);
  }
  const address = parts[3].toLowerCase().startsWith("0x") ? parts[3] : "0x" + parts[3];
  return { chainId: Number(parts[2].split(".")[1]), address: address.toLowerCase() };
}

function decodeAbiString(hex) {
  const raw = hex.startsWith("0x") ? hex.slice(2) : hex;
  const offset = parseInt(raw.slice(0, 64), 16) * 2;
  const length = parseInt(raw.slice(offset, offset + 64), 16);
  const bytes = new Uint8Array(length);
  for (let i = 0; i < length; i++) bytes[i] = parseInt(raw.substr(offset + 64 + i * 2, 2), 16);
  return new TextDecoder().decode(bytes);
}

export class Chain {
  constructor(url, timeoutMs = 8000) {
    this.url = url;
    this.timeoutMs = timeoutMs;
    this.id = 0;
    this.blockTimes = new Map();
  }

  async rpc(method, params) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), this.timeoutMs);
    try {
      const resp = await fetch(this.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", id: ++this.id, method, params }),
        signal: ctrl.signal,
      });
      const body = await resp.json();
      if (body.error) throw new Error(`${method}: ${body.error.message || JSON.stringify(body.error)}`);
      return body.result;
    } finally {
      clearTimeout(timer);
    }
  }

  async chainId() {
    return parseInt(await this.rpc("eth_chainId", []), 16);
  }

  async call(address, data) {
    return this.rpc("eth_call", [{ to: address, data }, "latest"]);
  }

  /** On-chain checksum of API version `version` (1-based), or null. */
  async getChecksum(address, version) {
    const arg = (version - 1).toString(16).padStart(64, "0");
    try {
      const out = await this.call(address, SEL_GET_CHECKSUM + arg);
      return out && out !== "0x" ? "0x" + out.slice(2, 66).toLowerCase() : null;
    } catch {
      return null;
    }
  }

  async totalVersions(address) {
    return parseInt(await this.call(address, SEL_TOTAL_VERSIONS), 16);
  }

  async owner(address) {
    try {
      const out = await this.call(address, SEL_OWNER);
      return out && out !== "0x" ? "0x" + out.slice(-40).toLowerCase() : null;
    } catch {
      return null;
    }
  }

  async blockTime(blockNumber) {
    if (!this.blockTimes.has(blockNumber)) {
      const block = await this.rpc("eth_getBlockByNumber", ["0x" + blockNumber.toString(16), false]);
      this.blockTimes.set(blockNumber, parseInt(block.timestamp, 16) * 1000);
    }
    return this.blockTimes.get(blockNumber);
  }

  /** Every Updated(version, checksum) event of a TAR contract, with its block time. */
  async versionEvents(address) {
    const logs = await this.rpc("eth_getLogs", [{ address, topics: [TOPIC_UPDATED], fromBlock: "0x0", toBlock: "latest" }]);
    const events = [];
    for (const log of logs) {
      const blockNumber = parseInt(log.blockNumber, 16);
      events.push({
        version: parseInt(log.topics[1], 16) + 1,
        checksum: decodeAbiString(log.data).toLowerCase(),
        blockNumber,
        txHash: log.transactionHash,
        registeredAt: await this.blockTime(blockNumber),
      });
    }
    return events.sort((a, b) => a.version - b.version);
  }

  /**
   * Replace the server's on-chain values in a history with what this browser reads.
   * Returns notes and integrity failures (e.g. the server left out versions).
   */
  async recheck(history, label) {
    const { address } = parseTarId(history.tarId);
    const [events, total, owner] = await Promise.all([
      this.versionEvents(address), this.totalVersions(address), this.owner(address),
    ]);
    const byVersion = new Map(events.map((e) => [e.version, e]));
    const failures = [];
    if (total !== history.versions.length) {
      failures.push(`${label}: the chain holds ${total} version(s) but ${history.versions.length} were provided.`);
    }
    const versions = [];
    for (const v of history.versions) {
      const ev = byVersion.get(v.version);
      versions.push({
        ...v,
        onchainChecksum: await this.getChecksum(address, v.version),
        registeredAt: ev ? ev.registeredAt : null,
        blockNumber: ev ? ev.blockNumber : null,
        txHash: ev ? ev.txHash : null,
      });
    }
    return { history: { ...history, owner, versions }, failures, total };
  }
}

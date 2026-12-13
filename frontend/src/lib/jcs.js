// RFC 8785 JSON Canonicalization Scheme + SHA-256, for the browser (and Node 20+).
// Must produce exactly the bytes of backend/app/core/canonical.py: tests/test_canonical.py checks it.
//
// JSON.stringify already serialises numbers and strings the way RFC 8785 asks
// (ECMAScript rules), so only object key order needs handling: keys are sorted
// by UTF-16 code units, which is what Array.prototype.sort does by default.

export function canonicalize(value) {
  if (value === null || typeof value !== "object") {
    if (typeof value === "number" && !Number.isFinite(value)) {
      throw new Error("NaN and Infinity are not valid JSON");
    }
    if (value === undefined || typeof value === "function" || typeof value === "symbol") {
      throw new Error(`cannot canonicalise ${typeof value}`);
    }
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return "[" + value.map(canonicalize).join(",") + "]";
  }
  const keys = Object.keys(value).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalize(value[k])).join(",") + "}";
}

export async function sha256Hex(text) {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function checksumOf(value) {
  return "0x" + (await sha256Hex(canonicalize(value)));
}

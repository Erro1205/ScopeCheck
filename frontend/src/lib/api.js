// Thin fetch wrapper: JSON in, JSON out, readable errors.

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function detailText(detail) {
  if (!detail) return null;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors
    return detail.map((d) => `${(d.loc || []).filter((p) => p !== "body").join(".")}: ${d.msg}`).join("; ");
  }
  return JSON.stringify(detail);
}

export async function api(path, { method = "GET", body, signal } = {}) {
  const resp = await fetch(path, {
    method,
    signal,
    headers: body !== undefined ? { "Content-Type": "application/json", Accept: "application/json" } : { Accept: "application/json" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await resp.json(); } catch { /* empty or not JSON */ }
  if (!resp.ok) {
    throw new ApiError(detailText(data && data.detail) || `${resp.status} ${resp.statusText}`, resp.status);
  }
  return data;
}

/** Path segment for a TAR id (colons are fine in paths). */
export const tarPath = (tar) => encodeURIComponent(tar).replaceAll("%3A", ":");

export const portal = {
  overview: () => api("/api/portal/overview"),
  authority: (id) => api(`/api/portal/authorities/${encodeURIComponent(id)}`),
  authorisation: (tar) => api(`/api/portal/authorisations/${tarPath(tar)}`),
  issuer: (id) => api(`/api/portal/issuers/${encodeURIComponent(id)}`),
  credential: (tar) => api(`/api/portal/credentials/${tarPath(tar)}`),
  credentials: () => api("/api/portal/credentials"),
  searchEmployers: (q) => api(`/api/portal/employers/search?${new URLSearchParams({ q })}`),
  checkEmployer: (body) => api("/api/portal/register/check", { method: "POST", body }),
};

export const actions = {
  sendCode: (number) => api("/api/portal/employers/code", { method: "POST", body: { number } }),
  signUp: (body) => api("/api/portal/employers", { method: "POST", body }),
  grant: (domain, body) => api(`/api/issuer/${domain}/authorisations`, { method: "POST", body }),
  transition: (tar, action, body) => api(`/api/issuer/authorisations/${tarPath(tar)}/${action}`, { method: "POST", body }),
  qualify: (domain, body) => api(`/api/issuer/${domain}/qualifications`, { method: "POST", body }),
  changeQualification: (tar, action, body) => api(`/api/issuer/qualifications/${tarPath(tar)}/${action}`, { method: "POST", body }),
  issue: (domain, body) => api(`/api/issuer/${domain}/credentials`, { method: "POST", body }),
  revoke: (tar, body) => api(`/api/issuer/credentials/${tarPath(tar)}/revoke`, { method: "POST", body }),
  endPeriod: (tar, body) => api(`/api/issuer/credentials/${tarPath(tar)}/end`, { method: "POST", body }),
};

export const pdfUrl = (tar) => `/api/issuer/credentials/${tarPath(tar)}/pdf`;
export const verifyPath = (tar, v, h) => {
  const q = new URLSearchParams({ tar });
  if (v) q.set("v", v);
  if (h) q.set("h", h);
  return `/verify?${q.toString().replaceAll("%3A", ":")}`;
};

/** datetime-local value (read as UTC) -> ISO string, or undefined when empty. */
export const utcIso = (local) => (local ? `${local.length === 16 ? local + ":00" : local}Z` : undefined);

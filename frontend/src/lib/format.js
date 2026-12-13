const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "1 Dec 2026" from an ISO date, ISO datetime or epoch ms (UTC). */
export function day(value) {
  if (value == null || value === "") return "";
  const d = typeof value === "number" ? new Date(value) : new Date(value.length === 10 ? value + "T00:00:00Z" : value);
  if (Number.isNaN(d.getTime())) return String(value);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

export function dateTime(value) {
  if (!value) return "";
  const d = new Date(value);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${day(d.getTime())}, ${hh}:${mm} UTC`;
}

export const shortTar = (tar) => (tar ? `${tar.slice(0, 21)}…${tar.slice(-6)}` : "");
export const shortHash = (h) => (h ? `${h.slice(0, 10)}…${h.slice(-6)}` : "");
export const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

export const EVENT_TEXT = {
  initial_grant: "Granted", scope_extension: "Scope extended", scope_reduction: "Scope reduced",
  suspension: "Suspended", reinstatement: "Reinstated", renewal: "Renewed", withdrawal: "Withdrawn",
  granted: "Qualified", revocation: "Revoked", issued: "Issued", ended: "End date recorded",
};

export const slugify = (s) =>
  s.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 48);

export const todayIso = () => new Date().toISOString().slice(0, 10);
export const addYears = (iso, n) => {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCFullYear(d.getUTCFullYear() + n);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
};

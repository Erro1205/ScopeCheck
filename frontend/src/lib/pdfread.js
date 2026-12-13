// Reads an uploaded certificate PDF in the browser, without a PDF library:
// 1. finds the ScopeCheck record it belongs to (verify link in the metadata, or the printed TAR id);
// 2. extracts the printed text (ASCII85 / Flate streams, Tj / TJ operators);
// 3. checks that every value the on-chain record holds is printed in the PDF.
// Nothing is uploaded: the file is read on this device.

const MAX_BYTES = 25 * 1024 * 1024;

// WinAnsiEncoding 0x80-0x9F (the rest of the byte range is Latin-1).
const WIN_80 = [0x20ac, 0, 0x201a, 0x0192, 0x201e, 0x2026, 0x2020, 0x2021, 0x02c6, 0x2030, 0x0160, 0x2039, 0x0152, 0, 0x017d, 0,
  0, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x02dc, 0x2122, 0x0161, 0x203a, 0x0153, 0, 0x017e, 0x0178];
const winChar = (b) => String.fromCharCode(b >= 0x80 && b <= 0x9f ? WIN_80[b - 0x80] || b : b);

/** One char per byte (Latin-1), so string indexes equal byte offsets. */
function latin1(bytes) {
  let out = "";
  for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return out;
}

function ascii85(bytes) {
  const out = [];
  let group = [];
  let i = 0;
  if (bytes[0] === 0x3c && bytes[1] === 0x7e) i = 2; // "<~"
  const flush = (n) => {
    while (group.length < 5) group.push(84); // pad with "u"
    let v = 0;
    for (const g of group) v = v * 85 + g;
    const four = [(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255];
    out.push(...four.slice(0, n));
    group = [];
  };
  for (; i < bytes.length; i++) {
    const c = bytes[i];
    if (c === 0x7e) break; // "~>"
    if (c <= 0x20) continue;
    if (c === 0x7a && group.length === 0) { out.push(0, 0, 0, 0); continue; } // "z"
    if (c < 0x21 || c > 0x75) throw new Error("bad ASCII85");
    group.push(c - 33);
    if (group.length === 5) flush(4);
  }
  if (group.length) flush(group.length - 1);
  return new Uint8Array(out);
}

async function inflate(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

/** Every decodable stream of the file, decoded. Images and unknown filters are skipped. */
async function streams(raw, bytes) {
  const out = [];
  const re = /(?<!end)stream\r?\n/g;
  let m;
  while ((m = re.exec(raw))) {
    const start = m.index + m[0].length;
    const end = raw.indexOf("endstream", start);
    if (end < 0) break;
    const dict = raw.slice(Math.max(raw.lastIndexOf(" obj", m.index), m.index - 2000), m.index);
    re.lastIndex = end;
    if (/\/Subtype\s*\/Image|\/DCTDecode|\/JPXDecode|\/CCITTFax|\/JBIG2/.test(dict)) continue;
    let data = bytes.subarray(start, end);
    while (data.length && (data[data.length - 1] === 0x0a || data[data.length - 1] === 0x0d)) data = data.subarray(0, data.length - 1);
    const f = dict.match(/\/Filter\s*(\[[^\]]*\]|\/\w+)/);
    const filters = f ? f[1].match(/\/\w+/g).map((x) => x.slice(1)) : [];
    try {
      for (const name of filters) {
        if (name === "ASCII85Decode" || name === "A85") data = ascii85(data);
        else if (name === "FlateDecode" || name === "Fl") data = await inflate(data);
        else throw new Error(`unsupported filter ${name}`);
      }
      out.push(data);
    } catch { /* not readable here: skip */ }
  }
  return out;
}

/** The strings shown by text operators, in drawing order. */
function textOf(bytes) {
  const items = [];
  let pending = [];
  const n = bytes.length;
  let i = 0;
  const isDelim = (c) => c <= 0x20 || "()<>[]{}/%".includes(String.fromCharCode(c));
  while (i < n) {
    const c = bytes[i];
    if (c === 0x25) { while (i < n && bytes[i] !== 0x0a && bytes[i] !== 0x0d) i++; continue; } // % comment
    if (c === 0x28) { // ( literal string )
      let depth = 1, s = "";
      i++;
      while (i < n && depth > 0) {
        let b = bytes[i];
        if (b === 0x5c) { // backslash escape
          i++;
          b = bytes[i];
          const map = { 0x6e: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12 };
          if (map[b] != null) { s += String.fromCharCode(map[b]); i++; }
          else if (b >= 0x30 && b <= 0x37) {
            let oct = 0, k = 0;
            while (k < 3 && bytes[i] >= 0x30 && bytes[i] <= 0x37) { oct = oct * 8 + (bytes[i] - 0x30); i++; k++; }
            s += winChar(oct & 255);
          } else if (b === 0x0d || b === 0x0a) { i++; if (b === 0x0d && bytes[i] === 0x0a) i++; }
          else { s += winChar(b); i++; }
          continue;
        }
        if (b === 0x28) depth++;
        if (b === 0x29) { depth--; if (depth === 0) { i++; break; } }
        s += winChar(b);
        i++;
      }
      pending.push(s);
      continue;
    }
    if (c === 0x3c && bytes[i + 1] !== 0x3c) { // <hex string>
      const end = bytes.indexOf(0x3e, i);
      const hex = latin1(bytes.subarray(i + 1, end < 0 ? n : end)).replace(/\s+/g, "");
      let s = "";
      for (let k = 0; k + 1 < hex.length; k += 2) s += winChar(parseInt(hex.slice(k, k + 2), 16));
      pending.push(s);
      i = end < 0 ? n : end + 1;
      continue;
    }
    if (c === 0x2f || c === 0x3c || c === 0x3e) { // /Name or << >>
      i++;
      if (c === 0x2f) while (i < n && !isDelim(bytes[i])) i++;
      continue;
    }
    if ((c >= 0x41 && c <= 0x5a) || (c >= 0x61 && c <= 0x7a) || c === 0x27 || c === 0x22) { // operator
      let j = i;
      while (j < n && !isDelim(bytes[j])) j++;
      const op = latin1(bytes.subarray(i, j));
      if (op === "Tj" || op === "TJ" || op === "'" || op === '"') {
        if (pending.length) items.push(pending.join(""));
      }
      pending = [];
      i = j;
      continue;
    }
    i++;
  }
  return items;
}

const RECORD_RE = /tar=(urn:tar:eip155\.\d+:0x[0-9a-fA-F]{40})(?:&(?:amp;)?v=(\d+))?(?:&(?:amp;)?h=([0-9a-fA-F]{6,64}))?/;
const TAR_RE = /urn:tar:eip155\.\d+:0x[0-9a-fA-F]{40}/;

/**
 * @returns {Promise<{name: string, record: {tar, version, hash}|null, text: string, readable: boolean}>}
 */
export async function readPdf(file) {
  if (file.size > MAX_BYTES) throw new Error("This file is larger than 25 MB.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  const raw = latin1(bytes);
  if (!raw.startsWith("%PDF-")) throw new Error("This is not a PDF file.");

  const decoded = await streams(raw, bytes);
  const items = decoded.flatMap(textOf);
  const text = items.join(" ").replace(/\s+/g, " ").trim();

  // Where the record is: the link in the metadata first, then anything in the streams, then the printed TAR id.
  const haystacks = [raw, ...decoded.map(latin1), text];
  let record = null;
  for (const h of haystacks) {
    const m = h.match(RECORD_RE);
    if (m) { record = { tar: m[1].toLowerCase().replace("0X", "0x"), version: m[2] || null, hash: m[3] || null }; break; }
  }
  if (!record) {
    const m = text.match(TAR_RE);
    if (m) {
      const v = text.match(/\bVERSION\s+(\d+)\b/i);
      const h = text.match(/SHA-256\s+0x([0-9a-f]{64})/i);
      record = { tar: m[0], version: v ? v[1] : null, hash: h ? h[1].toLowerCase() : null };
    }
  }
  return { name: file.name, record, text, readable: text.length > 20 };
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const longDate = (iso) => {
  const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number);
  return y && m && d ? `${d} ${MONTHS[m - 1]} ${y}` : String(iso);
};
const norm = (s) => String(s).normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

/** Occurrences of a normalised value as whole words in the normalised text (" … "). */
function occurrences(hay, value) {
  const needle = ` ${value} `;
  let n = 0;
  for (let i = hay.indexOf(needle); i !== -1; i = hay.indexOf(needle, i + needle.length - 1)) n += 1;
  return n;
}

/**
 * Compare the PDF's printed text with the version of the record it claims to be.
 * @returns {{fields: {label, value, found}[], failures: string[]}}
 */
export function comparePdf(pdf, domain, data) {
  if (!pdf.readable) return { fields: [], failures: [] };
  const hay = ` ${norm(pdf.text)} `;
  const dates = [domain.dateField, ...(domain.periodFields || [])];
  const fields = domain.displayFields
    .filter(([, f]) => !/hash$/i.test(f) && data[f] != null && data[f] !== "")
    .map(([label, f]) => {
      const value = dates.includes(f) ? longDate(data[f]) : String(data[f]);
      // Every place the genuine layout prints it, so an edit in one spot is caught.
      const times = (domain.printedCounts && domain.printedCounts[f]) || 1;
      return { label, value, found: occurrences(hay, norm(value)) >= times };
    });
  const missing = fields.filter((x) => !x.found);
  const failures = missing.length
    ? [`The uploaded PDF does not show the on-chain ${missing.map((x) => x.label.toLowerCase()).join(", ")}: ` +
       `it was edited, or it is not the file the ${domain.nouns.issuer.toLowerCase()} issued.`]
    : [];
  return { fields, failures };
}

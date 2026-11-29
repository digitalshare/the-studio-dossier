// People-first formatting (ruling B-17). data-* attributes keep the raw API text.

export const FIELDS = [
  ["legal_name", "Legal name"],
  ["hq_city", "Headquarters"],
  ["ceo", "Chief executive"],
  ["founded_year", "Founded"],
  ["headcount_range", "Headcount"],
  ["funding_total", "Total funding"],
];

export const FIELD_LABEL = Object.fromEntries(FIELDS);

// Stage 3: the seventh field. It has no test ids on any screen; screens show it with
// their own markup (spec: the stage-2 test ids name the six fields only).
export const EXEC_TITLES = [
  ["cfo", "Chief financial officer", "CFO"],
  ["coo", "Chief operating officer", "COO"],
  ["cto", "Chief technology officer", "CTO"],
];

const STATUS = { known: "Known", contested: "Contested", unknown: "Unknown" };
const STATE = { building: "Building", ready: "Ready", failed: "Failed" };
const KIND = { own: "Company site", filing: "Filing", news: "News", aggregator: "Aggregator" };
const PROVIDER = { nimble: "Nimble", tavily: "Tavily", kernel: "Kernel", browserbase: "Browserbase" };

export const statusLabel = (status) => STATUS[status] || status;
export const stateLabel = (state) => STATE[state] || state;
export const kindLabel = (kind) => (kind ? KIND[kind] || kind : "Kind unknown");
export const providerLabel = (provider) => PROVIDER[provider] || provider;

export function value(field, raw) {
  if (raw === null || raw === undefined) return "";
  if (field === "funding_total") return `$${Number(raw).toLocaleString("en-US")}`;
  if (field === "founded_year") return String(raw);
  if (field === "headcount_range") return `${String(raw).replace("-", "–")} employees`;
  return String(raw);
}

// The API value as text: a string unchanged, an integer in plain digits.
export const dataValue = (raw) => (raw === null || raw === undefined ? "" : String(raw));

export function when(iso) {
  if (!iso) return "";
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return iso;
  return `${moment.toLocaleString("en-US", {
    year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
    timeZone: "UTC",
  })} UTC`;
}

// What an empty value says, on every screen (X1, X3): "not found" only once a research has
// completed, since only then were sources read; before that, what is happening instead.
export function noValueText(d) {
  if (d.researched_at) return "Not found in the sources read";
  if (d.state === "building") return "Researching…";
  if (d.state === "failed") return "No source could be reached yet";
  return "Not researched yet";
}

// The executive titles whose candidates name more than one person (X2).
export function contestedTitles(field) {
  const names = new Map();
  for (const c of field.candidates || []) {
    if (!names.has(c.title)) names.set(c.title, new Set());
    names.get(c.title).add(dataValue(c.value).trim());
  }
  return new Set([...names].filter(([, set]) => set.size > 1).map(([title]) => title));
}

// Stage 4: "N independent source(s): a, b." for a list of origins; ``across`` names what
// they are counted over when that is more than one value.
export function sourcesText(origins, across = "") {
  const n = origins.length;
  return `${n} independent ${n === 1 ? "source" : "sources"}${across}: ${origins.join(", ")}.`;
}

// Stage 4: which independent sources stand behind a field's value, and since when two or
// more have; null when the API sends no origins (an earlier stage) or the field is unknown.
// For a list (executives, investors) the origins are those of all listed names together,
// and the words say so (D3).
export function independenceText(field, list = false) {
  if (!Array.isArray(field.origins) || field.origins.length === 0) return null;
  const sources = sourcesText(field.origins, list ? " across all listed names" : "");
  return field.corroborated_since ? `${sources} Corroborated since ${when(field.corroborated_since)}.` : sources;
}

// Stage 4: the distinct origins of some candidates, in order of first appearance.
export function originsOf(candidates) {
  return [...new Set(candidates.map((c) => c.origin).filter(Boolean))];
}

// Stage 4: a name only one independent source gives is not an investor (D9).
export const NOT_LISTED = "Named by one independent source, so not listed";

export const units = (n) => `${Number(n).toLocaleString("en-US")} ${n === 1 ? "unit" : "units"}`;

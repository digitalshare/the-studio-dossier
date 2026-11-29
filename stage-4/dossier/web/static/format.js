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

// Stage 4: which independent sources stand behind a field's value, and since when two or
// more have; null when the API sends no origins (an earlier stage) or the field is unknown.
export function independenceText(field) {
  if (!Array.isArray(field.origins) || field.origins.length === 0) return null;
  const n = field.origins.length;
  const sources = `${n} independent ${n === 1 ? "source" : "sources"}: ${field.origins.join(", ")}.`;
  return field.corroborated_since ? `${sources} Corroborated since ${when(field.corroborated_since)}.` : sources;
}

export const units = (n) => `${Number(n).toLocaleString("en-US")} ${n === 1 ? "unit" : "units"}`;

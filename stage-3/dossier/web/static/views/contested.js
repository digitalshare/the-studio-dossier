// Every contested field across all dossiers (/contested).

import { listAll, request } from "../api.js";
import { h, loading, notice, replace } from "../dom.js";
import { FIELDS, dataValue, value } from "../format.js";

const PARALLEL = 6;

export async function renderContested(app) {
  replace(app, loading("Looking for fields the sources disagree on…"));
  const listed = await listAll("");
  if (listed.kind !== "ok") return failed(app, listed.message);
  const domains = listed.data.map((d) => d.domain);
  const dossiers = new Array(domains.length);
  let next = 0;
  let error = null;
  async function worker() {
    while (next < domains.length && !error) {
      const index = next++;
      const outcome = await request("GET", `/dossiers/${encodeURIComponent(domains[index])}`);
      if (outcome.kind === "ok") dossiers[index] = outcome.data;
      else if (!(outcome.kind === "refused" && outcome.status === 404)) error = outcome.message;
    }
  }
  await Promise.all(Array.from({ length: PARALLEL }, worker));
  if (error) return failed(app, error);

  const items = [];
  for (const d of dossiers.filter(Boolean).sort((a, b) => (a.domain < b.domain ? -1 : 1))) {
    for (const [name, label] of FIELDS) {
      const field = d.fields[name];
      if (field.status !== "contested") continue;
      const distinct = [...new Map((field.candidates || []).map((c) => [dataValue(c.value).trim(), c.value])).values()];
      items.push(h("li", {
        class: "card contested-item", testid: `contested-item-${d.domain}-${name}`,
        dataset: { value: dataValue(field.value) },
      },
      h("a", { href: `/dossiers/${encodeURIComponent(d.domain)}/evidence` },
        h("div", { class: "section-head" },
          h("strong", { class: "break" }, d.domain),
          h("span", {}, label, " ", h("span", { class: "muted mono" }, `(${name})`))),
        h("p", { class: "muted" }, "Selected: ", h("strong", {}, value(name, field.value))),
        h("div", { class: "values" }, distinct.map((v) => pill(name, v, dataValue(v).trim() === dataValue(field.value).trim()))))));
    }
  }
  replace(app,
    h("section", {}, h("h1", {}, "Contested fields"),
      h("p", { class: "muted" }, "Fields whose sources support more than one value. Open one to see every candidate.")),
    items.length
      ? h("ul", { class: "list", testid: "contested-list" }, items)
      : h("div", { class: "empty", testid: "empty-contested" }, dossiers.some(Boolean)
        ? "None of these fields is contested: the sources agree on each legal name, headquarters, chief executive, founding year, headcount and funding."
        : "No dossiers yet, so nothing is contested. Research a company to start one."));
}

// A candidate value, formatted, with the API text beside it when formatting changed it.
function pill(name, raw, selected) {
  const shown = value(name, raw);
  const text = dataValue(raw);
  return h("span", { class: `value-pill break${selected ? " selected" : ""}` },
    selected ? "✓ " : null, shown,
    shown === text ? null : h("span", { class: "muted mono" }, ` (${text})`),
    selected ? h("span", { class: "visually-hidden" }, " (selected)") : null);
}

function failed(app, message) {
  replace(app, notice("error", null, "The contested fields could not be loaded.", message,
    h("button", { class: "button", type: "button", onclick: () => renderContested(app) }, "Try again")));
}

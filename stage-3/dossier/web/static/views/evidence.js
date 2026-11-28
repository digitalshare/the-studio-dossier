// Every candidate of every field of one dossier (/dossiers/{domain}/evidence).

import { request } from "../api.js";
import { chip, h, loading, notice, replace, safeLink } from "../dom.js";
import {
  EXEC_TITLES, FIELDS, dataValue, kindLabel, providerLabel, statusLabel, value, when,
} from "../format.js";
import { notFound } from "./common.js";
import { showNormalisedUrl } from "./dossier.js";

export async function renderEvidence(app, domain) {
  replace(app, loading("Loading the evidence…"));
  const outcome = await request("GET", `/dossiers/${encodeURIComponent(domain)}`);
  if (outcome.kind === "refused" && outcome.status === 401) return; // api.js: sign in again
  if (outcome.kind === "refused") {
    replace(app, notFound(domain, outcome.status));
    return;
  }
  if (outcome.kind !== "ok") {
    replace(app, notice("error", null, "The evidence could not be loaded.", outcome.message,
      h("button", { class: "button", type: "button", onclick: () => renderEvidence(app, domain) }, "Try again")));
    return;
  }
  const d = outcome.data;
  showNormalisedUrl(d.domain, "/evidence");
  const dossierHref = `/dossiers/${encodeURIComponent(d.domain)}`;
  replace(app,
    h("section", { class: "card" },
      h("div", { class: "section-head" },
        h("h1", { class: "break" }, "Evidence for ", d.domain),
        h("a", { class: "button", href: dossierHref }, "Back to the dossier")),
      h("p", { class: "muted" }, FIELDS.some(([name]) => d.fields[name].candidates === undefined)
        ? "This dossier was researched before every candidate value was recorded. Each field shows the sources cited for its value; their page kind and publication time are not known."
        : "Every value the sources support, ranked by the selection rule: company sites and filings first, then news, then aggregators; within each, the most recent first."),
      d.state === "building" ? h("p", { class: "notice info" }, "A new research is running; these are the candidates of the last complete research.") : null),
    FIELDS.map(([name, label]) => {
      const field = d.fields[name];
      return h("section", { class: "card", "aria-labelledby": `evidence-head-${name}` },
        h("div", { class: "section-head" },
          h("h2", { id: `evidence-head-${name}` }, label),
          chip(field.status, statusLabel(field.status))),
        // The container is always there; its children are the candidates, or the empty marker.
        h("div", { class: "candidates", testid: `evidence-${name}` },
          field.candidates === undefined ? citedOnly(name, field)
          : field.candidates.length === 0 ? empty(name)
          : field.candidates.map((c, i) =>
            h("article", {
              class: "candidate", testid: `candidate-${name}-${i + 1}`,
              dataset: {
                value: dataValue(c.value), provider: c.provider, kind: c.kind || "", url: c.url,
                publishedAt: c.published_at || "", selected: String(c.selected),
              },
            },
            h("div", { class: "section-head" },
              h("span", { class: "value break" }, value(name, c.value)),
              c.selected ? h("span", { class: "badge selected" }, "Selected") : null),
            h("blockquote", { class: "break" }, `“${c.excerpt}”`),
            h("div", { class: "meta" },
              safeLink(c.url, c.url, { class: "break" }),
              h("span", { class: "badge" }, kindLabel(c.kind)),
              h("span", { class: "badge" }, `via ${providerLabel(c.provider)}`),
              h("span", {}, c.published_at ? `published ${when(c.published_at)}` : "no publication date"),
              h("span", { class: "muted" }, `retrieved ${when(c.retrieved_at)}`))))));
    }),
    d.fields.executives ? executivesEvidence(d.fields.executives) : null);
}

// Stage 3: every executives candidate, grouped by title, in rank order within each. No
// test ids: the screens' test ids name the six fields only.
function executivesEvidence(field) {
  const candidates = field.candidates || [];
  return h("section", { class: "card", "aria-labelledby": "evidence-head-executives" },
    h("div", { class: "section-head" },
      h("h2", { id: "evidence-head-executives" }, "Executives"),
      chip(field.status, statusLabel(field.status))),
    EXEC_TITLES.map(([title, label]) => {
      const mine = candidates.filter((c) => c.title === title);
      return h("div", { class: "exec-title" },
        h("h3", {}, label),
        mine.length === 0
          ? h("p", { class: "muted" }, "No source names one.")
          : h("div", { class: "candidates" }, mine.map((c) =>
            h("article", { class: "candidate", dataset: { selected: String(c.selected) } },
              h("div", { class: "section-head" },
                h("span", { class: "value break" }, c.value),
                c.selected ? h("span", { class: "badge selected" }, "Selected") : null),
              h("blockquote", { class: "break" }, `“${c.excerpt}”`),
              h("div", { class: "meta" },
                safeLink(c.url, c.url, { class: "break" }),
                h("span", { class: "badge" }, kindLabel(c.kind)),
                h("span", { class: "badge" }, `via ${providerLabel(c.provider)}`),
                h("span", {}, c.published_at ? `published ${when(c.published_at)}` : "no publication date"),
                h("span", { class: "muted" }, `retrieved ${when(c.retrieved_at)}`))))));
    }));
}

function empty(name) {
  return h("p", { class: "empty", testid: `evidence-empty-${name}` }, "No source supports a value for this field.");
}

// A service from before candidates were recorded (stage 1, ruling B-21) sends only the
// selected value and its citations: show those, and say what is not known, instead of
// candidates claiming a kind, date or selection the data does not have.
function citedOnly(name, field) {
  if (field.citations.length === 0) return empty(name);
  return field.citations.map((c) =>
    h("article", { class: "candidate" },
      h("div", { class: "section-head" }, h("span", { class: "value break" }, value(name, field.value))),
      h("blockquote", { class: "break" }, `“${c.excerpt}”`),
      h("div", { class: "meta" },
        safeLink(c.url, c.url, { class: "break" }),
        h("span", { class: "badge" }, `via ${providerLabel(c.provider)}`))));
}

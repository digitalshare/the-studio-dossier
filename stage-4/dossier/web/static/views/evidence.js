// Every candidate of every field of one dossier (/dossiers/{domain}/evidence).

import { request } from "../api.js";
import { chip, h, loading, notice, replace, safeLink } from "../dom.js";
import {
  EXEC_TITLES, FIELDS, contestedTitles, dataValue, independenceText, kindLabel, noValueText,
  originsOf, sourcesText,
  providerLabel, statusLabel, value, when,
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
        independence(field),
        // The container is always there; its children are the candidates, or the empty marker.
        h("div", { class: "candidates", testid: `evidence-${name}` },
          field.candidates === undefined ? citedOnly(name, field, d)
          : field.candidates.length === 0 ? empty(name, d)
          : field.candidates.map((c, i) => candidateCard(c, value(name, c.value), {
            testid: `candidate-${name}-${i + 1}`,
            dataset: {
              value: dataValue(c.value), provider: c.provider, kind: c.kind || "", url: c.url,
              publishedAt: c.published_at || "", selected: String(c.selected),
            },
          }))));
    }),
    d.fields.executives ? executivesEvidence(d.fields.executives, d) : null,
    d.fields.investors ? investorsEvidence(d.fields.investors, d) : null);
}

// Stage 3: every executives candidate, grouped by title, in rank order within each. No
// test ids: the screens' test ids name the six fields only.
function executivesEvidence(field, d) {
  const candidates = field.candidates || [];
  const disputed = contestedTitles(field);
  return h("section", { class: "card", "aria-labelledby": "evidence-head-executives" },
    h("div", { class: "section-head" },
      h("h2", { id: "evidence-head-executives" }, "Executives"),
      chip(field.status, statusLabel(field.status))),
    independence(field, true), // as on the dossier screen (D1)
    EXEC_TITLES.map(([title, label]) => {
      const mine = candidates.filter((c) => c.title === title);
      return h("div", { class: "exec-title" },
        h("div", { class: "section-head" }, h("h3", {}, label),
          disputed.has(title) ? chip("contested", statusLabel("contested")) : null),
        mine.length === 0
          ? h("p", { class: "muted" }, emptyText(d))
          : h("div", { class: "candidates" }, mine.map((c) =>
            candidateCard(c, c.value, { dataset: { selected: String(c.selected) } }))));
    }));
}

// Stage 4: every investors candidate, grouped by name: the members first, then the names
// one independent source gives (as on the dossier screen, D7), each in rank order, with the
// name's own independent sources. No test ids, as for executives.
function investorsEvidence(field, d) {
  const candidates = field.candidates || [];
  const names = [...new Map(candidates.map((c) => [dataValue(c.value).trim(), c.selected])).entries()]
    .sort(([, a], [, b]) => Number(b) - Number(a)); // a stable sort keeps the rank order
  return h("section", { class: "card", "aria-labelledby": "evidence-head-investors" },
    h("div", { class: "section-head" },
      h("h2", { id: "evidence-head-investors" }, "Investors"),
      chip(field.status, statusLabel(field.status))),
    independence(field, true),
    names.length === 0 ? h("p", { class: "muted" }, emptyText(d)) : null,
    names.map(([name, member]) => {
      const mine = candidates.filter((c) => dataValue(c.value).trim() === name);
      return h("div", { class: "exec-title" },
        h("div", { class: "section-head" }, h("h3", { class: "break" }, name),
          h("span", { class: "badge" }, member ? "Investor" : "Named by one independent source, not listed")),
        h("p", { class: "muted" }, sourcesText(originsOf(mine))),
        h("div", { class: "candidates" }, mine.map((c) =>
          candidateCard(c, c.value, { dataset: { selected: String(c.selected) } }))));
    }));
}

function independence(field, list = false) {
  const text = independenceText(field, list);
  return text ? h("p", { class: "muted independence" }, text) : null;
}

// One candidate: its value, whether it is selected, the quoted excerpt and its source.
// ``props`` adds the six fields' test id and data attributes (executives take none).
function candidateCard(c, shownValue, props) {
  return h("article", { class: "candidate", ...props },
    h("div", { class: "section-head" },
      h("span", { class: "value break" }, shownValue),
      c.selected ? h("span", { class: "badge selected" }, "Selected") : null),
    h("blockquote", { class: "break" }, `“${c.excerpt}”`),
    h("div", { class: "meta" },
      safeLink(c.url, c.url, { class: "break" }),
      h("span", { class: "badge" }, kindLabel(c.kind)),
      h("span", { class: "badge" }, `via ${providerLabel(c.provider)}`),
      c.origin ? h("span", { class: "badge" }, `Origin: ${c.origin}`) : null,
      h("span", {}, c.published_at ? `published ${when(c.published_at)}` : "no publication date"),
      h("span", { class: "muted" }, `retrieved ${when(c.retrieved_at)}`)));
}

// The same words as the dossier screen (X1, X3): "no source supports a value" only once a
// research has completed and read its sources.
function emptyText(d) {
  return d.researched_at ? "Not found in the sources read: no source supports a value." : `${noValueText(d)}.`;
}

function empty(name, d) {
  return h("p", { class: "empty", testid: `evidence-empty-${name}` }, emptyText(d));
}

// A service from before candidates were recorded (stage 1, ruling B-21) sends only the
// selected value and its citations: show those, and say what is not known, instead of
// candidates claiming a kind, date or selection the data does not have.
function citedOnly(name, field, d) {
  if (field.citations.length === 0) return empty(name, d);
  return field.citations.map((c) =>
    h("article", { class: "candidate" },
      h("div", { class: "section-head" }, h("span", { class: "value break" }, value(name, field.value))),
      h("blockquote", { class: "break" }, `“${c.excerpt}”`),
      h("div", { class: "meta" },
        safeLink(c.url, c.url, { class: "break" }),
        h("span", { class: "badge" }, `via ${providerLabel(c.provider)}`))));
}

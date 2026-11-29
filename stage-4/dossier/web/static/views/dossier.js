// One dossier (/dossiers/{domain}): state, the six fields with their citations, refresh
// and reload. While the dossier is building it is read every 1.5 s, timed from the start
// of each read (so a slow or hung read never stretches the gap), until a read shows it
// ready or failed. Latest read wins, for polls and reloads alike (api.js Reads).

import { Reads, Write } from "../api.js";
import { chip, h, loading, notice, replace, safeLink } from "../dom.js";
import {
  EXEC_TITLES, FIELDS, NOT_LISTED, contestedTitles, dataValue, independenceText, kindLabel,
  noValueText, originsOf, sourcesText,
  providerLabel, statusLabel, units, value, when,
} from "../format.js";
import { notFound } from "./common.js";

const POLL_MS = 1500;

export function renderDossier(app, domain) {
  const reads = new Reads();
  const path = `/dossiers/${encodeURIComponent(domain)}`;
  let poller = null;      // the polling interval while the dossier is building
  let pendingRefresh = null;
  let last = null;
  const actionSlot = h("div", { "aria-live": "polite" });
  const body = h("div", {}, loading("Loading the dossier…"));
  replace(app, body);

  function follow(building) {
    if (building && !poller) poller = setInterval(read, POLL_MS);
    if (!building && poller) {
      clearInterval(poller);
      poller = null;
    }
  }

  async function read() {
    const outcome = await reads.run(path);
    if (outcome === null) return; // a later read's answer is already shown
    if (outcome.kind === "ok") {
      last = outcome.data;
      showNormalisedUrl(last.domain, "");
      draw(last);
      follow(last.state === "building");
    } else if (outcome.kind === "refused" && (outcome.status === 404 || outcome.status === 422)) {
      last = null;
      follow(false);
      replace(body, notFound(domain, outcome.status));
    } else if (outcome.kind === "refused" && outcome.status === 401) {
      follow(false); // api.js has sent the browser to sign in
    } else if (!last) {
      replace(body, notice("error", null, "The dossier could not be loaded.", outcome.message,
        h("button", { class: "button", type: "button", onclick: read }, "Try again")));
    }
    // any other failed read leaves polling as it was: one failed poll does not stop it
  }

  async function refresh() {
    if (!last) return;
    const refreshPath = `/dossiers/${encodeURIComponent(last.domain)}/refresh`;
    if (!pendingRefresh || !pendingRefresh.same("POST", refreshPath, undefined)) {
      pendingRefresh = new Write("POST", refreshPath, undefined);
    }
    setBusy(true);
    replace(actionSlot, loading("Starting a refresh…"));
    const outcome = await pendingRefresh.send();
    setBusy(false);
    if (outcome.kind === "ok") {
      pendingRefresh = null;
      replace(actionSlot, notice("success", null, "Refresh started.", "The dossier updates when it finishes."));
      // The answer says the dossier is building: show that now and follow the build, even
      // if the next read fails.
      reads.supersede(); // a read sent before the 202 must not put the old state back
      last = { ...last, state: outcome.data.state };
      draw(last);
      follow(last.state === "building");
      read();
    } else if (outcome.kind === "refused") {
      pendingRefresh = null;
      if (outcome.status !== 401) {
        replace(actionSlot, notice("error", "refresh-error", "The refresh was refused.", outcome.message));
      }
    } else {
      replace(actionSlot, notice("uncertain", "refresh-uncertain", "We could not confirm the refresh.",
        "It may have started. Retrying sends the same request, so it never starts a second build.",
        h("button", { class: "button", type: "button", onclick: refresh }, "Retry")));
    }
  }

  function setBusy(busy) {
    for (const button of app.querySelectorAll("[data-busy-on-write]")) button.disabled = busy;
  }

  function draw(d) {
    const focused = document.activeElement ? document.activeElement.id : "";
    replace(body,
      h("section", { class: "card dossier-head" },
        h("div", { class: "section-head" },
          h("h1", { class: "break", testid: "dossier-domain" }, d.domain),
          chip(d.state, d.state, { testid: "dossier-state" })),
        h("p", { class: "muted" }, stateNote(d)),
        h("div", { class: "facts" },
          h("span", {}, "Spent ", h("strong", { testid: "dossier-spent", dataset: { units: String(d.spent_units) } },
            units(d.spent_units))),
          d.researched_at ? h("span", {}, "Researched ",
            h("strong", { testid: "dossier-researched-at" }, when(d.researched_at))) : null),
        h("div", { class: "actions" },
          h("button", {
            id: "refresh-button", class: "button primary", type: "button", testid: "dossier-refresh",
            onclick: refresh, "data-busy-on-write": true,
          }, "Refresh research"),
          h("button", { id: "reload-button", class: "button", type: "button", testid: "dossier-reload", onclick: read },
            "Reload"),
          h("a", { class: "button", href: `/dossiers/${encodeURIComponent(d.domain)}/evidence`, testid: "dossier-evidence-link" },
            "All evidence")),
        actionSlot),
      h("section", { class: "fields" }, FIELDS.map(([name, label]) => fieldCard(name, label, d.fields[name], d)),
        d.fields.executives ? executivesCard(d.fields.executives, d) : null,
        d.fields.investors ? investorsCard(d.fields.investors, d) : null));
    // Redrawing while building must not take keyboard focus away from the user's control.
    if (focused) document.getElementById(focused)?.focus();
  }

  read();
}

// What the state means for the values on screen: a refresh keeps the last values until it
// completes, and a failed build keeps them too.
function stateNote(d) {
  const since = d.researched_at ? `the research of ${when(d.researched_at)}` : null;
  if (d.state === "building") {
    return since ? `A new research is running. The values below are from ${since} until it finishes; this page updates by itself.`
      : "Research is running. This page updates by itself when it finishes.";
  }
  if (d.state === "failed") {
    return since ? `The latest research could not reach any source. The values below are kept from ${since}.`
      : "The research could not reach any source, so nothing is known yet. Refresh to try again.";
  }
  return "Research complete. Every value cites the pages it came from.";
}

// Show the normalised domain in the address bar (/dossiers/WWW.Example.com -> example.com).
export function showNormalisedUrl(domain, suffix) {
  const wanted = `/dossiers/${encodeURIComponent(domain)}${suffix}`;
  if (location.pathname !== wanted) history.replaceState(null, "", wanted);
}

function fieldCard(name, label, field, d) {
  const candidates = field.candidates || []; // a stage-1 API sends none (ruling B-21)
  const hasValue = field.value !== null && field.value !== undefined;
  return h("article", { class: "field", testid: `field-${name}`, dataset: { status: field.status } },
    h("div", { class: "field-top" },
      h("span", { class: "field-label" }, label),
      chip(field.status, statusLabel(field.status))),
    hasValue
      ? h("p", { class: "field-value break", testid: `field-value-${name}`, dataset: { value: dataValue(field.value) } },
        value(name, field.value))
      : h("p", { class: "field-none" }, noValueText(d)),
    field.status === "contested" // right under the value, as in stage 3 (D5)
      ? h("p", { class: "muted", testid: `field-contested-${name}` },
        `Sources disagree: ${new Set(candidates.map((c) => dataValue(c.value).trim())).size} different values. `,
        "The value shown is the most authoritative, most recent one.")
      : null,
    independence(field),
    h("ol", { class: "citations", testid: `field-citations-${name}`, "aria-label": `${label} sources` },
      field.citations.map((c, i) => h("li", {
        class: "citation", testid: `citation-${name}-${i + 1}`, dataset: { provider: c.provider },
      },
      h("blockquote", { class: "break" }, `“${c.excerpt}”`),
      h("div", { class: "meta" },
        // a stable id keeps keyboard focus on the link when a poll redraws the dossier
        safeLink(c.url, c.url, { class: "break", id: `citation-link-${name}-${i + 1}` }),
        sourceFacts(candidates, c))))));
}

// The executives (stage 3): one row per title, the selected person and the sources naming
// them for that title. A stage-1 or stage-2 API has no such field, and nothing is shown.
function executivesCard(field, d) {
  const candidates = field.candidates || [];
  const members = new Map((field.value || []).map((m) => [m.title, m.name]));
  const disputed = contestedTitles(field);
  return h("article", { class: "field executives", dataset: { status: field.status } },
    h("div", { class: "field-top" },
      h("span", { class: "field-label" }, "Executives"),
      chip(field.status, statusLabel(field.status))),
    disputed.size
      ? h("p", { class: "muted" }, `Sources disagree on the ${EXEC_TITLES.filter(([t]) => disputed.has(t)).map(([, , short]) => short).join(" and ")}. `,
        "Each title shows its most authoritative, most recent source.")
      : null,
    independence(field, true),
    h("dl", { class: "members" }, EXEC_TITLES.map(([title, label, short]) => {
      const name = members.get(title);
      const sources = name === undefined ? []
        : candidates.filter((c) => c.title === title && dataValue(c.value).trim() === dataValue(name).trim());
      const names = new Set(candidates.filter((c) => c.title === title).map((c) => dataValue(c.value).trim()));
      return h("div", { class: "member" },
        h("dt", { class: "field-label" }, label, " ", h("span", { class: "muted" }, `(${short})`),
          disputed.has(title) ? [" ", chip("contested", statusLabel("contested"))] : null),
        h("dd", {},
          name === undefined
            ? h("p", { class: "field-none" }, noValueText(d))
            : h("p", { class: "member-name break" }, name),
          disputed.has(title)
            ? h("p", { class: "muted" }, `Sources name ${names.size} different people for this title.`)
            : null,
          sources.length ? h("ol", { class: "citations", "aria-label": `${label} sources` }, sources.map((c, i) =>
            h("li", { class: "citation" },
              h("blockquote", { class: "break" }, `“${c.excerpt}”`),
              h("div", { class: "meta" },
                safeLink(c.url, c.url, { class: "break", id: `exec-link-${title}-${i + 1}` }),
                sourceFacts(candidates, c))))) : null));
    })));
}

// The investors (stage 4): the members, each in one compact row with its own independent
// sources and the pages naming it, each quote on one clamped line, then the names
// that only one independent source gives (not members). A stage-1, 2 or 3 API has no such
// field.
function investorsCard(field, d) {
  const candidates = field.candidates || [];
  const members = field.value || [];
  const others = [...new Set(candidates.filter((c) => !c.selected).map((c) => dataValue(c.value).trim()))];
  return h("article", { class: "field executives investors", dataset: { status: field.status } },
    h("div", { class: "field-top" },
      h("span", { class: "field-label" }, "Investors"),
      chip(field.status, statusLabel(field.status))),
    h("p", { class: "muted" }, "A name counts as an investor when the company's own site or a filing ",
      "names it, or two independent sources do."),
    members.length > 0 ? null
      // names were found but none meets the rule: not the same as finding none (D2)
      : others.length ? h("p", { class: "field-none" }, "No name meets the rule yet.")
      : h("p", { class: "field-none" }, noValueText(d)),
    independence(field, true),
    members.length ? h("dl", { class: "members compact" }, members.map((name, n) => {
      const sources = candidates.filter((c) => dataValue(c.value).trim() === dataValue(name).trim());
      const origins = originsOf(sources);
      return h("div", { class: "member" },
        h("dt", { class: "member-name break" }, name),
        h("dd", {},
          h("p", { class: "muted" }, sourcesText(origins)),
          h("ul", { class: "cited", "aria-label": `${name} sources` }, sources.map((c, i) =>
            h("li", {},
              // the quote on one line, clamped; the whole of it is in the page and its title
              h("blockquote", { class: "excerpt-line", title: c.excerpt }, `“${c.excerpt}”`),
              safeLink(c.url, c.url, { class: "break", id: `investor-link-${n + 1}-${i + 1}` }),
              " ", h("span", { class: "muted" }, factsText(c, origins.length > 1)))))));
    })) : null,
    others.length ? h("p", { class: "muted" }, `${NOT_LISTED}: ${others.join(", ")}.`) : null);
}

// Stage 4: the independent sources behind a value, or nothing for an earlier API.
function independence(field, list = false) {
  const text = independenceText(field, list);
  return text ? h("p", { class: "muted independence" }, text) : null;
}

// A page's facts in one line of text, for the compact investor rows (D8); its origin only
// when the name has several (otherwise the line above names it).
function factsText(c, withOrigin) {
  return [kindLabel(c.kind), `via ${providerLabel(c.provider)}`, withOrigin && c.origin ? `Origin: ${c.origin}` : null,
    c.published_at ? `published ${when(c.published_at)}` : "no publication date"].filter(Boolean).join(" · ");
}

// Kind, provider, publication time and (stage 4) the independent source, in the same order
// and words as the evidence screen. A stage-1 API sends no candidates, so only the provider
// is known then (ruling B-21).
function sourceFacts(candidates, citation) {
  const provider = h("span", { class: "badge" }, `via ${providerLabel(citation.provider)}`);
  const match = candidates.find((c) => c.url === citation.url && c.excerpt === citation.excerpt);
  if (!match) return provider;
  return [h("span", { class: "badge" }, kindLabel(match.kind)), provider,
    match.origin ? h("span", { class: "badge" }, `Origin: ${match.origin}`) : null,
    h("span", {}, match.published_at ? `published ${when(match.published_at)}` : "no publication date")];
}

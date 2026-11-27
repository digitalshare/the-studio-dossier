// The dossier list (/): research a domain, and search the dossiers.

import { Write, listAll } from "../api.js";
import { h, loading, notice, replace } from "../dom.js";
import { stateLabel, when } from "../format.js";

export function renderList(app) {
  // Research form: a lost answer keeps its request (key and body) for a retry.
  let pending = null;
  const input = h("input", {
    id: "research-domain", type: "text", testid: "research-domain", autocomplete: "off",
    placeholder: "acme-robotics.com", required: true, inputmode: "url", spellcheck: "false",
  });
  const submit = h("button", { class: "button primary", type: "submit", testid: "research-submit" },
    "Research");
  const outcomeSlot = h("div", { "aria-live": "polite" });
  const form = h("form", { class: "form inline", novalidate: true },
    h("div", {}, h("label", { for: "research-domain" }, "Company domain"), input), submit);

  async function research() {
    if (submit.disabled) return; // one request at a time (double click, repeated Enter)
    const body = { domain: input.value };
    if (!pending || !pending.same("POST", "/dossiers", body)) pending = new Write("POST", "/dossiers", body);
    submit.disabled = true;
    replace(outcomeSlot, loading("Starting research…"));
    const outcome = await pending.send();
    submit.disabled = false;
    if (outcome.kind === "ok") {
      pending = null;
      replace(outcomeSlot);
      location.assign(`/dossiers/${encodeURIComponent(outcome.data.domain)}`);
    } else if (outcome.kind === "refused") {
      pending = null;
      replace(outcomeSlot, notice("error", "research-error", "Research was refused.",
        outcome.code === "validation_failed"
          ? "Enter a company domain such as acme-robotics.com, without http:// or a path."
          : outcome.message));
    } else {
      replace(outcomeSlot, notice("uncertain", "research-uncertain", "We could not confirm the research request.",
        "It may have started. Retrying sends the same request, so it never starts twice.",
        h("button", { class: "button", type: "button", onclick: research }, "Retry")));
    }
  }
  form.addEventListener("submit", (event) => { event.preventDefault(); research(); });

  // Search and list. A later search's answer always wins over an earlier one.
  let ticket = 0;
  const search = h("input", {
    id: "dossier-search", type: "search", testid: "dossier-search", autocomplete: "off",
    placeholder: "Domain or legal name",
  });
  const listSlot = h("div", { "aria-live": "polite" }, loading("Loading dossiers…"));
  async function load() {
    const mine = ++ticket;
    const outcome = await listAll(search.value);
    if (mine !== ticket) return;
    if (outcome.kind !== "ok") {
      replace(listSlot, notice("error", null, "The dossiers could not be loaded.",
        outcome.message, h("button", { class: "button", type: "button", onclick: load }, "Try again")));
      return;
    }
    if (outcome.data.length === 0) {
      replace(listSlot, h("div", { class: "empty", testid: "empty-dossiers" },
        search.value ? `No dossier matches “${search.value}”.` : "No dossiers yet. Research a domain to start one."));
      return;
    }
    replace(listSlot, h("ul", { class: "list", testid: "dossier-list" }, outcome.data.map((d) =>
      h("li", { class: "list-item", testid: `dossier-item-${d.domain}`, dataset: { state: d.state } },
        h("a", { href: `/dossiers/${encodeURIComponent(d.domain)}` },
          h("span", { class: "title break" }, d.domain),
          h("span", { class: `chip ${d.state}` }, stateLabel(d.state)),
          h("span", { class: "sub break" },
            d.legal_name ? d.legal_name : "Legal name not known",
            d.researched_at ? ` · researched ${when(d.researched_at)}` : ""))))));
  }
  let debounce = null;
  search.addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(load, 200); });

  replace(app,
    h("section", { class: "card" },
      h("h1", {}, "Research a company"),
      h("p", { class: "muted" }, "Enter the company's web domain. Dossier searches the web, reads the sources and cites every value."),
      form, outcomeSlot),
    h("section", {},
      h("div", { class: "section-head" }, h("h2", {}, "Dossiers")),
      h("div", { class: "form search-form" },
        h("div", {}, h("label", { for: "dossier-search" }, "Search dossiers"), search)),
      listSlot));
  load();
}

// Markup more than one screen shows.

import { h } from "../dom.js";

// No dossier for this domain (404), or not a usable domain at all (422, or a URL that
// cannot be decoded): shown instead of a dossier's fields or evidence (ruling B-20).
export function notFound(domain, status) {
  return h("div", { class: "empty", testid: "dossier-not-found" },
    h("h1", {}, "No dossier for this domain"),
    h("p", { class: "break" }, status === 404 ? `Nobody has researched ${domain} yet.`
      : `“${domain}” is not a valid company domain.`),
    h("p", {}, h("a", { href: "/" }, "Research a company from the dossier list")));
}

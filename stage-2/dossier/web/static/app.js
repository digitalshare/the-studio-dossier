// The router: picks the screen for the URL, draws the top bar and guards signed-in screens.

import { session, signOut } from "./api.js";
import { h, replace } from "./dom.js";
import { renderAuth } from "./views/auth.js";
import { renderContested } from "./views/contested.js";
import { renderDossier } from "./views/dossier.js";
import { renderEvidence } from "./views/evidence.js";
import { renderList } from "./views/list.js";
import { notFound } from "./views/common.js";

const app = document.getElementById("app");
const topbar = document.getElementById("topbar");

function route(path) {
  const parts = path.split("/").filter((p, i) => i > 0);
  if (path === "/" || path === "") return { screen: "list", title: "Dossiers" };
  if (path === "/login") return { screen: "login", title: "Sign in", open: true };
  if (path === "/signup") return { screen: "signup", title: "Create an account", open: true };
  if (path === "/contested") return { screen: "contested", title: "Contested fields" };
  if (parts[0] === "dossiers" && parts.length === 2) return { screen: "dossier", domain: parts[1], title: "Dossier" };
  if (parts[0] === "dossiers" && parts.length === 3 && parts[2] === "evidence") {
    return { screen: "evidence", domain: parts[1], title: "Evidence" };
  }
  return { screen: "missing", title: "Not found" };
}

function drawTopbar(current, screen) {
  const link = (href, label, name) =>
    h("a", { href, "aria-current": screen === name ? "page" : null }, label);
  replace(topbar,
    h("a", { class: "brand", href: "/" }, "Dossier", h("span", {}, ".")),
    current ? h("nav", { class: "nav", "aria-label": "Main" },
      link("/", "Dossiers", "list"), link("/contested", "Contested", "contested")) : null,
    h("div", { class: "account" },
      current
        ? [h("span", { testid: "current-user" }, "Signed in as ", h("strong", {}, current.user.display_name || "you")),
          h("button", {
            class: "button", type: "button", testid: "logout-button",
            onclick: () => { signOut(); location.assign("/login"); },
          }, "Sign out")]
        : [h("a", { href: "/login" }, "Sign in"), h("a", { href: "/signup" }, "Create account")]));
}

// A domain segment that does not decode (e.g. /dossiers/%E0%A4%A) is no usable domain.
function withDomain(segment, render) {
  let domain;
  try {
    domain = decodeURIComponent(segment);
  } catch {
    replace(app, notFound(segment, 422));
    return;
  }
  render(domain);
}

function start() {
  const where = route(location.pathname);
  const current = session();
  document.title = `${where.title} · Dossier`;
  if (!where.open && !current) {
    const next = encodeURIComponent(location.pathname + location.search);
    location.replace(`/login?next=${next}`);
    return;
  }
  drawTopbar(current, where.screen);
  const views = {
    list: () => renderList(app),
    login: () => renderAuth(app, "login"),
    signup: () => renderAuth(app, "signup"),
    contested: () => renderContested(app),
    dossier: () => withDomain(where.domain, (domain) => renderDossier(app, domain)),
    evidence: () => withDomain(where.domain, (domain) => renderEvidence(app, domain)),
    missing: () => replace(app, h("div", { class: "empty" }, h("h1", {}, "Page not found"),
      h("p", {}, h("a", { href: "/" }, "Go to the dossiers")))),
  };
  views[where.screen]();
}

start();

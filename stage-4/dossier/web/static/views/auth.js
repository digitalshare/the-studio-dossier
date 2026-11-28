// Sign in (/login) and create an account (/signup).

import { request, signIn } from "../api.js";
import { h, replace } from "../dom.js";

// Where to go after signing in: only a page of this site (no open redirect).
function nextPath() {
  try {
    const next = new URL(new URLSearchParams(location.search).get("next") || "/", location.origin);
    return next.origin === location.origin ? next.href : "/"; // the full URL: never "//host"
  } catch {
    return "/";
  }
}

export function renderAuth(app, mode) {
  const signup = mode === "signup";
  const prefix = signup ? "signup" : "login";
  const field = (name, label, type, autocomplete) => h("div", {},
    h("label", { for: `${prefix}-${name}` }, label),
    h("input", {
      id: `${prefix}-${name}`, name, type, required: true, autocomplete,
      testid: `${prefix}-${name.replace("_", "-")}`,
    }));
  const errorSlot = h("div");
  const submit = h("button", { class: "button primary", type: "submit", testid: `${prefix}-submit` },
    signup ? "Create account" : "Sign in");
  const form = h("form", { class: "form", novalidate: true },
    signup ? field("display_name", "Display name", "text", "name") : null,
    field("email", "Email", "email", "email"),
    field("password", "Password", "password", signup ? "new-password" : "current-password"),
    signup ? h("p", { class: "muted" }, "At least 8 characters.") : null,
    errorSlot,
    h("div", { class: "actions" }, submit));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    submit.disabled = true;
    const outcome = await request("POST", signup ? "/auth/signup" : "/auth/login",
      { body: data, auth: false });
    submit.disabled = false;
    if (outcome.kind === "ok") {
      signIn(outcome.data);
      location.assign(nextPath());
      return;
    }
    const message = outcome.kind === "refused"
      ? (outcome.code === "unauthenticated" ? "That email and password do not match an account."
        : outcome.code === "email_taken" ? "An account with that email already exists."
          : outcome.message)
      : "The service did not answer. Please try again.";
    replace(errorSlot, h("div", { class: "notice error", testid: "auth-error", role: "alert" },
      h("p", {}, message)));
  });

  replace(app, h("section", { class: "card auth-card" },
    h("h1", {}, signup ? "Create an account" : "Sign in"),
    h("p", { class: "muted" }, "Dossier keeps a cited research profile for every company you look up."),
    form,
    h("p", { class: "muted auth-switch" },
      signup ? "Already have an account? " : "New here? ",
      h("a", { href: signup ? `/login${location.search}` : `/signup${location.search}` },
        signup ? "Sign in" : "Create an account"))));
}

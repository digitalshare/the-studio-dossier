// The JSON API client: the bearer token, outcomes, idempotent writes and latest-read-wins.

const TOKEN = "dossier.token";
const USER = "dossier.user";
const TIMEOUT_MS = 10000;

export function session() {
  const token = localStorage.getItem(TOKEN);
  if (!token) return null;
  try {
    return { token, user: JSON.parse(localStorage.getItem(USER) || "{}") };
  } catch {
    return { token, user: {} };
  }
}

export function signIn(answer) {
  localStorage.setItem(TOKEN, answer.token);
  localStorage.setItem(USER, JSON.stringify({ user_id: answer.user_id, display_name: answer.display_name }));
}

export function signOut() {
  localStorage.removeItem(TOKEN);
  localStorage.removeItem(USER);
}

// One request. The outcome is one of:
//   {kind: "ok", status, data}
//   {kind: "refused", status, code, message}   an HTTP error answer (a confirmed refusal)
//   {kind: "uncertain", message}               no answer, a 5xx or an unreadable body
export async function request(method, path, { body, key, auth = true } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const current = session();
  if (auth && current) headers.Authorization = `Bearer ${current.token}`;
  // The time limit covers the whole answer, body included: a body that stalls is no answer.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let response;
  let data = null;
  try {
    try {
      response = await fetch(path, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal, credentials: "same-origin", cache: "no-store",
      });
    } catch {
      return { kind: "uncertain", message: "The service did not answer." };
    }
    if (response.status >= 500) {
      return { kind: "uncertain", message: `The service answered ${response.status}.` };
    }
    if (response.status !== 204) {
      try {
        data = await response.json();
      } catch {
        return { kind: "uncertain", message: "The service's answer could not be read." };
      }
    }
  } finally {
    clearTimeout(timer);
  }
  if (response.ok) return { kind: "ok", status: response.status, data };
  const error = (data && data.error) || {};
  if (response.status === 401 && auth) {  // the session ended: sign in again, then come back
    signOut();
    location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
  }
  return {
    kind: "refused", status: response.status, code: error.code || "error",
    message: error.message || `The request was refused (${response.status}).`,
  };
}

// A write whose outcome may be lost: it keeps its key and body, so a retry is the same
// request until a definitive answer arrives (a success or a refusal).
export class Write {
  constructor(method, path, body) {
    this.method = method;
    this.path = path;
    this.body = body;
    this.key = crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
  }

  same(method, path, body) {
    return this.method === method && this.path === path && JSON.stringify(this.body) === JSON.stringify(body);
  }

  send() {
    return request(this.method, this.path, { body: this.body, key: this.key });
  }
}

// Latest read wins: each read takes a ticket when it starts, and an answer is used only if
// its ticket is newer than that of the last answer used. A delayed earlier answer never
// replaces a later one, and reads slower than the polling interval still apply.
export class Reads {
  constructor() {
    this.issued = 0;
    this.applied = 0;
  }

  // Make every read started so far stale (a write has changed what they would show).
  supersede() {
    this.applied = this.issued;
  }

  async run(path) {
    const ticket = ++this.issued;
    const outcome = await request("GET", path);
    if (ticket <= this.applied) return null;
    if (outcome.kind === "ok" || outcome.kind === "refused") this.applied = ticket;
    return outcome;
  }
}

// Every dossier in the list (all pages), optionally filtered as `q` does.
export async function listAll(q) {
  const items = [];
  for (let offset = 0; ; offset += 200) {
    const query = new URLSearchParams({ limit: "200", offset: String(offset) });
    if (q) query.set("q", q);
    const outcome = await request("GET", `/dossiers?${query}`);
    if (outcome.kind !== "ok") return outcome;
    items.push(...outcome.data.dossiers);
    if (!outcome.data.has_more) return { kind: "ok", data: items };
  }
}

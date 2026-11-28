// A tiny element builder. Text always goes in as text (never HTML), and only http(s) URLs
// become links: web text is untrusted.

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === "testid") element.dataset.testid = value;
    else if (name === "class") element.className = value;
    else if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name === "dataset") Object.assign(element.dataset, value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

export function safeLink(url, text, props = {}) {
  let ok = false;
  try {
    ok = ["http:", "https:"].includes(new URL(url).protocol);
  } catch {
    ok = false;
  }
  return ok
    ? h("a", { href: url, rel: "noopener noreferrer nofollow", target: "_blank", ...props }, text)
    : h("span", props, text);
}

export function replace(container, ...children) {
  container.replaceChildren(...children.flat().filter(Boolean));
}

// A state or status badge: the word is the text, CSS adds a symbol and colour per kind.
export const chip = (kind, text, props = {}) => h("span", { ...props, class: `chip ${kind}` }, text);

export const loading = (text = "Loading…") => h("p", { class: "loading", role: "status" }, text);

export function notice(kind, testid, title, detail, ...extra) {
  return h("div", { class: `notice ${kind}`, testid, role: kind === "error" ? "alert" : "status" },
    h("p", {}, h("strong", {}, title)), detail ? h("p", {}, detail) : null, ...extra);
}

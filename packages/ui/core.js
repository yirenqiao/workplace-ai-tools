// Small helpers shared by every app: texts, API calls, DOM building. No framework, no build step.
let texts = {};
export let lang = "en";

export async function loadLanguage(code) {
  const res = await fetch(`/api/locale/${encodeURIComponent(code)}`);
  texts = await res.json();
  lang = code;
  document.documentElement.lang = code;
  try { localStorage.setItem("lang", code); } catch { /* private mode */ }
}
export function savedLanguage(available) {
  let code = null;
  try { code = localStorage.getItem("lang"); } catch { /* private mode */ }
  return available.includes(code) ? code : "en";
}
export function t(key, params = {}) {
  let text = texts[key] ?? key;
  for (const [name, value] of Object.entries(params)) text = text.replaceAll(`{${name}}`, value ?? "");
  return text;
}
export const has = (key) => key in texts;

const locale = () => ({ ja: "ja-JP", zh: "zh-CN", en: "en-GB" })[lang] || lang;
export const num = (n, digits = 0) => new Intl.NumberFormat(locale(), { maximumFractionDigits: digits }).format(n);
export let currency = "GBP";
export const setCurrency = (code) => { currency = code || "GBP"; };
/** An amount in the currency of the settings (or in another one). Whole amounts are written without ".00". */
export const money = (n, code = currency) => new Intl.NumberFormat(locale(), { style: "currency", currency: code, currencyDisplay: "narrowSymbol", ...(Number.isInteger(n) ? { minimumFractionDigits: 0 } : {}) }).format(n);
export const gb = (bytes) => `${num(bytes / 1e9, 1)} GB`;
export const when = (iso) => new Intl.DateTimeFormat(locale(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
export { locale };
export const day = (iso) => new Intl.DateTimeFormat(locale(), { year: "numeric", month: "short", day: "numeric" }).format(new Date(`${iso}T00:00`));

// Some local models write 「1 泊 13,000 円」. Japanese and Chinese have no space there.
export const tidy = (text) => lang === "en" ? text : text
  .replace(/(\d) +(?=[\u3005-\u30ff\u4e00-\u9fff])/g, "$1").replace(/([\u3005-\u30ff\u4e00-\u9fff]) +(?=\d)/g, "$1");

export class ApiError extends Error {
  constructor(code, params) { super(code); this.code = code; this.params = params || {}; }
}
export const errorText = (code, params) => has(`error.${code}`) ? t(`error.${code}`, params) : t("error.unknown", { code });
/** Text in which web addresses can be pressed. */
export const withLinks = (text) => text.split(/(https:\/\/[\w./-]+\w)/).map((part, i) => i % 2 ? el("a", { href: part, target: "_blank", rel: "noopener" }, part) : part);

/** Runs calls one after the other, also when one of them fails. ``after`` runs when nothing is waiting any more, so that only the last answer is drawn. */
export function inTurn(after) {
  let last = Promise.resolve(), waiting = 0;
  return (call) => {
    waiting++;
    return (last = last.catch(() => {}).then(async () => { try { return await call(); } finally { if (!--waiting) after?.(); } }));
  };
}
const saves = new Map();          // per address: a save must not overtake the one before it
export function api(path, options = {}) {
  if (options.method !== "PUT") return request(path, options);
  if (!saves.has(path)) saves.set(path, inTurn());
  return saves.get(path)(() => request(path, options));
}
async function request(path, { method = "GET", body, form }) {
  let res;
  try {
    res = await fetch(path, { method, body: form ?? (body === undefined ? undefined : JSON.stringify(body)),
      headers: body === undefined ? {} : { "Content-Type": "application/json" } });
  } catch { throw new ApiError("server_gone"); }
  if (!res.ok) {
    let error = {};
    try { error = (await res.json()).error || {}; } catch { /* not JSON */ }
    throw new ApiError(error.code || (res.status === 422 ? "bad_input" : "unknown"), error.params || { code: res.status });
  }
  return res.json();
}

export async function* lines(path, body, signal) {
  let res;
  try {
    res = await fetch(path, { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" }, signal });
  } catch (e) { if (e.name === "AbortError") return; throw new ApiError("server_gone"); }
  if (!res.ok) throw new ApiError(res.status === 422 ? "bad_input" : "unknown", { code: res.status });
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      rest += value;
      const parts = rest.split("\n");
      rest = parts.pop();
      for (const line of parts) if (line) yield JSON.parse(line);
    }
  } catch (e) { if (e.name !== "AbortError") throw new ApiError("server_gone"); }
}

/** el("p.muted", {title: "x"}, "text", child) — text is always inserted as text, never as HTML. */
export function el(spec, props = {}, ...children) {
  const [, tag, id, classes] = spec.match(/^([a-z0-9]+)?(?:#([\w-]+))?((?:\.[\w-]+)*)$/);
  const node = document.createElement(tag || "div");
  if (id) node.id = id;
  if (classes) node.className = classes.slice(1).replaceAll(".", " ");
  if (typeof props !== "object" || props === null || props instanceof Node || Array.isArray(props)) { children.unshift(props); props = {}; }
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list" && !key.startsWith("aria")) node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

let toastTimer;
export function toast(text) {
  const box = document.getElementById("toast");
  box.textContent = text;
  box.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("on"), 4200);
}
export const report = (error) => {
  if (!(error instanceof ApiError)) console.error(error);
  toast(error instanceof ApiError ? errorText(error.code, error.params) : t("error.unknown", { code: error.name }));
};
/** Puts the stored value into a field that stays where it is. What a person is typing there, or has typed and not saved yet, is left alone. A new field in its place would lose it, with the caret and unfinished Japanese letters. */
export function fill(field, value) {
  const text = String(value ?? "");
  if (field === document.activeElement || (field.stored !== undefined && field.value !== field.stored)) { if (field.value === text) field.stored = text; return; }
  if (field.value !== text) field.value = text;
  field.stored = field.value;
}
/** Runs an action, disables the button meanwhile, shows errors in plain words. A field is not disabled: a person may go on typing in it while it is saved. */
export const act = (fn) => async (event) => {
  const at = event?.currentTarget, button = at?.matches?.("input, select, textarea") ? null : at;
  if (button) button.disabled = true;
  try { return await fn(event); } catch (e) { report(e); } finally { if (button) button.disabled = false; }
};

/** Opens a dialog; resolves with the value of the pressed button, or null when closed. */
export function dialog(title, content, buttons) {
  return new Promise((resolve) => {
    const box = el("dialog", { "aria-label": title });
    const close = (value) => { box.close(); box.remove(); resolve(value); };
    box.append(el(".stack", el("h2", title), content,
      el(".row", { style: "justify-content:flex-end" }, buttons.map((b) =>
        el(`button${b.primary ? ".primary" : ""}${b.danger ? ".danger" : ""}`, { type: "button", onclick: () => close(b.value) }, b.label)))));
    box.addEventListener("cancel", (e) => { e.preventDefault(); close(null); });
    document.body.append(box);
    box.showModal();
  });
}
export const confirmBox = (title, text, yes, danger = true) => dialog(title, el("p", text),
  [{ label: t("common.cancel"), value: false }, { label: yes, value: true, primary: !danger, danger }]);

/** A date that is typed makes another valid date with every digit. What counts is the date when the field is left (or Enter), or at once when it was chosen from the calendar. */
export function onDate(input, done) {
  let last = input.value, keys = false;
  const send = () => { if (input.validity.badInput) input.value = last; else if (input.value !== last) { last = input.value; done(input.value); } };          // half a date is no date: the one before comes back
  if (!input.max) input.max = input.type === "date" ? "9999-12-31" : "9999-12-31T23:59";          // four digits for the year, then on to the month
  input.addEventListener("focus", () => { last = input.value; });          // fill() may have put in another one
  input.addEventListener("pointerdown", () => { keys = false; });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); else if (!["Tab", "Shift", "Escape"].includes(e.key)) keys = true; });
  input.addEventListener("change", () => { if (!keys) send(); });
  input.addEventListener("blur", () => { send(); keys = false; });
  return input;
}

let pressed = false;
const calm = new Set(), release = () => { pressed = false; setTimeout(() => { for (const fn of [...calm]) { calm.delete(fn); fn(); } }); };
addEventListener("pointerdown", (e) => { pressed = !e.target.closest?.("select, input[type=date], input[type=datetime-local]"); }, true);          // these open a list of their own, and the release may never be told
for (const x of ["pointerup", "pointercancel"]) addEventListener(x, release, true);
/** Draws anew, but not between the press and the release of a mouse button: the button would be gone, and the click with it. */
export const whenCalm = (fn) => { pressed ? calm.add(fn) : fn(); };

/** Repeats fn while the page is shown. Stops by itself when the element is removed. */
export function poll(element, ms, fn) {
  const step = async () => {
    if (!element.isConnected) return;
    try { await fn(); } catch { /* the next round tries again */ }
    setTimeout(step, ms);
  };
  setTimeout(step, ms);
}

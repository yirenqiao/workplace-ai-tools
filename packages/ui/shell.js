// The frame around every app: menu, title bar, language, first start, pages by address (#name/argument).
import { act, api, el, errorText, lang, loadLanguage, report, savedLanguage, setCurrency, t } from "./core.js";
import { aiSettings, auditPage, modelsPage, savingsPage, statusChips, wizard } from "./ai.js";

const root = document.getElementById("root");
let app, languages, status, view, frameParts, turn = 0, place = 0, last = 0, moving = false;
const spots = new Map();          // how far down each place in the history was read

/** name, home, menu: [[group text or null, [page, …]], …], pages: {page: (argument) => element}, banner, settings: more panels for the settings page, under: {page without a place in the menu: the one it belongs to} */
export async function startApp(options) {
  app = options;
  try {
    languages = await api("/api/languages");
    await loadLanguage(savedLanguage(languages.map((l) => l.code)));
    const info = await api("/api/info");
    app.pages = { models: () => modelsPage(refreshStatus), savings: () => savingsPage(info.minutes), audit: auditPage, settings: () => settingsPage(info), ...app.pages(info) };
    const settings = await api("/core/settings");
    setCurrency(settings.currency);
    settings.setup_done ? frame() : showWizard();
    history.scrollRestoration = "manual";
    history.replaceState({ place: last = history.state?.place ?? 0 }, "");
    place = last;
    addEventListener("scroll", () => { if (!moving) spots.set(place, scrollY); }, { passive: true });
    addEventListener("hashchange", move);
  } catch (e) { root.replaceChildren(el(".page", el(".note.bad", errorText(e.code, e.params)))); console.error(e); }
}
export const refreshStatus = () => status.refresh();
export const reload = () => show();

function languageSelect() {
  return el("select", { "aria-label": t("common.language"), onchange: act(async (e) => { await loadLanguage(e.target.value); root.querySelector(".wizard") ? showWizard() : frame(); }) },
    languages.map((l) => el("option", { value: l.code, selected: l.code === lang }, l.name)));
}
function showWizard() {
  document.title = app.name;
  root.replaceChildren(el(".top", el("b", app.name), languageSelect()), wizard((engine) => { location.hash = engine === "auto" ? "#settings" : `#${app.home}`; frame(); }));
}
function frame() {
  status = statusChips(() => { location.hash = "#models"; });
  view = el(".page", { tabindex: -1 });
  frameParts = app.banner?.();
  root.replaceChildren(el(".app",
    el("aside.side", el(".brand", el("b", app.name), el("span", t("app.tagline"))),
      el("nav.nav", { "aria-label": t("app.menu") }, app.menu.map(([group, pages]) => [group && el("p.group", t(group)), pages.map((p) => el("a", { href: `#${p}` }, t(`nav.${p}`)))])),
      el("footer", t("app.local_only"))),
    el("main.main", el("header.top", el("h1"), el(".right", status.box, languageSelect())), frameParts, view)));
  show();
}
/** A link opens a page at its top. The back button returns to where one was reading. */
async function move() {
  moving = true;
  if (history.state?.place === undefined) history.replaceState({ place: ++last }, "");
  place = history.state.place;
  const mine = place;
  await show();
  if (mine === place) { scrollTo(0, spots.get(place) ?? 0); requestAnimationFrame(() => { moving = false; }); }
}
async function show() {
  if (!view?.isConnected) return;
  const [name, arg] = (location.hash.slice(1) || app.home).split("/");
  const page = app.pages[name] ? name : app.home;
  root.querySelectorAll(".nav a").forEach((a) => a.getAttribute("href") === `#${app.under?.[page] || page}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  root.querySelector(".top h1").textContent = t(`nav.${page}`);
  document.title = `${t(`nav.${page}`)} | ${app.name}`;
  view.replaceChildren(el("p.muted", t("common.loading")));
  const mine = ++turn;          // a slow page must not replace the one that was opened after it
  try {
    const content = await app.pages[page](arg);
    if (mine === turn) view.replaceChildren(content);
  } catch (e) { if (mine !== turn) return; report(e); view.replaceChildren(el(".note.bad", errorText(e.code, e.params))); }
}
async function settingsPage(info) {
  return el(".stack", { style: "gap:16px" }, await aiSettings(refreshStatus), await app.settings?.(),
    el("section.panel", el("h2", t("common.language")), el(".row", languageSelect()), el("p.small.muted", { style: "margin-top:8px" }, t("settings.language_text"))),
    el("section.panel", el("h2", t("settings.data")), el("p", t("settings.data_text")), el("p.small", { style: "font-family:var(--mono);overflow-wrap:anywhere;margin-top:6px" }, info.data_dir),
      el(".row", { style: "margin-top:12px" }, el("button", { type: "button", onclick: act(async () => { await api("/core/settings", { method: "PUT", body: { setup_done: false } }); showWizard(); }) }, t("settings.again")))));
}

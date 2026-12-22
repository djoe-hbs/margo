// Margo 1.3.1 – front end (pywebview js_api bridge). Motion and sound: fx.js
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// make invisible characters visible in previews
const vis = (s) => esc(s)
  .replace(/ /g, '<span class="ws">&#8201;</span>')
  .replace(/ /g, '<span class="ws">&nbsp;</span>')
  .replace(/\t/g, '<span class="ws">⇥</span>');

const MODE_LABEL = { AUTO: "Auto", CONFIRM: "Ask", FLAG: "Query" };
const MODE_TEXT = {
  AUTO: "Fixes every occurrence for you as a tracked change. Nothing to click; you can still reject any change in Word.",
  CONFIRM: "Usually right, but worth a look: the change is marked Check in the review list. With “Ask when unsure”, Margo stops and shows it to you first.",
  FLAG: "Doesn't change the text. It adds a query to the author as a Word comment, which you can accept, edit or reject in the review list.",
};
const actLabel = (r) => !r.act || r.act === "–" ? "Copyedit check" : r.act === "SS" ? "Style sheet" : r.act === "JS" ? "Job specs" : r.act === "PB" ? "Project brief" : "ACT " + r.act;

let RULES = [];
let selected = new Set();
let openGroups = new Set();
let counts = {};
let logLen = 0;
let pending = null;
let wasBusy = false;
let lastJob = null;          // "scan" | "run"
let hasDoc = false;
let modeFilter = "";         // "" | "AUTO" | "CONFIRM" | "FLAG"
let hitsOnly = false;        // only the rules that found something in the last preview or run
let conLast = 0;             // last console line number received
let conUnseen = 0;
let AI = null;               // AI assist state from Python (never contains keys)

const api = () => window.pywebview.api;
window.addEventListener("pywebviewready", init);

/* ------------------------------------------------------------ theme */
function setTheme(t, persist = true) {
  t = t === "dark" ? "dark" : "light";
  if (persist && document.documentElement.getAttribute("data-theme") !== t) return FX.reveal(() => applyTheme(t, true));
  applyTheme(t, persist);
}
function applyTheme(t, persist) {
  const root = document.documentElement;
  if (persist && root.getAttribute("data-theme") !== t && !root.classList.contains("vt")) {
    document.body.classList.add("theming");            // smooth cross-fade only on user switches
    clearTimeout(setTheme.timer);
    setTheme.timer = setTimeout(() => document.body.classList.remove("theming"), 400);
  }
  root.setAttribute("data-theme", t);
  document.querySelectorAll("#themeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.v === t));
  if (persist && window.pywebview) api().save_prefs({ theme: t });
}
function saveGroups() { api().save_prefs({ open_groups: [...openGroups] }); }
setTheme("light", false);

/* ------------------------------------------------------------ init */
async function init() {
  const d = await api().get_init();
  if (d.theme) setTheme(d.theme, false);
  fillDocs(d.docs, d.active);
  $("profile").innerHTML = d.profiles.map((p) => `<option ${p === d.profile ? "selected" : ""}>${esc(p)}</option>`).join("");
  showProfileInfo(d.profile_info);
  $("author").value = d.author || "CE";
  if (d.app) {
    document.title = `${d.app.name} ${d.app.version}`;
    $("appName").textContent = d.app.name;
    $("appVer").textContent = `v${d.app.version}`;
    $("appSub").textContent = `${d.app.tagline} · ${d.app.guidelines}`;
    $("aboutLine").textContent = `${d.app.name} ${d.app.version} · ${d.app.guidelines}`;
  }
  if (d.ai) renderAI(d.ai);
  const o = d.options || {};
  setAsk(["after", "smart", "all"].includes(o.mode) ? o.mode : "after");
  $("optQueries").checked = !o.skip_queries;
  RULES = d.rules;
  if (Array.isArray(d.open_groups)) d.open_groups.forEach((g) => openGroups.add(g));
  else if (RULES.length) openGroups.add(RULES[0].group);   // first launch: show one group
  setSelection(d.selected);
  (d.nav_closed || []).forEach((x) => navClosed.add(x));
  sidePref = !!d.sidebar_rail;
  rvGrouped = d.rv_group !== false;
  applySide();
  renderRules();
  bind();
  FX.init({ motion: d.motion, sound: d.sound });
  bindFeel();
  Focus.bind(); Palette.bind(); Ask.bind();
  ["pointerover", "pointerleave"].forEach((n) => $("nav").addEventListener(n, treeHover));
  if (d.demo_ui) {
    if (d.demo_ui.drawer) openDrawer();
    if (d.demo_ui.tab) showTab(d.demo_ui.tab);
    if (d.demo_ui.skip) setTimeout(() => askSkip("skip"), 1500);
  }
  setInterval(poll, 250);
  setInterval(autoRefreshDocs, 4000);
  if (d.open_info) setTimeout(() => openInfo(d.open_info), 400);
}

function showProfileInfo(p) {
  const name = $("profile").value.replace(/\.ya?ml$/i, "").replace(/_/g, " ");
  $("navProfile").textContent = name || "Title profile";
  $("btnNavProfile").title = `Title profile: ${name || "none"} (click to switch)`;
  if (!p) return;
  const bits = [p.language && p.language.toUpperCase(), p.spelling, (p.subject || []).join(", "), p.color && `colour ${p.color}`].filter(Boolean);
  $("profileInfo").textContent = bits.join(" · ");
}

function fillDocs(docs, active) {
  hasDoc = docs.length > 0;
  const cur = $("doc").value;
  $("doc").innerHTML = hasDoc
    ? docs.map((x) => `<option value="${esc(x.full)}" ${(cur ? x.full === cur : x.full === active) ? "selected" : ""}>${esc(x.name)}</option>`).join("")
    : `<option value="">No Word document open</option>`;
  $("docDot").classList.toggle("ok", hasDoc);
  $("noDoc").classList.toggle("hidden", hasDoc);
  updateButtons();
}

async function refreshDocs(animate) {
  if (animate) { const b = $("btnDocs"); b.classList.remove("spin"); void b.offsetWidth; b.classList.add("spin"); }
  const d = await api().refresh_docs();
  fillDocs(d.docs, d.active);
  if (animate) toast(hasDoc ? `${d.docs.length} document${d.docs.length > 1 ? "s" : ""} found` : "No Word document open yet", hasDoc ? "doc" : "nodoc");
}
async function autoRefreshDocs() { if (!wasBusy && !hasDoc) refreshDocs(false); }

/* ------------------------------------------------------------ rules */
function setSelection(list) {
  selected = new Set(list || RULES.filter((r) => r.applicable && r.default).map((r) => r.id));
  for (const r of RULES) if (!r.applicable) selected.delete(r.id);
}

let saveTimer = null;
function saveSelection() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => api().save_prefs({ selected: [...selected] }), 600);
}

function renderRules() {
  const f = $("filter").value.trim().toLowerCase();
  if (hitsOnly && !anyHits()) hitsOnly = false;
  renderNav();
  const filtering = !!(f || modeFilter || hitsOnly || nav.startsWith("g:"));
  const groups = {};
  RULES.forEach((r) => (groups[r.group] = groups[r.group] || []).push(r));
  let html = "";
  const order = navGroups().filter(inNav);
  for (const g of order) {
    const rs = groups[g];
    const shown = rs.filter((r) => (!f || `${r.id} ${r.title} ${r.text} ${r.act}`.toLowerCase().includes(f)) &&
      (!modeFilter || r.mode === modeFilter) && (!hitsOnly || counts[r.id] > 0));
    if (!shown.length) continue;
    const open = filtering || openGroups.has(g);
    const gh = shown.reduce((a, r) => a + (counts[r.id] > 0 ? counts[r.id] : 0), 0);
    html += `<div class="group ${open ? "open" : ""}" data-g="${esc(g)}">
      <div class="ghead">
        <span class="switch"><input type="checkbox" class="gcheck"><i></i></span>
        <span class="gname">${esc(g)}</span>
        ${gh ? `<span class="ghits">${gh}</span>` : ""}
        <span class="gcount"></span>
        <svg class="chev" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg>
      </div>
      <div class="gbody"><div>`;
    for (const r of shown) {
      const c = counts[r.id];
      html += `<div class="rule ${r.applicable ? "" : "na"}" data-id="${esc(r.id)}">
          <span class="switch"><input type="checkbox" data-id="${esc(r.id)}" ${selected.has(r.id) ? "checked" : ""} ${r.applicable ? "" : "disabled"}><i></i></span>
          <span class="rt">${esc(r.title)}<span class="rid">${r.ai ? '<span class="ai-mini">${ICON("gem")} Gemini</span> ' : ""}<b>${esc(actLabel(r))}</b>${r.applicable ? "" : r.ai ? " · turn on AI assist in Settings" : " · not for this title"}${r.text ? " · " + esc(r.text) : ""}</span></span>
          <span class="hits ${c ? "" : "zero"}" data-hits="${esc(r.id)}">${c === undefined ? "" : c < 0 ? "!" : c}</span>
          <i class="tag ${r.mode}">${MODE_LABEL[r.mode] || r.mode}</i>
          <button class="info-btn" data-info="${esc(r.id)}" aria-label="About this rule">i</button>
        </div>`;
    }
    html += `</div></div></div>`;
  }
  $("rules").innerHTML = html || `<p class="muted" style="text-align:center;padding:30px 0">${f ? `No rule matches “${esc(f)}”` : "No rules to show"}${f && (modeFilter || hitsOnly) ? " with this filter" : ""}.</p>`;
  updateFilters();

  document.querySelectorAll(".group").forEach((gEl) => {
    const g = gEl.dataset.g;
    const gc = gEl.querySelector(".gcheck");
    const boxes = [...gEl.querySelectorAll(".rule input:not(:disabled)")];
    const upd = () => {
      const n = boxes.filter((b) => b.checked).length;
      gc.checked = n === boxes.length && n > 0;
      gc.indeterminate = n > 0 && n < boxes.length;
      gEl.querySelector(".gcount").textContent = `${n}/${boxes.length}`;
    };
    gc.addEventListener("click", (e) => {
      e.stopPropagation();
      boxes.forEach((b) => { b.checked = gc.checked; gc.checked ? selected.add(b.dataset.id) : selected.delete(b.dataset.id); });
      upd(); selectionChanged();
    });
    gc.parentElement.addEventListener("click", (e) => e.stopPropagation());
    gEl.querySelector(".ghead").addEventListener("click", () => {
      if (nav.startsWith("g:")) return;      // the only category shown: stays open
      gEl.classList.toggle("open");
      if (filtering) return;        // a filter opens every category: don't remember that
      gEl.classList.contains("open") ? openGroups.add(g) : openGroups.delete(g);
      saveGroups();
    });
    gEl.querySelectorAll(".rule").forEach((row) => {
      const box = row.querySelector("input");
      const toggle = () => { box.checked ? selected.add(box.dataset.id) : selected.delete(box.dataset.id); upd(); selectionChanged(); };
      box.addEventListener("change", toggle);
      row.querySelector(".info-btn").addEventListener("click", (e) => { e.stopPropagation(); openInfo(row.dataset.id); });
      row.addEventListener("click", (e) => { if (e.target === box || box.disabled) return; box.checked = !box.checked; toggle(); });
    });
    upd();
  });
  selectionChanged(true);
}

function selectionChanged(noSave) {
  const n = selected.size;
  const total = RULES.filter((r) => r.applicable).length;
  $("selSummary").textContent = `${n} of ${total} rules selected`;
  $("runLabel").textContent = n ? `Apply ${n} rule${n > 1 ? "s" : ""}` : "Select some rules";
  updateButtons();
  if (!noSave) saveSelection();
}

const anyHits = () => RULES.some((r) => counts[r.id] > 0);
function updateFilters() {
  document.querySelectorAll("#modeFilters button").forEach((b) => {
    const on = b.dataset.m === "hits" ? hitsOnly : modeFilter === b.dataset.m;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on);
  });
  const n = RULES.filter((r) => counts[r.id] > 0).length;
  $("hitsFilter").classList.toggle("hidden", !n);
  $("hitsCount").textContent = n;
}

function updateButtons() {
  $("btnRun").disabled = wasBusy || rvBusy || !hasDoc || selected.size === 0;
  $("btnScan").disabled = wasBusy || rvBusy || !hasDoc;
  $("btnValidate").disabled = wasBusy || !hasDoc;
  $("btnAsk").disabled = wasBusy || rvBusy || !hasDoc;
}

/* ------------------------------------------------------------ sidebar */
const NAV_ICONS = {
  all: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8"/>',
  text: '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
  structure: '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M4 9.5h16M10 9.5V20"/>',
  subjects: '<path d="M9.5 3.5h5M10.5 3.5V9L5 18.3A1.5 1.5 0 0 0 6.3 20.5h11.400a1.5 1.5 0 0 0 1.3-2.2L13.5 9V3.5M7.8 14.5h8.4"/>',
  refs: '<path d="M4 5.5c3-1 5.5-.8 8 1 2.5-1.8 5-2 8-1V18c-3-1-5.5-.8-8 1-2.5-1.8-5-2-8-1zM12 6.5V19"/>',
  lang: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c3 3 3 14 0 17M12 3.5c-3 3-3 14 0 17"/>',
  ai: '<path d="M12 4l1.8 5.2L19 11l-5.2 1.8L12 18l-1.8-5.2L5 11l5.2-1.8zM18.5 16.5v4M16.5 18.5h4"/>',
  other: '<path d="M5 7h14M5 12h14M5 17h9"/>',
};
// sidebar sections, by the number in front of the category name; other categories get a row of their own
const groupNum = (g) => { const m = g.match(/^(\d+(?:\.\d+)?)/); return m ? parseFloat(m[1]) : 1000; };
const SECTIONS = [
  { id: "text", name: "Text", has: (g) => groupNum(g) < 7 },
  { id: "structure", name: "Structure", has: (g) => (groupNum(g) >= 7 && groupNum(g) < 14) || /^Opener/.test(g) },
  { id: "subjects", name: "Subjects", has: (g) => groupNum(g) >= 14 && groupNum(g) < 15 },
];
const navLabel = (g) => g.replace(/^[\d.–-]+\s+/, "").replace(/\s*\(.*\)$/, "").replace(" & protected terms", "");
const groupIcon = (g) => (groupNum(g) === 15 ? "refs" : /^German/.test(g) ? "lang" : /^AI/.test(g) ? "ai" : "other");
let nav = "all";                       // "all" | "s:<section>" | "g:<category>"
let navClosed = new Set();             // sections folded in the sidebar
let sidePref = false, sideNarrow = false, sidePeek = false;

function navGroups() {
  return [...new Set(RULES.map((r) => r.group))].sort((a, b) => groupNum(a) - groupNum(b));
}
function inNav(g) {
  if (nav === "all") return true;
  if (nav.startsWith("g:")) return nav.slice(2) === g;
  const s = SECTIONS.find((x) => x.id === nav.slice(2));
  return !!s && s.has(g);
}
/* Sidebar tree: one path per sub-category. A drop of ink runs along each in turn; the chosen one, or the one under the
   pointer, is drawn in full. */
function treeLines(n, on) {
  const d = (i) => `M2 0V${i * 28 + 7}q0 7 7 7h7`;
  const each = (cls, f = () => "") => Array.from({ length: n }, (_, i) => `<path pathLength="100" class="${cls}${f(i)}" d="${d(i)}" style="--i:${i}"/>`).join("");
  return `<svg class="tree" viewBox="0 0 18 ${n * 28}" preserveAspectRatio="none" aria-hidden="true">${each("base")}${each("run")}${each("lit", (i) => (i === on ? " on" : ""))}</svg>`;
}
function treeHover(e) {
  const kid = e.type === "pointerover" ? e.target.closest(".nav-kid") : null;
  document.querySelectorAll("#nav .tree .at").forEach((p) => p.classList.remove("at"));
  if (kid) { const box = kid.parentElement; box.querySelectorAll(".lit")[[...box.querySelectorAll(".nav-kid")].indexOf(kid)]?.classList.add("at"); }
}
function renderNav() {
  const groups = navGroups();
  if (nav.startsWith("g:") && !groups.includes(nav.slice(2))) nav = "all";
  const hits = (gs) => RULES.reduce((a, r) => a + (gs.includes(r.group) && counts[r.id] > 0 ? counts[r.id] : 0), 0);
  const badge = (gs) => { const n = hits(gs); return n ? `<span class="ghits">${n}</span>` : ""; };
  const row = (id, icon, name, gs, extra = "", cls = "") =>
    `<button class="nav-item ${nav === id ? "on" : ""} ${cls}" data-nav="${esc(id)}" title="${esc(name)}" ${nav === id ? 'aria-current="page"' : ""} ${extra ? `aria-expanded="${cls.includes("open")}"` : ""}>
      <svg viewBox="0 0 24 24">${NAV_ICONS[icon]}</svg><span class="nl">${esc(name)}</span>${badge(gs)}${extra}</button>`;
  let html = row("all", "all", "All rules", groups);
  const placed = new Set();
  for (const g of groups) {
    if (placed.has(g)) continue;
    const s = SECTIONS.find((x) => x.has(g));
    if (!s) { html += row("g:" + g, groupIcon(g), navLabel(g), [g]); continue; }
    const kids = groups.filter(s.has);
    kids.forEach((k) => placed.add(k));
    const open = !navClosed.has(s.id);
    const within = kids.some((k) => nav === "g:" + k);
    html += row("s:" + s.id, s.id, s.name, open ? [] : kids, '<svg class="nchev" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg>', (open ? "open " : "") + (within ? "within" : ""));
    if (open) html += `<div class="nav-kids">` + treeLines(kids.length, kids.findIndex((k) => nav === "g:" + k)) + kids.map((k) => `<button class="nav-kid ${nav === "g:" + k ? "on" : ""}" data-nav="${esc("g:" + k)}" title="${esc(k)}" ${nav === "g:" + k ? 'aria-current="page"' : ""}><span class="nl">${esc(navLabel(k))}</span>${badge([k])}</button>`).join("") + `</div>`;
  }
  const box = $("nav"), focused = box.contains(document.activeElement) ? document.activeElement.dataset.nav : null;
  box.innerHTML = html;
  if (focused) [...box.querySelectorAll("[data-nav]")].find((b) => b.dataset.nav === focused)?.focus();
  const sec = SECTIONS.find((x) => "s:" + x.id === nav);
  $("navTitle").textContent = nav === "all" ? "All rules" : sec ? sec.name : navLabel(nav.slice(2));
}
function navClick(e) {
  const b = e.target.closest("[data-nav]");
  if (!b) return;
  const id = b.dataset.nav, sec = id.startsWith("s:") ? id.slice(2) : "";
  const rail = $("sidebar").classList.contains("rail");
  if (sec && !rail && (e.target.closest(".nchev") || nav === id)) {      // fold or unfold only
    navClosed.has(sec) ? navClosed.delete(sec) : navClosed.add(sec);
    api().save_prefs({ nav_closed: [...navClosed] });
    renderNav();
    return;
  }
  if (sec && navClosed.delete(sec)) api().save_prefs({ nav_closed: [...navClosed] });
  setNav(id);
}
function setNav(id) {
  nav = id;
  $("filter").value = "";
  renderRules();
  $("rules").scrollTop = 0;
}
function applySide() {
  sideNarrow = window.innerWidth < 1020;                                 // small window: icons only, unless opened
  if (!sideNarrow) sidePeek = false;
  $("sidebar").classList.toggle("rail", sideNarrow ? !sidePeek : sidePref);
}
function toggleSide() {
  if (sideNarrow) sidePeek = !sidePeek;
  else { sidePref = !sidePref; api().save_prefs({ sidebar_rail: sidePref }); }
  applySide();
  $($("sidebar").classList.contains("rail") ? "btnSideOpen" : "btnSide").focus();
}

/* ------------------------------------------------------------ sounds and animations */
function bindFeel() {
  const show = () => {
    $("optMotion").checked = FX.motion; $("optSound").checked = FX.sound;
    $("btnSound").classList.toggle("muted-snd", !FX.sound); $("btnSound").setAttribute("aria-pressed", FX.sound);
  };
  const sound = (on) => { FX.setSound(on); show(); api().save_prefs({ sound: on }); };
  $("btnSound").onclick = () => sound(!FX.sound);
  $("optSound").onchange = () => sound($("optSound").checked);
  $("optMotion").onchange = () => { FX.setMotion($("optMotion").checked); api().save_prefs({ motion: $("optMotion").checked }); };
  show();
}

/* ------------------------------------------------------------ options */
function setAsk(v) {
  document.querySelectorAll("#askMode button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
  runMini();
}
function opts() {
  const v = document.querySelector("#askMode button.on")?.dataset.v || "after";
  return { mode: v, after: v === "after", review_all: v === "all", accept_all: v === "after", skip_queries: !$("optQueries").checked };
}

/* ------------------------------------------------------------ events */
function bind() {
  $("btnTheme").onclick = () => setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
  document.querySelectorAll("#themeSeg button").forEach((b) => (b.onclick = () => setTheme(b.dataset.v)));
  $("btnSettings").onclick = openDrawer;
  $("btnCloseDrawer").onclick = closeDrawer;
  $("scrim").onclick = closeDrawer;
  $("btnDocs").onclick = () => refreshDocs(true);
  $("btnDocs2").onclick = () => refreshDocs(true);

  $("filter").addEventListener("input", () => { nav = "all"; renderRules(); });     // search looks in every category
  $("nav").onclick = navClick;
  $("btnSide").onclick = $("btnSideOpen").onclick = toggleSide;
  window.addEventListener("resize", applySide);
  $("btnNavProfile").onclick = () => { openDrawer(); $("profile").focus(); };
  document.querySelectorAll("#modeFilters button").forEach((b) => (b.onclick = () => {
    if (b.dataset.m === "hits") { hitsOnly = !hitsOnly; if (hitsOnly) nav = "all"; }
    else modeFilter = modeFilter === b.dataset.m ? "" : b.dataset.m;
    renderRules();
    $("rules").scrollTop = 0;
  }));
  bindReview();
  $("btnAll").onclick = () => { setSelection(RULES.filter((r) => r.applicable).map((r) => r.id)); renderRules(); saveSelection(); };
  $("btnNone").onclick = () => { selected.clear(); renderRules(); saveSelection(); };
  $("btnDefault").onclick = () => { setSelection(null); renderRules(); saveSelection(); };

  $("profile").onchange = async () => {
    const d = await api().set_profile($("profile").value);
    RULES = d.rules; counts = {};
    for (const r of RULES) if (!r.applicable) selected.delete(r.id);
    showProfileInfo(d.profile_info);
    renderRules();
    toast(`Profile “${$("profile").value}” loaded`, "book");
  };
  $("btnProfile").onclick = () => api().open_profile();
  $("author").addEventListener("change", () => api().save_prefs({ author: $("author").value }));
  $("btnLogs").onclick = () => api().open_logs();
  bindConsole();
  bindAI();
  $("miClose").onclick = closeInfo;
  $("miDone").onclick = closeInfo;
  $("infoOverlay").addEventListener("mousedown", (e) => { if (e.target.id === "infoOverlay") closeInfo(); });
  $("miUse").onchange = () => {
    const id = $("infoOverlay").dataset.id;
    const box = document.querySelector(`.rule input[data-id="${CSS.escape(id)}"]`);
    if (box) { box.checked = $("miUse").checked; box.dispatchEvent(new Event("change")); }
    else { $("miUse").checked ? selected.add(id) : selected.delete(id); selectionChanged(); }
  };
  $("rvWhy").onclick = () => pending && openInfo(pending.rule);

  document.querySelectorAll("#askMode button").forEach((b) => (b.onclick = () => { setAsk(b.dataset.v); api().save_prefs({ options: opts() }); }));
  $("optQueries").onchange = () => api().save_prefs({ options: opts() });

  $("btnScan").onclick = async () => {
    lastJob = "scan";
    const ids = selected.size ? [...selected] : RULES.filter((r) => r.applicable).map((r) => r.id);
    await api().scan($("doc").value, ids);
  };
  $("btnRun").onclick = async () => {
    lastJob = "run";
    runOpen = false;
    await api().run($("doc").value, [...selected], opts(), $("author").value);
  };
  $("btnStop").onclick = () => api().stop();
  bindValidate();

  // review
  $("bAccept").onclick = () => decide("accept");
  $("bSkip").onclick = () => askSkip("skip");
  $("bAll").onclick = () => decide("all");
  $("bSkipRule").onclick = (e) => { e.stopPropagation(); closeMenu(); askSkip("skip_rule"); };
  $("skYes").onclick = () => { const a = skipAction; closeSkip(); if (a) decide(a); };
  $("skNo").onclick = () => closeSkip();
  $("skipOverlay").addEventListener("click", (e) => { if (e.target === $("skipOverlay")) closeSkip(); });
  $("bStop").onclick = () => { closeMenu(); api().stop(); };
  $("bMore").onclick = (e) => {
    e.stopPropagation();
    if (!$("moreMenu").classList.toggle("hidden")) { FX.origin($("moreMenu"), $("bMore")); FX.play("open"); }
  };
  document.addEventListener("click", closeMenu);
  $("bEdit").onclick = () => {
    const box = $("rvEditBox");
    if (box.classList.contains("hidden")) {
      box.classList.remove("hidden");
      $("rvEdit").value = pending && pending.new != null ? pending.new : pending ? pending.old : "";
      $("rvEdit").focus(); $("rvEdit").select();
      $("bEdit").innerHTML = "Use my text";
    } else decide("edit");
  };
  $("rvEdit").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); decide("edit"); } });

  document.addEventListener("keydown", (e) => {
    if (Ask.key(e)) return;
    if (!$("valOverlay").classList.contains("hidden")) { valKeys(e); return; }
    if (skipAction) {                         // skip confirmation open: it owns the keyboard
      const k = e.key.toLowerCase();
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeSkip(); }
      else if (e.key === "Enter" || k === "s") {
        e.preventDefault();
        if (document.activeElement === $("skNo")) closeSkip(); else $("skYes").click();
      }
      return;
    }
    if (Palette.key(e) || Focus.key(e)) return;
    const typing = /^(input|textarea|select)$/i.test(e.target.tagName || "") && e.target.type !== "checkbox";
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); Palette.open(); return; }
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z" && !typing && !pending && rvUndo()) { e.preventDefault(); return; }
    if (e.key === "Escape") { closeInfo(); closeDrawer(); closeMenu(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") { e.preventDefault(); $("filter").focus(); $("filter").select(); return; }
    if (!pending && rvKeys(e)) return;
    if (!pending || !$("infoOverlay").classList.contains("hidden") || $("drawer").classList.contains("open")) return;
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    const k = e.key.toLowerCase();
    if (e.key === "Enter") { e.preventDefault(); decide("accept"); }
    else if (k === "s") { e.preventDefault(); askSkip("skip"); }
    else if (k === "e") $("bEdit").click();
    else if (k === "a") decide("all");
  });
}

/* ------------------------------------------------------------ rule info overlay */
function openInfo(id) {
  const r = RULES.find((x) => x.id === id);
  if (!r) return;
  const ov = $("infoOverlay");
  ov.dataset.id = id;
  $("miEyebrow").innerHTML = `<span class="pill">${esc(actLabel(r))}</span><span>${esc(r.group)}</span>`;
  $("miTitle").textContent = r.title;
  $("miText").textContent = r.text || "—";
  $("miMode").className = "tag big " + r.mode;
  $("miMode").textContent = MODE_LABEL[r.mode] || r.mode;
  $("miModeText").textContent = MODE_TEXT[r.mode] || "";
  const c = counts[id];
  $("miFound").classList.toggle("hidden", !(c > 0));
  if (c > 0) $("miFound").textContent = `Found ${c} place${c > 1 ? "s" : ""} in this document in the last preview.`;
  $("miNA").classList.toggle("hidden", r.applicable);
  if (!r.applicable) $("miNA").textContent = `Not used for this title (${r.why}).`;
  $("miUse").checked = selected.has(id);
  $("miUse").disabled = !r.applicable;
  $("miUseRow").style.opacity = r.applicable ? "" : ".5";
  ov.classList.remove("hidden");
  const m = $("infoModal"); m.style.animation = "none"; FX.origin(m); void m.offsetWidth; m.style.animation = "";
  $("miDone").focus();
}
function closeInfo() { $("infoOverlay").classList.add("hidden"); }

let aiTimer = null;
function openDrawer() {
  $("drawer").classList.add("open"); $("scrim").classList.remove("hidden");
  aiCall("ai_get");
  clearInterval(aiTimer);
  aiTimer = setInterval(() => { if (AI && AI.keys.some((k) => k.state === "limited")) aiCall("ai_get"); }, 3000);
}
function closeDrawer() { $("drawer").classList.remove("open"); $("scrim").classList.add("hidden"); clearInterval(aiTimer); }
function closeMenu() { $("moreMenu").classList.add("hidden"); }

/* ------------------------------------------------------------ review */
function decide(action) {
  if (!pending) return;
  closeMenu();
  const d = { action };
  if (action === "edit") d.text = $("rvEdit").value;
  const q = $("rvQuery").value.trim();
  if (pending.mode === "FLAG") d.query = q;
  else if (q) d.add_query = q;
  pending = null;
  hideReview();
  api().decide(d);
}

/* ------------------------------------------------------------ skip confirmation */
let skipAction = null;
function askSkip(action) {
  if (!pending) return;
  const p = pending;
  const isQ = p.mode === "FLAG";
  const hasChange = p.new != null && p.new !== p.old;
  skipAction = action;
  $("skEyebrow").innerHTML = `<span class="pill">${esc(p.act && p.act !== "–" ? "ACT " + p.act : p.rule)}</span><span>${esc(p.title)}</span>`;
  const left = Math.max(1, (p.count || 1) - (p.index || 1) + 1);
  const ch = $("skChange");
  if (action === "skip_rule") {
    $("skTitle").textContent = "Skip the rest of this rule?";
    $("skText").textContent = `The remaining ${left === 1 ? "item" : left + " items"} from this rule (including this one) won't be ` +
      `applied. Margo moves on to the next rule. You can run the rule again later.`;
    $("skYes").textContent = left === 1 ? "Skip it" : `Skip ${left} items`;
    ch.classList.add("hidden");
  } else {
    $("skTitle").textContent = isQ && !hasChange ? "Skip this query?" : "Skip this change?";
    $("skText").textContent = isQ && !hasChange
      ? "The query won't be added to the document."
      : "The text stays as it is" + (isQ ? " and no query is added." : ".") + " You can still change it by hand in Word.";
    $("skYes").textContent = "Skip";
    let html = "";
    if (hasChange) html = `<del>${vis(p.old) || "∅"}</del><span class="arrow">→</span><ins>${vis(p.new) || "(delete)"}</ins>`;
    else if (isQ && p.query) html = esc(p.query);
    else if (p.fmt) html = `${vis(p.old)} <span class="muted">(${esc(p.fmt)})</span>`;
    ch.innerHTML = html;
    ch.classList.toggle("hidden", !html);
  }
  $("skipOverlay").classList.remove("hidden");
  $("skYes").focus();
}
function closeSkip() {
  if (!skipAction) return;
  skipAction = null;
  $("skipOverlay").classList.add("hidden");
  if (pending && !$("review").classList.contains("hidden")) $("bAccept").focus();
}

function hideReview() {
  closeSkip();
  $("review").classList.add("hidden");
  $("runCard").classList.remove("hidden");
}

function showPending(p) {
  pending = p;
  const isQ = p.mode === "FLAG";
  const hasChange = p.new != null && p.new !== p.old;
  const r = $("review");
  r.className = "card review-card " + p.mode;
  $("rvMode").className = "tag big " + p.mode;
  $("rvMode").textContent = isQ ? "Query" : "Check";
  $("rvAi").classList.toggle("hidden", !p.ai);
  $("rvTitle").textContent = p.title;
  $("rvMeta").textContent = `Paragraph ${p.para}${p.style ? " · " + p.style : ""}`;
  $("rvCount").textContent = `${p.index} / ${p.count}`;
  $("rvAct").textContent = p.act && p.act !== "–" ? `ACT ${p.act}` : "";
  $("rvCtx").innerHTML = vis(p.context.before) + "<mark>" + (vis(p.context.match) || "&#8203;") + "</mark>" + vis(p.context.after);
  let ch = "";
  if (hasChange) ch = `<del>${vis(p.old) || "∅"}</del><span class="arrow">→</span><ins>${vis(p.new) || "(delete)"}</ins>`;
  if (p.fmt) ch += `<span class="fmt">${esc(p.fmt.replace(/=on/g, " on").replace(/=off/g, " off"))}</span>`;
  $("rvChange").innerHTML = ch;
  $("rvChange").classList.toggle("hidden", !ch);
  $("rvNote").textContent = p.note || "";
  $("rvEditBox").classList.add("hidden");
  $("bEdit").innerHTML = "Edit <kbd>E</kbd>";
  $("rvQueryLabel").textContent = isQ ? "Query for the author (you can edit it)" : "Add a query for the author (optional)";
  $("rvQuery").value = isQ ? (p.query || "") : "";
  $("rvQuery").placeholder = isQ ? "" : "Leave empty for no query";
  $("bAccept").innerHTML = (isQ ? (hasChange ? "Apply + add query" : "Add query") : "Accept") + " <kbd>Enter</kbd>";
  $("bAll").innerHTML = (isQ ? "Add all queries of this rule" : "Accept all of this rule") + " <kbd>A</kbd>";
  $("bEdit").classList.toggle("hidden", p.old === "" && !hasChange);
  $("runCard").classList.add("hidden");
  r.classList.remove("hidden");
  // replay entrance animation
  r.style.animation = "none"; void r.offsetWidth; r.style.animation = "";
  $("bAccept").focus();
}

/* ------------------------------------------------------------ polling */
async function poll() {
  let s;
  try { s = await api().poll(logLen, conLast, rvRun, rvVer); } catch (e) { return; }
  if (s.console && s.console.length) addConsole(s.console);
  const busy = !!s.busy;

  // progress
  const from = busy !== !$("progressWrap").classList.contains("hidden") ? $(busy ? "btnRun" : "progressWrap").getBoundingClientRect() : null;
  $("progressWrap").classList.toggle("hidden", !busy);
  $("progressWrap").classList.toggle("waiting", !!s.pending);
  $("actionInfo").classList.toggle("hidden", busy);
  $("runButtons").classList.toggle("hidden", busy);
  if (busy) {
    $("statusText").textContent = s.pending ? "Waiting for your answer" : s.message || "Working…";
    const [i, n] = s.progress || [0, 0];
    $("pct").textContent = n ? `${Math.round((100 * i) / n)}%` : "";
    $("barFill").style.width = n ? `${Math.round((100 * i) / n)}%` : "8%";
  }
  if (from && busy) { FX.morph(from, $("progressWrap")); FX.play("run"); }
  if (!busy && s.message) {
    $("statusLine").textContent = $("statusLine").title = s.message;
    $("statusLine").classList.toggle("err", s.status === "error");
  }

  // counts from a scan
  if (s.counts && JSON.stringify(s.counts) !== JSON.stringify(counts)) {
    counts = { ...s.counts };
    updateCounts();
  }

  // pauses
  if (s.pending && (!pending || pending.index !== s.pending.index || pending.rule !== s.pending.rule)) showPending(s.pending);
  if (!s.pending && pending && !busy) { pending = null; hideReview(); }
  if (!busy && !$("review").classList.contains("hidden") && !s.pending) hideReview();

  // feed
  if (s.log_len) logLen = s.log_len;
  rvReceive(s.review);
  if (rvBusy !== !!s.rv_busy) { rvBusy = !!s.rv_busy; if (!rvBusy) { $("rvHint").textContent = ""; rvPump(); } updateButtons(); rvRender(); }
  if (rvBusy) { rvIdle = 0; const p = s.rv_progress; if (p && p[1] > 3) $("rvHint").textContent = `Word: ${p[0]} of ${p[1]}`; }
  else if (++rvIdle >= 2 && !rvQ.length) {                  // Word is done: whatever still waits was not carried out
    let left = false; RV.forEach((x) => { if (x.wait !== undefined) { delete x.wait; left = true; } });
    if (left) rvRender();
  }
  if (s.rv_note && s.rv_note.n !== rvNote) {
    rvNote = s.rv_note.n;
    const { done, failed, error, edit, undo } = s.rv_note;
    if (error || failed) toast(error || (edit ? "Your edit could not be made. The card says why." : `${failed} ${failed === 1 ? "item" : "items"} could not be ${undo ? "put back" : "rejected"}. The card says why.`), "warn", true);
  }

  valPoll(s, busy);
  Ask.poll(s, busy);

  // transitions
  if (wasBusy && !busy) finished(s);
  if (busy !== wasBusy) { wasBusy = busy; updateButtons(); rvRender(); }
}

function updateCounts() {
  // in-place update (no re-render: keeps scroll position and avoids flicker during a run)
  document.querySelectorAll("[data-hits]").forEach((el) => {
    const c = counts[el.dataset.hits];
    el.textContent = c === undefined ? "" : c < 0 ? "!" : c;
    el.classList.toggle("zero", !c);
  });
  document.querySelectorAll(".group").forEach((gEl) => {
    const ids = [...gEl.querySelectorAll(".rule")].map((r) => r.dataset.id);
    const gh = ids.reduce((a, id) => a + (counts[id] > 0 ? counts[id] : 0), 0);
    let b = gEl.querySelector(".ghits");
    if (gh && !b) { b = document.createElement("span"); b.className = "ghits"; gEl.querySelector(".gname").after(b); }
    if (b) { if (gh) b.textContent = gh; else b.remove(); }
  });
  updateFilters();
  renderNav();
}

function finished(s) {
  if (["val_ready", "validated", "asked"].includes(s.status)) return;
  if (s.status === "error") { toast("Something went wrong: " + (s.message || ""), "warn", true); return; }
  if (s.status === "stopped") { toast("Stopped. Everything done so far is in the review list.", "stop"); return; }
  if (s.status === "scanned") {
    RULES.forEach((r) => { if (counts[r.id] > 0) openGroups.add(r.group); });
    saveGroups();
    renderRules();
    const total = Object.values(counts).reduce((a, c) => a + (c > 0 ? c : 0), 0);
    const nr = Object.values(counts).filter((c) => c > 0).length;
    toast(total ? `Found ${total} places to look at in ${nr} rules` : "Nothing to fix for the selected rules", "search");
    return;
  }
  if (s.status === "done") {
    const t = s.totals || {};
    const ch = (t.applied || 0) + (t.edited || 0);
    toast(`All done: ${ch} change${ch === 1 ? "" : "s"}, ${t.queried || 0} quer${t.queried === 1 ? "y" : "ies"}`, "spark");
    confetti();
    FX.play("done");
  }
}

/* ------------------------------------------------------------ review after the run */
let RV = new Map();            // id -> card data, from the last run
let rvRun = 0, rvVer = 0;      // which run and how much of it has been received
let rvList = "changes";        // the open list
let rvRule = "";               // only this rule, or ""
let rvBusy = false, rvNote = 0, rvTimer = null;
let rvEd = null;               // the open editor: { id, text }
const rvSt = (x) => (x.wait !== undefined ? x.wait : x.state);      // wait: what it will be once Word has done it
const rvIn = (x) => (rvSt(x) || x.kind);            // which list a card is in
const rvKey = (x) => x.title || x.rule;             // changes of one rule make one stack
let rvGrouped = true;          // stacks by rule, or every change in the order of the text
let rvOpen = new Set();        // stacks that are fanned out
let rvFan = "";                // the stack that was opened just now
let rvQ = [], rvIdle = 0;      // jobs for Word, sent one after the other
let rvPast = [];               // for Undo: [{ label, snaps }]
let rvAllDone = false;

function rvReceive(r) {
  if (!r) return;
  if (r.run !== rvRun) {
    const first = rvRun === 0;
    rvRun = r.run; RV = new Map(); rvRule = ""; rvEd = null; rvQ = []; rvPast = []; rvOpen = new Set(); rvAllDone = false; Focus.close();
    if (!first || r.items.length) { rvList = "changes"; $("cards").scrollTop = 0; }
    rvSoon();
  }
  rvVer = r.ver;
  if (!r.items.length) return;
  for (const x of r.items) {
    const was = RV.get(x.id);
    if (was && was.wait !== undefined && x.state !== was.wait && !x.err && (rvBusy || rvQ.length)) x.wait = was.wait;
    if (was && rvSt(was) !== rvSt(x) && rvSt(x) && !wasBusy) rvFly([x.id], rvSt(x));
    x.kind === "gone" ? RV.delete(x.id) : RV.set(x.id, x);
  }
  rvSoon();
}
function rvSoon() {            // at most a few redraws per second during a run
  if (!rvTimer) rvTimer = setTimeout(() => { rvTimer = null; rvRender(); }, wasBusy ? 400 : 0);
}
function rvShown() {
  return [...RV.values()].filter((x) => rvIn(x) === rvList && (!rvRule || x.rule === rvRule || x.title === rvRule))
    .sort((a, b) => (a.para || 0) - (b.para || 0) || a.id - b.id);
}
/* The list as it is drawn: single cards, and stacks { g, items } for rules with several changes. The biggest stack comes first;
   the size counts everything the rule did, so the order stays the same while you work through it. */
function rvEntries(list) {
  if (!rvGrouped || rvRule) return list;
  const by = new Map(), size = new Map();
  list.forEach((x) => { const k = rvKey(x); by.has(k) ? by.get(k).push(x) : by.set(k, [x]); });
  if (!wasBusy) RV.forEach((x) => size.set(rvKey(x), (size.get(rvKey(x)) || 0) + 1));
  return [...by].sort((a, b) => (size.get(b[0]) || 0) - (size.get(a[0]) || 0)).flatMap(([g, items]) => (items.length > 1 ? [{ g, items }] : items));
}
function rvPairs(items) {      // what a stack does: "colour → color ×61"
  const n = new Map();
  items.forEach((x) => { const k = x.kind === "queries" ? `<span class="pq">${esc(x.query)}</span>` : x.new !== x.old ? `<del>${vis(x.old) || "–"}</del> <ins>${vis(x.new) || "–"}</ins>` : `<mark>${vis(x.old)}</mark>`; n.set(k, (n.get(k) || 0) + 1); });
  const all = [...n].sort((a, b) => b[1] - a[1]);
  return all.slice(0, 3).map(([k, c]) => `<span class="pair">${k}${c > 1 ? `<b>×${c}</b>` : ""}</span>`).join("") + (all.length > 3 ? `<span class="pair more">+${all.length - 3} more</span>` : "");
}
function rvStack({ g, items }) {
  const open = rvOpen.has(g), x = items[0], n = items.length, dis = wasBusy ? "disabled" : "";
  const pg = items.map((i) => i.page).filter(Boolean), a = Math.min(...pg), z = Math.max(...pg);
  const act = x.act && x.act !== "–" ? actLabel(x) : "";
  const place = [pg.length ? (a === z ? `Page ${a}` : `Pages ${a}–${z}`) : "", act].filter(Boolean).join(" · ");
  const can = x.kind === "changes" || x.kind === "queries", st = rvSt(x);
  return `
    <div class="rv-top"><button class="rv-rule" data-rv="fold" aria-expanded="${open}"><svg class="fold" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg>${esc(g)}</button><span class="rv-n">${n}</span>${x.kind === "changes" && x.mode !== "AUTO" ? '<i class="tag CONFIRM" title="This rule can be wrong: worth a look">Check</i>' : ""}${x.ai ? `<span class="ai-mini">${ICON("gem")} Gemini</span>` : ""}<span class="rv-place">${esc(place)}</span></div>
    <div class="rv-pairs">${rvPairs(items)}</div>
    ${can ? `<div class="rv-btns"><button class="btn small" data-rv="fold">${open ? "Fold" : "Look at each"}</button>${st ? "" : `<button class="btn small accept" data-rv="gaccept" ${dis}>Accept ${n}</button>`}${st === "rejected" ? "" : `<button class="btn small danger rv-ghold" ${dis}>Hold to reject ${n}</button>`}</div>` : ""}`;
}
const rvPlace = (x) => (x.page ? `Page ${x.page}` : x.para ? `Paragraph ${x.para}` : "");
function rvCard(x) {
  const act = x.act && x.act !== "–" ? actLabel(x) : "";
  const changed = x.new !== x.old;
  let body;
  if (x.kind === "queries") body = `${vis(x.before)}<mark>${vis(x.old)}</mark>${vis(x.after)}${rvEd && rvEd.id === x.id ? "" : `<span class="cq${x.can_edit ? " can" : ""}" data-rv="${x.can_edit ? "edit" : ""}">${ICON("chat")} ${esc(x.query)}</span>`}`;
  else if (x.kind === "skipped") body = `${vis(x.before)}<mark>${vis(x.old)}</mark>${vis(x.after)}${x.new && changed ? ` <span class="muted">(suggested: ${vis(x.new)})</span>` : ""}`;
  else if (changed) body = `${vis(x.before)}<del>${vis(x.old)}</del>${x.old && x.new ? " " : ""}<ins${x.can_edit ? ' class="can" data-rv="edit" title="Click to edit"' : ""}>${vis(x.new)}</ins>${vis(x.after)}`;
  else body = `${vis(x.before)}<mark>${vis(x.old)}</mark>${vis(x.after)}`;
  const fmt = x.fmt ? `<span class="fmt">${esc(x.fmt.replace(/=on/g, " on").replace(/=off/g, " off"))}</span>` : "";
  const dis = rvBusy || wasBusy ? "disabled" : "", late = wasBusy ? "disabled" : "", st = rvSt(x);
  const can = x.kind === "changes" || x.kind === "queries";
  const tag = x.kind === "changes" && x.mode !== "AUTO" ? `<i class="tag CONFIRM" title="This rule can be wrong: worth a look">Check</i>` : "";
  const editing = rvEd && rvEd.id === x.id;
  const own = x.edited ? '<i class="tag own">Your wording</i>' : "";
  const editor = editing ? `<div class="rv-edit"><label for="rvText">${x.kind === "queries" ? "Query to the author" : "Your wording"}</label><textarea id="rvText" rows="1" spellcheck="true">${esc(rvEd.text)}</textarea></div>` : "";
  const buttons = editing
    ? `<button class="btn small accept" data-rv="save" ${late}>Save</button><button class="btn small" data-rv="cancel">Cancel</button><span class="muted small">${x.kind === "queries" ? "<kbd>Ctrl</kbd> <kbd>Enter</kbd>" : "<kbd>Enter</kbd>"} saves</span>`
    : `<button class="btn small" data-rv="show" ${dis}>${x.page ? `Go to page ${x.page}<span class="wide"> in Word</span>` : "Show in Word"}</button>${st ? "" : `<button class="btn small accept" data-rv="accept" ${late}>Accept</button>`}${x.can_edit ? `<button class="btn small" data-rv="edit" ${late}>${st === "rejected" ? "Edit and use" : "Edit"}</button>` : ""}${st === "rejected" ? "" : `<button class="btn small danger" data-rv="reject" ${late}>Reject</button>`}`;
  return `
    <div class="rv-top"><button class="rv-rule" data-rv="rule" title="Show only this rule">${esc(x.title || x.rule)}</button>${tag}${own}${x.ai ? '<span class="ai-mini">${ICON("gem")} Gemini</span>' : ""}<span class="rv-place">${esc([rvPlace(x), act].filter(Boolean).join(" · "))}</span></div>
    <div class="rv-text">${body}${fmt && " " + fmt}</div>
    ${x.kind === "skipped" && x.note ? `<div class="muted small">${esc(x.note)}</div>` : ""}${x.err && x.kind !== "skipped" ? `<div class="rv-err">${esc(x.err)}</div>` : ""}
    ${editor}${can ? `<div class="rv-btns">${buttons}</div>` : ""}`;
}
const RV_EMPTY = {
  changes: "No changes left to review.", queries: "No queries left to review.", skipped: "Nothing was skipped.",
  accepted: "Nothing accepted yet. Accepted changes stay in Word as tracked changes.", rejected: "Nothing rejected yet.",
};
function rvRender() {
  const n = { changes: 0, queries: 0, skipped: 0, accepted: 0, rejected: 0 };
  RV.forEach((x) => n[rvIn(x)]++);
  document.querySelectorAll("#stats button").forEach((b) => {
    const e = b.querySelector("b"), v = String(n[b.dataset.f]);
    if (e.textContent !== v) { e.textContent = v; if (!wasBusy) { e.classList.remove("roll"); void e.offsetWidth; e.classList.add("roll"); } }
    b.setAttribute("aria-selected", b.dataset.f === rvList);
  });
  let list = rvShown();
  if (rvRule && !list.length) { rvRule = ""; list = rvShown(); }
  rvPaint(list);
  const act = rvList === "changes" || rvList === "queries";
  const many = act && list.length > 0;
  $("rvAcceptAll").classList.toggle("hidden", !many);
  $("rvRejectAll").classList.toggle("hidden", !many);
  $("rvAcceptAll").disabled = $("rvRejectAll").disabled = $("rvFocus").disabled = wasBusy;
  $("rvFocus").classList.toggle("hidden", !many);
  $("rvGroup").classList.toggle("hidden", !list.length || !!rvRule); $("rvGroup").setAttribute("aria-pressed", rvGrouped);
  $("rvAcceptAll").textContent = `Accept all ${list.length}`;
  $("rvRejectAll").textContent = rvSure ? `Really reject ${list.length}?` : `Hold to reject all ${list.length}`;
  $("rvOnly").classList.toggle("hidden", !rvRule);
  if (!rvBusy) $("rvHint").textContent = wasBusy && RV.size ? "You can review when the run is finished." : "";
  rvProgress(n);
  if (rvRule) $("rvOnly").innerHTML = `Only: ${esc((list[0] && list[0].title) || rvRule)} ${ICON("x")}`;
  runMini();
  if (rvWant) { const li = [...$("cards").children].find((c) => c.__key === rvWant); rvWant = ""; if (li && !li.contains(document.activeElement)) li.focus({ preventScroll: true }); }
  Focus.sync();
}
/* the ring next to "Review": how much of the changes and queries has been looked at */
function rvProgress(n) {
  const total = [...RV.values()].filter((x) => x.kind === "changes" || x.kind === "queries").length, done = n.accepted + n.rejected, r = $("rvRing");
  r.classList.toggle("hidden", !total || wasBusy);
  r.style.setProperty("--done", total ? ((100 * done) / total).toFixed(1) : 0);
  r.querySelector("span").innerHTML = `<b>${done}</b> of ${total}`;
  r.title = `${done} of ${total} reviewed`;
  const all = total > 0 && done === total && !wasBusy;
  r.classList.toggle("full", all);
  if (all && !rvAllDone && rvPast.length) { FX.play("done"); confetti(); toast(`All ${total} reviewed`, "check"); }
  rvAllDone = all;
}
/* Only cards that changed are redrawn, so a card being edited, the focus and the scroll position stay as they are. */
function rvPaint(list) {
  const box = $("cards"), old = new Map();
  const rows = rvEntries(list).flatMap((x) => (!x.g ? [{ k: "i" + x.id, x }] : [{ k: "g" + x.g, x }, ...(rvOpen.has(x.g) ? x.items.map((i, n) => ({ k: "i" + i.id, x: i, n, g: x.g })) : [])]));
  for (const li of box.children) if (li.__key) old.set(li.__key, li);
  const keep = new Set(rows.map((r) => r.k));
  const gone = [...old].filter(([k]) => !keep.has(k));
  const draw = () => {
    if (!list.length) {
      const all = RV.size && ![...RV.values()].some((x) => !rvSt(x) && x.kind !== "skipped");
      const mood = wasBusy ? "work" : all && (rvList === "changes" || rvList === "queries") ? "done" : "";
      const text = RV.size ? RV_EMPTY[rvList] : wasBusy ? "Working… changes will appear here." : "Nothing yet. After you click Apply, every change is listed here to accept, edit or reject.";
      const html = `<li class="rv-none muted">${PAGE_ART(mood)}<span>${text}</span></li>`;
      if (box.__empty !== html) box.innerHTML = box.__empty = html;
      return;
    }
    if (box.__empty) { box.innerHTML = ""; box.__empty = ""; }
    gone.forEach(([, li]) => li.remove());
    let at = box.firstElementChild;
    for (const { k, x, n, g } of rows) {
      let li = old.get(k);
      if (!li) {
        li = document.createElement("li"); li.__key = k; li.tabIndex = -1;
        if (x.g) li.dataset.g = x.g; else li.dataset.id = x.id;
        if (g && g === rvFan && n < 9) { li.style.setProperty("--k", n); li.classList.add("fan"); }
      }
      const html = x.g ? rvStack(x) : rvCard(x);
      const cls = x.g ? `rvg ${x.items[0].kind} ${rvSt(x.items[0])}${rvOpen.has(x.g) ? " open" : ""}${x.items.length > 2 ? " deep" : ""}` : `rv ${x.kind} ${rvSt(x)}${rvEd && rvEd.id === x.id ? " editing" : ""}${g ? " in" : ""}${li.classList.contains("fan") ? " fan" : ""}`;
      if (li.className !== cls) li.className = cls;
      if (li.__html !== html) {
        const f = li.contains(document.activeElement) ? document.activeElement.dataset.rv : "";
        const t = li.querySelector("#rvText"), sel = t && document.activeElement === t ? [t.selectionStart, t.selectionEnd] : null;
        li.innerHTML = html; li.__html = html;
        const h = li.querySelector(".rv-ghold");
        if (h) FX.hold(h, { ms: 900, onHold: () => rvGroupAct("reject", x.g), onTap: () => rvGroupSure(x.g), onShort: () => toast("Keep holding the button to reject all of them", "press") });
        if (sel && li.querySelector("#rvText")) { $("rvText").focus(); $("rvText").setSelectionRange(...sel); }
        else if (f) (li.querySelector(`[data-rv="${f}"]:not(:disabled)`) || li).focus({ preventScroll: true });
      }
      if (li === at) at = at.nextElementSibling; else box.insertBefore(li, at);
    }
    rvFan = "";
  };
  const top = box.scrollTop;
  if (gone.length && gone.length <= 3 && keep.size && !wasBusy) FX.flip(box, ":scope > li", draw); else draw();
  box.scrollTop = top;
}
/* once there is something to review, step 2 folds to one line to make room */
let runOpen = false;
function runMini() {
  const mini = RV.size > 0 && !runOpen;
  $("runCard").classList.toggle("mini", mini);
  $("runMiniMode").textContent = document.querySelector("#askMode button.on")?.textContent || "";
}
function rvAct(kind, ids) {
  if (!ids.length || wasBusy) return;
  if (kind === "show") { if (!rvBusy) { rvBusy = true; rvRender(); api().rv_show(ids[0]); } return; }
  const to = kind === "accept" ? "accepted" : "rejected";
  rvRemember(kind === "accept" ? "Accepted" : "Rejected", ids);
  rvFly(ids, to); rvNext(ids); FX.play(kind);
  ids.forEach((i) => { const x = RV.get(i); if (!x) return; x.err = ""; if (kind === "accept") { x.state = to; delete x.wait; } else x.wait = to; });
  if (kind === "accept") api().rv_accept(ids); else rvSend({ kind, ids });
  rvRender();
}
/* Word does one job at a time; you don't have to wait for it. Rejects that pile up go out together. */
function rvSend(job) { if (job) rvQ.push(job); rvPump(); }
function rvPump() {
  if (rvBusy || !rvQ.length) return;
  const j = rvQ.shift();
  if (j.kind === "reject") while (rvQ[0]?.kind === "reject") j.ids = [...j.ids, ...rvQ.shift().ids];
  rvBusy = true; rvIdle = 0; updateButtons();
  if (j.kind === "reject") api().rv_reject(j.ids);
  else if (j.kind === "edit") api().rv_edit(j.id, j.text);
  else api().rv_restore(j.specs);
}
const rvText = (x) => (x.kind === "queries" ? x.query : x.new);
function rvRemember(label, ids) {
  const its = ids.map((i) => RV.get(i)).filter(Boolean);
  rvPast.push({ snaps: its.map((x) => ({ id: x.id, state: rvSt(x), text: rvText(x), edited: !!x.edited })) });
  if (rvPast.length > 50) rvPast.shift();
  const one = its.length === 1 && its[0];
  const what = one ? (one.kind === "queries" ? "query" : `“${(one.new !== one.old && one.new) || one.old || "–"}”`) : `${its.length} ${new Set(its.map(rvKey)).size === 1 ? "× " + rvKey(its[0]) : "items"}`;
  undoToast(`${label} ${what.length > 46 ? what.slice(0, 44) + "…" : what}`);
}
function rvUndo() {
  if (wasBusy || !rvPast.length) return false;
  const { snaps } = rvPast.pop(), back = snaps.filter((s) => RV.has(s.id));
  back.forEach((s) => { const x = RV.get(s.id); x.wait = s.state; x.err = ""; });
  if (back.length) { rvSend({ kind: "restore", specs: back }); rvWant = "i" + back[0].id; }
  FX.play("off");
  undoToast(back.length === 1 ? "Undone" : `Undone: ${back.length} items are back`, true);
  Focus.at(back[0]?.id);
  rvRender();
  return true;
}
let undoTimer = null;
function undoToast(msg, plain) {      // one message that is replaced, so fast reviewing doesn't pile them up
  let t = $("toasts").querySelector(".undo");
  if (!t) { t = document.createElement("div"); t.className = "toast undo"; t.setAttribute("role", "status"); $("toasts").appendChild(t); }
  t.innerHTML = `<span class="ut">${esc(msg)}</span>${plain && !rvPast.length ? "" : `<button class="btn small" data-undo>${ICON("undo")} Undo <kbd>Ctrl Z</kbd></button>`}`;
  const b = t.querySelector("[data-undo]"); if (b) b.onclick = rvUndo;
  clearTimeout(undoTimer); undoTimer = setTimeout(() => t.remove(), plain ? 3000 : 7000);
}
/* stacks */
const rvOf = (g) => rvShown().filter((x) => rvKey(x) === g).map((x) => x.id);
function rvGroupAct(kind, g) { rvSureG = ""; rvAct(kind, rvOf(g)); }
let rvSureG = "";
function rvGroupSure(g) {      // keyboard and screen readers: the second press does it
  if (rvSureG === g) return rvGroupAct("reject", g);
  rvSureG = g; setTimeout(() => { if (rvSureG === g) rvSureG = ""; }, 4000);
  toast(`Press again to reject all ${rvOf(g).length}`, "press");
}
function rvFold(g) {
  if (rvOpen.delete(g)) FX.play("close"); else { rvOpen.add(g); rvFan = g; FX.play("open"); }
  rvRender();
  const li = [...$("cards").children].find((c) => c.__key === "g" + g);
  if (rvOpen.has(g)) li?.scrollIntoView({ block: "start", behavior: FX.calm() ? "auto" : "smooth" });
}
const rvLi = (id) => $("cards").querySelector(`[data-id="${id}"]`);
function rvFly(ids, to) {      // the card shrinks into its counter (only the first few of many)
  const t = document.querySelector(`#stats button[data-f="${to}"]`);
  ids.slice(0, 40).map(rvLi).filter(Boolean).slice(0, 4).forEach((li) => FX.fly(li, t, to === "accepted" ? "go-ok" : "go-no"));
}
let rvWant = "";               // card that gets the focus once the current one has left the list
function rvNext(ids) {
  const li = document.activeElement?.closest?.("#cards > li");
  if (!li || (li.dataset.id && +li.dataset.id !== ids[0])) return;
  let n = li.nextElementSibling;
  if (li.dataset.g) while (n && n.classList.contains("in")) n = n.nextElementSibling;
  n = n || li.previousElementSibling;
  rvWant = n?.__key || "";
}
function rvEdit(id) {
  const x = RV.get(id);
  if (!x || !x.can_edit || wasBusy) return;
  rvEd = { id, text: x.kind === "queries" ? x.query : x.new };
  FX.play("open");
  rvRender();
  const t = $("rvText");
  if (t) { t.focus(); t.select(); t.closest(".rv").scrollIntoView({ block: "nearest" }); }
}
function rvEditEnd(save) {
  if (!rvEd) return;
  const { id, text } = rvEd, x = RV.get(id);
  if (save && !rvSave(id, text, () => { rvEd = null; })) return;
  rvEd = null;
  rvRender();
  if (!save) rvLi(id)?.focus({ preventScroll: true });
}
/* the user's wording; false: not accepted, keep the editor open */
function rvSave(id, text, close) {
  const x = RV.get(id);
  if (!x || wasBusy) return false;
  if (x.kind === "queries" && !text.trim()) { toast("The query is empty. To remove it, use Reject.", "pencil"); return false; }
  close();
  if (rvSt(x) !== "rejected" && text === rvText(x)) { if (!rvSt(x)) rvAct("accept", [id]); return true; }
  rvRemember("Your wording:", [id]);
  undoToast(`Your wording: ${text.length > 44 ? text.slice(0, 42) + "…" : text || "(deleted)"}`);
  rvNext([id]); FX.play("save");
  x.wait = "accepted"; x.err = "";
  rvSend({ kind: "edit", id, text });
  return true;
}
/* keyboard in the review list */
function rvKeys(e) {
  const tag = (e.target.tagName || "").toLowerCase();
  if (["input", "textarea", "select"].includes(tag) || e.ctrlKey || e.altKey || e.metaKey || !$("infoOverlay").classList.contains("hidden") || $("drawer").classList.contains("open")) return false;
  const li = document.activeElement?.closest?.("#cards > li");
  const k = e.key.toLowerCase();
  if (k === "arrowdown" || k === "arrowup") {
    if (!li && document.activeElement !== document.body) return false;
    const to = li ? (k === "arrowdown" ? li.nextElementSibling : li.previousElementSibling) : $("cards").querySelector(":scope > li:not(.rv-none)");
    if (!to) return false;
    e.preventDefault(); to.focus(); to.scrollIntoView({ block: "nearest" }); FX.play("tick");
    return true;
  }
  if (!li) return false;
  if (li.dataset.g) {
    const g = li.dataset.g, open = rvOpen.has(g), can = li.querySelector(".rv-ghold, [data-rv=gaccept]") && !wasBusy;
    if ((k === "enter" && document.activeElement === li) || (k === "arrowright" && !open) || (k === "arrowleft" && open)) rvFold(g);
    else if (k === "a" && can && li.querySelector("[data-rv=gaccept]")) rvGroupAct("accept", g);
    else if (k === "r" && can && li.querySelector(".rv-ghold")) rvGroupSure(g);
    else return false;
    e.preventDefault(); return true;
  }
  const b = { a: "accept", r: "reject", e: "edit", g: "show" }[k];
  const btn = b && li.querySelector(`.rv-btns [data-rv="${b}"]:not(:disabled)`);
  if (!btn) return false;
  e.preventDefault(); li.focus({ preventScroll: true });
  if (b === "edit") rvEdit(+li.dataset.id); else rvAct(b, [+li.dataset.id]);
  return true;
}
let rvSure = null;
function rvRejectAll() {       // for a click without a press (screen readers): two clicks, the first one asks
  const b = $("rvRejectAll");
  if (rvSure) { clearTimeout(rvSure); rvSure = null; rvAct("reject", rvShown().map((x) => x.id)); return; }
  rvSure = setTimeout(() => { rvSure = null; rvRender(); }, 3500);
  b.textContent = `Really reject ${rvShown().length}?`;
}
function bindReview() {
  document.querySelectorAll("#stats button").forEach((b) => (b.onclick = () => { rvList = b.dataset.f; rvEd = null; rvCancelSure(); $("cards").scrollTop = 0; rvRender(); }));
  $("cards").onclick = (e) => {
    const b = e.target.closest("[data-rv]");
    if (!b || !b.dataset.rv) return;
    rvCancelSure();
    const g = b.closest("li").dataset.g;
    if (g) { if (b.dataset.rv === "fold") rvFold(g); else if (b.dataset.rv === "gaccept") rvGroupAct("accept", g); return; }
    const x = RV.get(+b.closest(".rv").dataset.id);
    if (!x) return;
    if (b.dataset.rv === "rule") { rvRule = rvRule ? "" : x.rule || x.title; $("cards").scrollTop = 0; rvRender(); }
    else if (b.dataset.rv === "edit") rvEdit(x.id);
    else if (b.dataset.rv === "save" || b.dataset.rv === "cancel") rvEditEnd(b.dataset.rv === "save");
    else rvAct(b.dataset.rv, [x.id]);
  };
  $("cards").addEventListener("animationend", (e) => { if (e.animationName === "fan") e.target.classList.remove("fan"); });
  $("rvGroup").onclick = () => { rvGrouped = !rvGrouped; api().save_prefs({ rv_group: rvGrouped }); $("cards").scrollTop = 0; rvRender(); };
  $("rvFocus").onclick = () => Focus.open();
  $("rvOnly").onclick = () => { rvRule = ""; rvCancelSure(); rvRender(); };
  $("rvAcceptAll").onclick = () => { rvCancelSure(); rvAct("accept", rvShown().map((x) => x.id)); };
  FX.hold($("rvRejectAll"), { ms: 1100, onTap: rvRejectAll, onHold: () => { rvCancelSure(); rvAct("reject", rvShown().map((x) => x.id)); },
    onShort: () => toast("Keep holding the button to reject all of them", "press") });
  $("cards").addEventListener("input", (e) => { if (e.target.id === "rvText" && rvEd) rvEd.text = e.target.value; });
  $("cards").addEventListener("keydown", (e) => {
    if (e.target.id !== "rvText") return;
    e.stopPropagation();
    const q = RV.get(rvEd?.id)?.kind === "queries";
    if (e.key === "Escape") { e.preventDefault(); rvEditEnd(false); }
    else if (e.key === "Enter" && !e.isComposing && (e.ctrlKey || (!q && !e.shiftKey))) { e.preventDefault(); rvEditEnd(true); }
  });
  $("runMini").onclick = () => { runOpen = true; runMini(); };
  rvRender();
}
function rvCancelSure() { clearTimeout(rvSure); rvSure = null; }

/* ------------------------------------------------------------ toasts & confetti */
function toast(msg, icon = "bulb", err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.innerHTML = `<span class="ic">${ICON(icon)}</span><span>${esc(msg)}</span>`;
  $("toasts").appendChild(t);
  if (err) FX.play("error");
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 300); }, err ? 7000 : 3800);
}

function confetti() {
  if (FX.calm()) return;
  const cs = getComputedStyle(document.documentElement);
  const colors = ["--ink", "--ink-hot", "--hl", "--hl-deep", "--t-query", "--sage"].map((v) => cs.getPropertyValue(v).trim());
  for (let i = 0; i < 46; i++) {
    const c = document.createElement("span");
    c.className = "confetti";
    const a = Math.random() * Math.PI * 2, d = 140 + Math.random() * 260;
    c.style.setProperty("--x", `${Math.cos(a) * d}px`);
    c.style.setProperty("--y", `${Math.sin(a) * d + 120}px`);
    c.style.setProperty("--r", `${Math.random() * 720 - 360}deg`);
    c.style.background = colors[i % colors.length];
    c.style.animationDelay = `${Math.random() * 120}ms`;
    document.body.appendChild(c);
    setTimeout(() => c.remove(), 1500);
  }
}


/* ------------------------------------------------------------ validation report */
const VA_STATUS = ["Query Pending", "Missed", "Wrong Change", "Fixed"];
const vaCls = (s) => s.replace(/\s+/g, "");   // "Wrong Change" -> CSS class "WrongChange"
let va = null;     // {step: "load"|"setup"|"run"|"results", authors, original, findings, tabs, filter, cur}

function bindValidate() {
  $("btnValidate").onclick = openValidate;
  $("vaClose").onclick = closeValidate;
  $("vaBack").onclick = () => {
    if (va && va.step === "run") { api().stop(); return; }
    if (va && va.step === "results") { vaStep("setup"); return; }
    closeValidate();
  };
  $("vaPick").onclick = async () => {
    const f = await api().val_pick();
    if (f && va) { va.original = f; vaSetup(); }
  };
  $("vaOrigClear").onclick = () => { va.original = null; vaSetup(); };
  $("vaGo").onclick = () => va.step === "results" ? vaExport() : vaRun();
}

async function openValidate() {
  if (wasBusy || !hasDoc) return;
  va = { step: "load", authors: null, original: null, findings: [], tabs: [], filter: "Query Pending", cur: 0 };
  const sel = $("doc");
  $("vaDoc").textContent = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].textContent : "";
  $("valOverlay").classList.remove("hidden");
  vaStep("load");
  va.sent = true; va.seenBusy = false;
  await api().val_load(sel.value);
}
function closeValidate() {
  if (va && ["load", "run"].includes(va.step)) api().stop();
  va = null;
  $("valOverlay").classList.add("hidden");
}

function vaStep(step) {
  va.step = step;
  $("vaSetup").classList.toggle("hidden", step !== "setup");
  $("vaBusy").classList.toggle("hidden", step !== "load" && step !== "run");
  $("vaResults").classList.toggle("hidden", step !== "results");
  $("vaTitle").textContent = step === "results" ? "Check the findings, then export" : "Check a finished copyedit";
  $("vaGo").textContent = step === "results" ? "Export Excel report…" : "Validate";
  $("vaGo").disabled = step === "load" || step === "run";
  $("vaBack").textContent = step === "results" ? "Back" : step === "run" ? "Stop" : "Cancel";
  if (step === "setup") vaSetup();
  if (step !== "results") $("vaHint").textContent = "";
}

function vaSetup() {
  const a = va.authors || [];
  $("vaAuthors").innerHTML = a.length
    ? a.map((x, i) => `<label class="va-author"><input type="checkbox" data-i="${i}" ${x.on ? "checked" : ""} ${va.original ? "disabled" : ""}> ${esc(x.name)} <span class="muted small">${x.count} change${x.count === 1 ? "" : "s"}</span></label>`).join("")
    : `<p class="muted">This document has no tracked changes. Choose the original file below.</p>`;
  $("vaAuthors").querySelectorAll("input").forEach((b) => (b.onchange = () => { a[+b.dataset.i].on = b.checked; vaCanRun(); }));
  $("vaOrig").textContent = va.original ? va.original.split(/[\\/]/).pop() : "Compares the open document with the file it was made from.";
  $("vaOrigClear").classList.toggle("hidden", !va.original);
  vaCanRun();
}
function vaCanRun() { $("vaGo").disabled = !(va.original || (va.authors || []).some((x) => x.on)); }

async function vaRun() {
  const who = (va.authors || []).filter((x) => x.on).map((x) => x.name);
  vaStep("run");
  va.sent = true; va.seenBusy = false;
  await api().val_run(who, va.original);
}

async function valPoll(s, busy) {
  if (!va || !va.sent) return;
  if (busy) {
    va.seenBusy = true;
    $("vaMsg").textContent = s.message || "Working…";
    const [i, n] = s.progress || [0, 0];
    $("vaBar").style.width = n ? `${Math.round((100 * i) / n)}%` : "10%";
    return;
  }
  const done = va.step === "load" ? "val_ready" : "validated";
  if (s.status === "error" || s.status === "stopped") {
    if (!va.seenBusy) return;                       // an old message from before this job
    va.sent = false;
    if (va.step === "load") closeValidate(); else vaStep("setup");
    return;
  }
  if (s.status !== done || (va.step === "run" && !va.seenBusy)) return;
  va.sent = false;
  if (va.step === "load") {
    const top = (s.val_authors || []).filter((x) => !/tagging|qc/i.test(x.name))[0];
    va.authors = (s.val_authors || []).map((x) => ({ ...x, on: !!top && x.name === top.name }));
    vaStep("setup");
  } else {
    const d = await api().val_get();
    if (!va) return;
    va.findings = d.findings; va.tabs = d.tabs; va.cur = 0;
    va.filter = VA_STATUS.find((st) => d.findings.some((f) => f.status === st)) || "All";
    vaStep("results");
    vaRender();
  }
}

const vaShown = () => va.findings.filter((f) => va.filter === "All" || f.status === va.filter);

function vaRender() {
  const n = (st) => va.findings.filter((f) => f.status === st).length;
  $("vaFilters").innerHTML = [...VA_STATUS, "All"].map((st) =>
    `<button class="va-chip ${vaCls(st)} ${va.filter === st ? "on" : ""}" data-v="${st}" aria-pressed="${va.filter === st}">${st} <b>${st === "All" ? va.findings.length : n(st)}</b></button>`).join("");
  $("vaFilters").querySelectorAll("button").forEach((b) => (b.onclick = () => { va.filter = b.dataset.v; va.cur = 0; vaRender(); }));
  const list = vaShown();
  va.cur = Math.min(va.cur, Math.max(0, list.length - 1));
  $("vaList").innerHTML = list.map((f, i) =>
    `<li data-i="${i}" class="${i === va.cur ? "on" : ""} ${f.include ? "" : "out"}"><i class="va-dot ${vaCls(f.status)}" title="${esc(f.status)}"></i><span><b>${esc(f.item)}</b> <span class="muted small">${esc(f.tab)} · ¶${f.para}</span><br><span class="va-snip">${vaTrack(f)}</span></span></li>`).join("")
    || `<li class="muted va-none">Nothing here.</li>`;
  $("vaList").querySelectorAll("li[data-i]").forEach((li) => (li.onclick = () => vaPick(+li.dataset.i)));
  vaDetail();
  const left = va.findings.filter((f) => f.status === "Query Pending" && f.include).length;
  const out = va.findings.filter((f) => !f.include).length;
  $("vaHint").textContent = (left ? `${left} pending (exported as “Query Pending”)` : "All findings decided") + (out ? ` · ${out} left out` : "");
}

function vaTrack(f) {
  return f.track.map(([t, st, fm]) => {
    let h = vis(t);
    if (fm.includes("subscript")) h = `<sub>${h}</sub>`;
    if (fm.includes("superscript")) h = `<sup>${h}</sup>`;
    if (fm.includes("italic")) h = `<i>${h}</i>`;
    if (fm.includes("bold")) h = `<b>${h}</b>`;
    return st === "del" ? `<del>${h}</del>` : st === "ins" ? `<ins>${h}</ins>` : st === "fmt" ? `<span class="va-fmt">${h}</span>` : h;
  }).join("");
}

function vaPick(i) {
  va.cur = i;
  $("vaList").querySelectorAll("li[data-i]").forEach((li) => li.classList.toggle("on", +li.dataset.i === i));
  const el = $("vaList").querySelector("li.on");
  if (el) el.scrollIntoView({ block: "nearest" });
  vaDetail();
}

function vaDetail() {
  const f = vaShown()[va.cur];
  const d = $("vaDetail");
  if (!f) { d.innerHTML = `<p class="muted">Nothing left in this list.</p>`; return; }
  const rows = va.tabs.map((t, ti) => `<optgroup label="${esc(t.tab)}">` + t.items.map((it, ri) =>
    `<option value="${ti},${ri}" ${t.tab === f.tab && it === f.item && (f._row === undefined || f._row === `${ti},${ri}`) ? "selected" : ""}>${esc(it)}</option>`).join("") + "</optgroup>").join("");
  d.innerHTML = `<div class="va-change">${vaTrack(f)}</div>
    ${f.reason ? `<p class="va-reason">${esc(f.reason)}</p>` : ""}
    ${f.note ? `<p class="small muted">${esc(f.note)}</p>` : ""}
    <p class="va-status ${vaCls(f.status)}">${esc(f.status)}</p>
    <p class="small"><b>${esc(f.tab)} · ${esc(f.item)}:</b> ${esc(f.what)}</p>
    <div class="va-decide" role="group" aria-label="Status">${["Fixed", "Missed", "Wrong Change"].map((s, i) =>
      `<button class="btn small ${f.status === s ? "primary" : ""}" data-s="${s}">${s} <kbd>${i + 1}</kbd></button>`).join("")}
      <button class="btn small" data-out="1">${f.include ? "Leave out" : "Put back"} <kbd>X</kbd></button></div>
    <label class="small">Row in the report <select id="vaRow">${rows}</select></label>
    <button class="link" id="vaShow">Show in Word</button>`;
  d.querySelectorAll("[data-s]").forEach((b) => (b.onclick = () => vaUpdate(f, { status: b.dataset.s })));
  d.querySelector("[data-out]").onclick = () => vaUpdate(f, { include: !f.include });
  $("vaRow").onchange = (e) => { f._row = e.target.value; vaUpdate(f, { row: e.target.value.split(",").map(Number) }, true); };
  $("vaShow").onclick = () => api().val_show(f.id);
}

async function vaUpdate(f, patch, stay) {
  const got = await api().val_update([f.id], patch);
  if (!va) return;
  if (Array.isArray(got) && got[0]) Object.assign(f, got[0]);
  const before = va.cur;
  if (!stay && vaShown().includes(f)) va.cur = Math.min(before + 1, vaShown().length - 1);   // otherwise the next one moves up
  vaRender();
  const el = $("vaList").querySelector("li.on");
  if (el) el.scrollIntoView({ block: "nearest" });
}

async function vaExport() {
  $("vaGo").disabled = true; $("vaGo").textContent = "Exporting…";
  const r = await api().val_export();
  if (!va) return;
  $("vaGo").disabled = false; $("vaGo").textContent = "Export Excel report…";
  if (r.error) { toast(r.error, "warn", true); return; }
  if (r.cancelled) return;
  toast(`Saved ${r.name}`, "chart");
  api().val_open();
}

function valKeys(e) {
  if (e.key === "Escape") { e.preventDefault(); closeValidate(); return; }
  if (!va || va.step !== "results" || (e.target.tagName || "").toLowerCase() === "select") return;
  const f = vaShown()[va.cur], k = e.key.toLowerCase();
  if (e.key === "ArrowDown") { e.preventDefault(); if (va.cur < vaShown().length - 1) vaPick(va.cur + 1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); if (va.cur > 0) vaPick(va.cur - 1); }
  else if (f && "123".includes(k)) { e.preventDefault(); vaUpdate(f, { status: ["Fixed", "Missed", "Wrong Change"][+k - 1] }); }
  else if (f && k === "x") { e.preventDefault(); vaUpdate(f, { include: !f.include }); }
}

/* ------------------------------------------------------------ console */
function bindConsole() {
  document.querySelectorAll("#actTabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.t)));
  $("btnConClear").onclick = async () => {
    await api().console_clear();
    $("console").innerHTML = "";
    conUnseen = 0; updateConsoleMeta();
    toast("Console cleared", "broom");
  };
  $("btnConCopy").onclick = async () => {
    const ok = await api().console_copy();
    toast(ok ? "Console copied to the clipboard" : "Couldn't copy the console", ok ? "copy" : "warn", !ok);
  };
  updateConsoleMeta();
}

function showTab(t) {
  document.querySelectorAll("#actTabs button").forEach((b) => b.classList.toggle("on", b.dataset.t === t));
  $("paneFeed").classList.toggle("hidden", t !== "feed");
  $("paneConsole").classList.toggle("hidden", t !== "console");
  if (t === "console") {
    conUnseen = 0; updateConsoleMeta();
    const c = $("console"); c.scrollTop = c.scrollHeight;
  }
}

function addConsole(lines) {
  const box = $("console");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  const visible = !$("paneConsole").classList.contains("hidden");
  for (const l of lines) {
    conLast = Math.max(conLast, l.n);
    const li = document.createElement("li");
    li.className = l.level;
    li.innerHTML = `<span class="ct">${esc(l.t)}</span><span class="cs">${esc(l.src || "")}</span><span class="cm">${esc(l.msg)}</span>`;
    box.appendChild(li);
    if (!visible && (l.level === "warn" || l.level === "error")) conUnseen++;
  }
  while (box.children.length > 1500) box.firstChild.remove();
  if (atBottom || visible) box.scrollTop = box.scrollHeight;
  updateConsoleMeta();
}

function updateConsoleMeta() {
  const n = $("console").children.length;
  $("conCount").textContent = n ? `${n} line${n === 1 ? "" : "s"}` : "Empty – messages from Word, the rules and Gemini appear here";
  $("btnConClear").disabled = !n;
  $("btnConCopy").disabled = !n;
  const b = $("conBadge");
  b.textContent = conUnseen > 99 ? "99+" : conUnseen;
  b.classList.toggle("hidden", !conUnseen);
}

/* ------------------------------------------------------------ AI assist (Gemini) */
const KEY_STATE = { ok: "Works", untested: "Not tested", limited: "Resting", invalid: "Rejected", error: "Error" };

function bindAI() {
  $("aiOn").onchange = () => aiCall("ai_set", { enabled: $("aiOn").checked });
  $("aiAdd").onclick = addKey;
  $("aiNewKey").addEventListener("keydown", (e) => {
    if (e.key === "Enter") addKey();
    if (e.key === "Escape" && $("aiNewKey").value) { e.stopPropagation(); $("aiNewKey").value = ""; }
  });
  $("aiTest").onclick = async () => {
    const b = $("aiTest");
    b.disabled = true; b.textContent = "Testing…";
    const r = await aiCall("ai_test");
    b.disabled = false; b.textContent = "Test keys";
    if (r && !r.error) {
      const ok = r.ai.keys.filter((k) => k.state === "ok").length;
      toast(`${ok} of ${r.ai.keys.length} key${r.ai.keys.length === 1 ? "" : "s"} working`, ok ? "check" : "warn", !ok);
    }
  };
  $("aiGetKey").onclick = () => api().open_key_page();
  $("aiModel").addEventListener("change", () => {
    const v = $("aiModel").value.trim();
    if (AI && v === AI.model) return;
    aiCall("ai_set", { model: v }).then((r) => { if (r && !r.error) toast(`Model: ${r.ai.model}`, "gem"); });
  });
  $("aiModel").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("aiModel").blur();
    if (e.key === "Escape") { e.stopPropagation(); $("aiModel").value = AI ? AI.model : ""; $("aiModel").blur(); }
  });
}

async function addKey() {
  const v = $("aiNewKey").value.trim();
  if (!v) { $("aiNewKey").focus(); return; }
  const r = await aiCall("ai_add_key", v, "");
  if (r && !r.error) {
    $("aiNewKey").value = "";
    toast("Key added – click “Test keys” to check it", "key");
  }
}

async function aiCall(fn, ...args) {
  let r;
  try { r = await api()[fn](...args); } catch (e) { toast("AI settings error: " + e, "warn", true); return null; }
  if (!r) return null;
  if (r.error) toast(r.error, "warn", true);
  if (r.ai) renderAI(r.ai);
  if (r.rules) {
    const before = JSON.stringify(RULES.map((x) => [x.id, x.applicable]));
    RULES = r.rules;
    if (JSON.stringify(RULES.map((x) => [x.id, x.applicable])) !== before) {
      for (const x of RULES) if (!x.applicable) selected.delete(x.id);
      renderRules();
    }
  }
  return r;
}

function renderAI(a) {
  AI = a;
  $("aiOn").checked = !!a.enabled;
  $("aiBox").classList.toggle("off", !a.enabled);
  const list = $("aiKeys");
  if (!a.keys.length) {
    list.innerHTML = `<div class="ai-empty">No keys yet. Paste one below – add more as fallbacks.</div>`;
  } else {
    list.innerHTML = a.keys.map((k, i) => {
      const st = k.state || "untested";
      const label = st === "limited" && k.wait ? `Resting ${k.wait}s` : KEY_STATE[st] || st;
      return `<div class="key-row" data-id="${esc(k.id)}">
        <span class="kn">${i + 1}</span>
        <div class="kl"><span class="kname" title="Click to rename">${esc(k.label)}</span><small>${esc(k.hint)}${k.msg && (st === "invalid" || st === "error") ? " · " + esc(k.msg.slice(0, 70)) : ""}</small></div>
        <span class="kst ${st}">${esc(label)}</span>
        <button class="kb" data-act="up" ${i === 0 ? "disabled" : ""} aria-label="Move up">↑</button>
        <button class="kb" data-act="down" ${i === a.keys.length - 1 ? "disabled" : ""} aria-label="Move down">↓</button>
        <button class="kb del" data-act="del" aria-label="Remove key">${ICON("x")}</button>
      </div>`;
    }).join("");
    list.querySelectorAll(".key-row").forEach((row) => {
      const id = row.dataset.id;
      row.querySelectorAll(".kb").forEach((b) => (b.onclick = () => {
        const act = b.dataset.act;
        if (act === "up") aiCall("ai_move_key", id, -1);
        if (act === "down") aiCall("ai_move_key", id, 1);
        if (act === "del") {
          if (b.classList.contains("confirm")) aiCall("ai_remove_key", id);
          else { b.classList.add("confirm"); b.textContent = "Remove?"; setTimeout(() => { b.classList.remove("confirm"); b.innerHTML = ICON("x"); }, 2500); }
        }
      }));
      const nm = row.querySelector(".kname");
      nm.onclick = () => {
        const inp = document.createElement("input");
        inp.value = nm.textContent; inp.className = "kedit"; inp.maxLength = 40;
        nm.replaceWith(inp); inp.focus(); inp.select();
        const done = (save) => { if (inp._done) return; inp._done = true; if (save && inp.value.trim()) aiCall("ai_rename_key", id, inp.value.trim()); else renderAI(AI); };
        inp.onkeydown = (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") { e.stopPropagation(); done(false); } };
        inp.onblur = () => done(true);
      };
    });
  }
  const models = [...new Set([a.model, ...(a.models || [])])].filter(Boolean);
  $("aiModels").innerHTML = models.map((m) => `<option value="${esc(m)}"></option>`).join("");
  if (document.activeElement !== $("aiModel")) $("aiModel").value = a.model || "";
  $("aiTest").disabled = !a.keys.length;
}

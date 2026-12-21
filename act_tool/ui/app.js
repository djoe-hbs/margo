// Margo 1.2.0 – front end (pywebview js_api bridge)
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
  CONFIRM: "Shows you each change first, selected in Word, and waits for you to accept, skip or edit it.",
  FLAG: "Doesn't change the text. It drafts an author query for you to check, then adds it as a Word comment.",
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
let feedCount = 0;
let conLast = 0;             // last console line number received
let conUnseen = 0;
let AI = null;               // AI assist state from Python (never contains keys)

const api = () => window.pywebview.api;
window.addEventListener("pywebviewready", init);

/* ------------------------------------------------------------ theme */
function setTheme(t, persist = true) {
  t = t === "dark" ? "dark" : "light";
  const root = document.documentElement;
  if (persist && root.getAttribute("data-theme") !== t) {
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
  setAsk(o.review_all ? "all" : o.accept_all ? "none" : "smart");
  $("optQueries").checked = !o.skip_queries;
  RULES = d.rules;
  if (Array.isArray(d.open_groups)) d.open_groups.forEach((g) => openGroups.add(g));
  else if (RULES.length) openGroups.add(RULES[0].group);   // first launch: show one group
  setSelection(d.selected);
  renderRules();
  bind();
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
  if (animate) toast(hasDoc ? `${d.docs.length} document${d.docs.length > 1 ? "s" : ""} found` : "No Word document open yet", hasDoc ? "📄" : "🙈");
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
  const groups = {};
  RULES.forEach((r) => (groups[r.group] = groups[r.group] || []).push(r));
  let html = "";
  const gnum = (g) => { const m = g.match(/^(\d+(?:\.\d+)?)/); return m ? parseFloat(m[1]) : 1000; };
  const order = Object.keys(groups).sort((a, b) => gnum(a) - gnum(b));
  for (const g of order) {
    const rs = groups[g];
    const shown = rs.filter((r) => !f || `${r.id} ${r.title} ${r.text} ${r.act}`.toLowerCase().includes(f));
    if (!shown.length) continue;
    const open = f || openGroups.has(g);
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
          <span class="rt">${esc(r.title)}<span class="rid">${r.ai ? '<span class="ai-mini">✦ Gemini</span> ' : ""}${esc(actLabel(r))}${r.applicable ? "" : r.ai ? " · turn on AI assist in Settings" : " · not for this title"}</span></span>
          <span class="hits ${c ? "" : "zero"}" data-hits="${esc(r.id)}">${c === undefined ? "" : c < 0 ? "!" : c}</span>
          <i class="tag ${r.mode}">${MODE_LABEL[r.mode] || r.mode}</i>
          <button class="info-btn" data-info="${esc(r.id)}" aria-label="About this rule">i</button>
        </div>`;
    }
    html += `</div></div></div>`;
  }
  $("rules").innerHTML = html || `<p class="muted" style="text-align:center;padding:30px 0">No rule matches “${esc(f)}”.</p>`;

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
      gEl.classList.toggle("open");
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

function updateButtons() {
  $("btnRun").disabled = wasBusy || !hasDoc || selected.size === 0;
  $("btnScan").disabled = wasBusy || !hasDoc;
  $("btnValidate").disabled = wasBusy || !hasDoc;
}

/* ------------------------------------------------------------ options */
function setAsk(v) {
  document.querySelectorAll("#askMode button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
}
function opts() {
  const v = document.querySelector("#askMode button.on")?.dataset.v || "smart";
  return { review_all: v === "all", accept_all: v === "none", skip_queries: !$("optQueries").checked };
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

  $("filter").addEventListener("input", renderRules);
  $("btnAll").onclick = () => { setSelection(RULES.filter((r) => r.applicable).map((r) => r.id)); renderRules(); saveSelection(); };
  $("btnNone").onclick = () => { selected.clear(); renderRules(); saveSelection(); };
  $("btnDefault").onclick = () => { setSelection(null); renderRules(); saveSelection(); };

  $("profile").onchange = async () => {
    const d = await api().set_profile($("profile").value);
    RULES = d.rules; counts = {};
    for (const r of RULES) if (!r.applicable) selected.delete(r.id);
    showProfileInfo(d.profile_info);
    renderRules();
    toast(`Profile “${$("profile").value}” loaded`, "📘");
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
    clearFeed();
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
  $("bMore").onclick = (e) => { e.stopPropagation(); $("moreMenu").classList.toggle("hidden"); };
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
    if (e.key === "Escape") { closeInfo(); closeDrawer(); closeMenu(); return; }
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
  const m = $("infoModal"); m.style.animation = "none"; void m.offsetWidth; m.style.animation = "";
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
  try { s = await api().poll(logLen, conLast); } catch (e) { return; }
  if (s.console && s.console.length) addConsole(s.console);
  const busy = !!s.busy;

  // progress
  $("progressWrap").classList.toggle("hidden", !busy || !!s.pending);
  if (busy) {
    $("statusText").textContent = s.message || "Working…";
    const [i, n] = s.progress || [0, 0];
    $("barFill").style.width = n ? `${Math.round((100 * i) / n)}%` : "8%";
  }
  if (!busy && s.message) {
    $("statusLine").textContent = s.message;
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
  if (s.log && s.log.length) { addFeed(s.log); logLen = s.log_len; }
  setStats(s.totals || {});

  valPoll(s, busy);

  // transitions
  if (wasBusy && !busy) finished(s);
  if (busy !== wasBusy) { wasBusy = busy; updateButtons(); }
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
}

function finished(s) {
  if (["val_ready", "validated"].includes(s.status)) return;
  if (s.status === "error") { toast("Something went wrong: " + (s.message || ""), "⚠️", true); return; }
  if (s.status === "stopped") { toast("Stopped. Everything done so far is kept as tracked changes.", "✋"); return; }
  if (s.status === "scanned") {
    RULES.forEach((r) => { if (counts[r.id] > 0) openGroups.add(r.group); });
    saveGroups();
    renderRules();
    const total = Object.values(counts).reduce((a, c) => a + (c > 0 ? c : 0), 0);
    const nr = Object.values(counts).filter((c) => c > 0).length;
    toast(total ? `Found ${total} places to look at in ${nr} rules` : "Nothing to fix for the selected rules 🎉", "🔍");
    return;
  }
  if (s.status === "done") {
    const t = s.totals || {};
    const ch = (t.applied || 0) + (t.edited || 0);
    toast(`All done: ${ch} change${ch === 1 ? "" : "s"}, ${t.queried || 0} quer${t.queried === 1 ? "y" : "ies"}`, "✨");
    confetti();
  }
}

/* ------------------------------------------------------------ activity */
let lastStats = {};
function setStats(t) {
  const vals = { stApplied: (t.applied || 0) + (t.edited || 0), stQueried: t.queried || 0, stSkipped: (t.skipped || 0) + (t.stale || 0) + (t.overlap || 0) };
  for (const [id, v] of Object.entries(vals)) {
    if (lastStats[id] === v) continue;
    const el = $(id);
    el.textContent = v;
    el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump");
    setTimeout(() => el.classList.remove("bump"), 250);
    lastStats[id] = v;
  }
}

function clearFeed() {
  $("feed").innerHTML = `<li class="feed-empty muted">Working… changes will appear here.</li>`;
  feedCount = 0;
}

function addFeed(entries) {
  const feed = $("feed");
  const empty = feed.querySelector(".feed-empty");
  if (empty) empty.remove();
  for (const e of entries) {
    const li = document.createElement("li");
    li.className = e.action;
    let txt;
    if (e.action === "queried") txt = `<span>💬 ${esc(e.new)}</span>`;
    else if (e.action === "applied" || e.action === "edited") {
      txt = e.new || e.old ? `<del>${vis(e.old)}</del> → <ins>${vis(e.new)}</ins>` : esc(e.note);
      if (!e.new && e.old) txt = `${vis(e.old)} <span class="muted">· ${esc(e.note)}</span>`;
    } else txt = `<span class="muted">${esc(e.action)}:</span> ${vis(e.old)} <span class="muted">${esc(e.note)}</span>`;
    li.innerHTML = `<span class="k"></span><span class="txt">${txt}</span><span class="r">${esc(e.rule)}</span>`;
    feed.prepend(li);
    feedCount++;
  }
  while (feed.children.length > 250) feed.lastChild.remove();
}

/* ------------------------------------------------------------ toasts & confetti */
function toast(msg, icon = "💡", err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.innerHTML = `<span class="ic">${icon}</span><span>${esc(msg)}</span>`;
  $("toasts").appendChild(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 300); }, err ? 7000 : 3800);
}

function confetti() {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const cs = getComputedStyle(document.documentElement);
  const colors = ["--ink", "--ink-2", "--hl", "--hl-deep", "--pen", "--sage"].map((v) => cs.getPropertyValue(v).trim());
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
  if (r.error) { toast(r.error, "⚠️", true); return; }
  if (r.cancelled) return;
  toast(`Saved ${r.name}`, "📊");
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
    toast("Console cleared", "🧹");
  };
  $("btnConCopy").onclick = async () => {
    const ok = await api().console_copy();
    toast(ok ? "Console copied to the clipboard" : "Couldn't copy the console", ok ? "📋" : "⚠️", !ok);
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
      toast(`${ok} of ${r.ai.keys.length} key${r.ai.keys.length === 1 ? "" : "s"} working`, ok ? "✅" : "⚠️", !ok);
    }
  };
  $("aiGetKey").onclick = () => api().open_key_page();
  $("aiModel").addEventListener("change", () => {
    const v = $("aiModel").value.trim();
    if (AI && v === AI.model) return;
    aiCall("ai_set", { model: v }).then((r) => { if (r && !r.error) toast(`Model: ${r.ai.model}`, "✦"); });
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
    toast("Key added – click “Test keys” to check it", "🔑");
  }
}

async function aiCall(fn, ...args) {
  let r;
  try { r = await api()[fn](...args); } catch (e) { toast("AI settings error: " + e, "⚠️", true); return null; }
  if (!r) return null;
  if (r.error) toast(r.error, "⚠️", true);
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
        <button class="kb del" data-act="del" aria-label="Remove key">✕</button>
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
          else { b.classList.add("confirm"); b.textContent = "Remove?"; setTimeout(() => { b.classList.remove("confirm"); b.textContent = "✕"; }, 2500); }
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

// Margo – reviewing one change at a time (Focus), and the Ctrl+K search (Palette). Both use the review list in app.js.

const Focus = (() => {
  let on = false, id = 0, ed = null, later = new Set(), drawn = "", from = null;
  const el = () => $("focus");
  // what is left, in the order of the list; "Later" puts a card at the end
  function queue() {
    const flat = rvEntries(rvShown()).flatMap((x) => (x.g ? x.items : [x])).filter((x) => !rvSt(x) && (x.kind === "changes" || x.kind === "queries"));
    return [...flat.filter((x) => !later.has(x.id)), ...flat.filter((x) => later.has(x.id))];
  }
  function open() {
    if (on || wasBusy || !["changes", "queries"].includes(rvList)) return;
    on = true; ed = null; later = new Set(); drawn = ""; from = document.activeElement;
    const li = from?.closest?.("#cards > li");
    const first = li?.dataset.id ? +li.dataset.id : li?.dataset.g ? rvOf(li.dataset.g)[0] : 0;
    id = queue().some((x) => x.id === first) ? first : 0;
    el().classList.remove("hidden");
    document.querySelectorAll(".sidebar, .main-col").forEach((e) => (e.inert = true));
    FX.play("open"); draw(); el().querySelector(".fc-card.top, .fc-end")?.focus();
  }
  function close() {
    if (!on) return;
    on = false; ed = null;
    el().classList.add("hidden"); el().innerHTML = "";
    document.querySelectorAll(".sidebar, .main-col").forEach((e) => (e.inert = false));
    from?.isConnected ? from.focus({ preventScroll: true }) : $("rvFocus").focus();
  }
  const cur = () => { const q = queue(); return q.find((x) => x.id === id) || q[0]; };
  function text(x) {
    const b = x.lb || x.before, a = x.la || x.after, new_ = x.new !== x.old;
    if (x.kind === "queries") return `${vis(b)}<mark>${vis(x.old)}</mark>${vis(a)}`;
    return new_ ? `${vis(b)}${x.old ? `<del>${vis(x.old)}</del>` : ""}${x.old && x.new ? " " : ""}${x.new ? `<ins>${vis(x.new)}</ins>` : ""}${vis(a)}` : `${vis(b)}<mark>${vis(x.old)}</mark>${vis(a)}`;
  }
  function draw() {
    const q = queue(), x = cur(), all = [...RV.values()].filter((i) => i.kind === "changes" || i.kind === "queries"), done = all.filter(rvSt).length;
    const bar = `<div class="fc-bar"><b>${done}</b> of ${all.length} reviewed<div class="fc-line"><i style="width:${all.length ? (100 * done) / all.length : 0}%"></i></div>${rvRule ? `<span class="muted small">Only ${esc(q[0]?.title || rvRule)}</span>` : ""}<button class="btn small" data-fc="close">Close <kbd>Esc</kbd></button></div>`;
    let body;
    if (!x) {
      id = 0;
      const other = rvList === "changes" ? "queries" : "changes", n = [...RV.values()].filter((i) => !rvSt(i) && i.kind === other).length;
      body = `<div class="fc-end" tabindex="-1">${PAGE_ART("done")}<h2>${n ? `All ${rvList} reviewed` : "Everything is reviewed"}</h2><p class="muted">${n ? `There ${n === 1 ? "is" : "are"} still ${n} ${n === 1 ? other.replace(/ies$/, "y").replace(/s$/, "") : other}.` : "Accepted changes stay in Word as tracked changes."}</p>${n ? `<button class="btn primary" data-fc="other">Go on with the ${other}</button>` : '<button class="btn primary" data-fc="close">Done</button>'}</div>`;
    } else {
      id = x.id;
      const i = q.indexOf(x), next = [q[(i + 1) % q.length], q[(i + 2) % q.length]].slice(0, Math.min(2, q.length - 1));
      const same = q.filter((y) => rvKey(y) === rvKey(x)), r = RULES.find((y) => y.id === x.rule);
      const fmt = x.fmt ? `<span class="fmt">${esc(x.fmt.replace(/=on/g, " on").replace(/=off/g, " off"))}</span>` : "";
      const editor = ed ? `<div class="rv-edit"><label for="fcText">${x.kind === "queries" ? "Query to the author" : "Your wording"}</label><textarea id="fcText" rows="1" spellcheck="true">${esc(ed.text)}</textarea></div>` : "";
      const btns = ed
        ? `<button class="btn" data-fc="cancel">Cancel <kbd>Esc</kbd></button><button class="btn accept" data-fc="save">Save <kbd>${x.kind === "queries" ? "Ctrl Enter" : "Enter"}</kbd></button>`
        : `<button class="btn danger" data-fc="reject">Reject <kbd>←</kbd></button>${x.can_edit ? '<button class="btn" data-fc="edit">Edit <kbd>E</kbd></button>' : ""}<button class="btn" data-fc="later" ${q.length < 2 ? "disabled" : ""}>Later <kbd>↓</kbd></button><button class="btn accept" data-fc="accept">Accept <kbd>→</kbd></button>`;
      body = `<div class="fc-deck">${next.map((y, k) => `<div class="fc-card b${k + 1}" aria-hidden="true"><div class="rv-top"><b>${esc(y.title || y.rule)}</b></div></div>`).reverse().join("")}
        <article class="fc-card top ${x.kind}" tabindex="-1">
          <div class="rv-top"><b>${esc(x.title || x.rule)}</b>${x.kind === "changes" && x.mode !== "AUTO" ? '<i class="tag CONFIRM">Check</i>' : ""}${x.ai ? `<span class="ai-mini">${ICON("gem")} Gemini</span>` : ""}<span class="rv-place">${esc([rvPlace(x), x.act && x.act !== "–" ? actLabel(x) : ""].filter(Boolean).join(" · "))}</span></div>
          <p class="fc-text">${text(x)} ${fmt}</p>
          ${x.kind === "queries" && !ed ? `<div class="fc-q">${ICON("chat")} ${esc(x.query)}</div>` : ""}${x.err ? `<div class="rv-err">${esc(x.err)}</div>` : ""}${editor}
          ${r?.text ? `<details class="fc-why"><summary>Why?</summary>${esc(r.text)}</details>` : ""}
          <div class="fc-btns">${btns}</div>
        </article></div>
        <div class="fc-more"><button class="btn small" data-fc="show" ${rvBusy ? "disabled" : ""}>Show in Word <kbd>G</kbd></button>${same.length > 1 ? `<button class="btn small" data-fc="same">Accept all ${same.length} of this rule</button>` : ""}<button class="btn small" data-fc="undo" ${rvPast.length ? "" : "disabled"}>Undo <kbd>Ctrl Z</kbd></button></div>`;
    }
    const html = bar + body;
    if (html === drawn) return;
    const t = $("fcText"), sel = t && document.activeElement === t ? [t.selectionStart, t.selectionEnd] : null, inside = el().contains(document.activeElement);
    const why = el().querySelector(".fc-why")?.open;
    el().innerHTML = drawn = html;
    if (why && el().querySelector(".fc-why")) el().querySelector(".fc-why").open = true;
    if (sel && $("fcText")) { $("fcText").focus(); $("fcText").setSelectionRange(...sel); }
    else if (inside || document.activeElement === document.body) el().querySelector(".fc-card.top, .fc-end")?.focus();
  }
  // The card leaves to the side while the next one is already there, so nobody waits for it.
  function slide(dir) {
    const c = el().querySelector(".fc-card.top");
    if (!c || FX.calm()) return () => {};
    const g = c.cloneNode(true), h = c.offsetHeight; g.classList.add("bye"); g.setAttribute("aria-hidden", "true"); g.inert = true; g.style.height = `${h}px`;
    g.querySelectorAll("[id]").forEach((e) => e.removeAttribute("id"));
    return () => {
      const deck = el().querySelector(".fc-deck") || el().querySelector(".fc-end");
      if (!deck) return;
      deck.append(g);
      g.animate([{ transform: "none", opacity: 1 }, { transform: dir ? `translateX(${dir * 70}%) rotate(${dir * 7}deg)` : "translateY(30px) scale(.9)", opacity: 0 }], { duration: 240, easing: "cubic-bezier(.3,.1,.6,1)" }).onfinish = () => g.remove();
      setTimeout(() => g.remove(), 500);
      el().querySelector(".fc-card.top:not(.bye)")?.animate([{ transform: "translateY(16px) scale(.955)" }, { transform: "none" }], { duration: 200, easing: "cubic-bezier(.2,.8,.2,1)" });
    };
  }
  function act(what) {
    const x = cur();
    if (what === "close") return close();
    if (what === "undo") return rvUndo();
    if (what === "other") { rvList = rvList === "changes" ? "queries" : "changes"; rvRule = ""; id = 0; rvRender(); return; }
    if (!x) return;
    if (what === "show") return rvAct("show", [x.id]);
    if (what === "edit") { if (!x.can_edit) return; ed = { text: rvText(x) }; draw(); $("fcText").focus(); $("fcText").select(); return; }
    if (what === "cancel") { ed = null; draw(); el().querySelector(".fc-card.top").focus(); return; }
    const q = queue(), i = q.indexOf(x), next = (skip) => q.slice(i + 1).concat(q.slice(0, i)).find((y) => !skip || !skip(y))?.id || 0;
    if (what === "later") { if (q.length < 2) return; const go = slide(0); id = next(); later.delete(x.id); later.add(x.id); FX.play("tick"); draw(); go(); return; }
    if (what === "save") { const go = slide(1), t = ed.text, to = next(); if (rvSave(x.id, t, () => { ed = null; id = to; })) { rvRender(); go(); } return; }
    const go = slide(what === "reject" ? -1 : 1);
    if (what === "same") { const k = rvKey(x), ids = q.filter((y) => rvKey(y) === k).map((y) => y.id); id = next((y) => rvKey(y) === k); rvAct("accept", ids); }
    else { id = next(); rvAct(what, [x.id]); }
    go();
  }
  function key(e) {
    if (!on) {
      if (e.key.toLowerCase() === "f" && !e.ctrlKey && !e.altKey && !e.metaKey && !pending && !/^(input|textarea|select)$/i.test(e.target.tagName || "") && document.querySelectorAll(".overlay:not(.hidden), .drawer.open").length === 0 && !$("rvFocus").classList.contains("hidden") && !$("rvFocus").disabled) { e.preventDefault(); open(); return true; }
      return false;
    }
    const k = e.key.toLowerCase();
    if (e.target.id === "fcText") {
      if (k === "escape") { e.preventDefault(); act("cancel"); }
      else if (k === "enter" && !e.isComposing && (e.ctrlKey || (cur()?.kind !== "queries" && !e.shiftKey))) { e.preventDefault(); act("save"); }
      return true;
    }
    if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); rvUndo(); return true; }
    if (e.ctrlKey || e.altKey || e.metaKey) return true;
    const a = { arrowright: "accept", a: "accept", arrowleft: "reject", r: "reject", arrowdown: "later", s: "later", e: "edit", g: "show", escape: "close" }[k];
    if (a && !(e.repeat && a !== "later")) { e.preventDefault(); if (!ed || a === "close") act(a); }
    return true;
  }
  function bind() {
    el().onclick = (e) => { const b = e.target.closest("[data-fc]"); if (b) act(b.dataset.fc); };
    el().addEventListener("input", (e) => { if (e.target.id === "fcText" && ed) ed.text = e.target.value; });
  }
  return { open, close, key, bind, sync: () => { if (on) draw(); }, at: (i) => { if (on && i) { id = i; ed = null; const x = RV.get(i); if (x && x.kind !== rvList) rvList = x.kind; } }, get on() { return on; } };
})();

/* ------------------------------------------------------------ Ctrl+K: no animation, it is used too often for that */
const Palette = (() => {
  let list = [], at = 0, back = null;
  const isOpen = () => !$("palette").classList.contains("hidden");
  const press = (id) => () => $(id).click();
  function commands() {
    const c = [], add = (t, s, run, ok = true, more = "") => { if (ok) c.push({ t, s, run, more }); };
    const usable = (id) => !$(id).disabled && $(id).getClientRects().length > 0, open = (k) => [...RV.values()].filter((x) => !rvSt(x) && x.kind === k).length;
    add($("runLabel").textContent.trim(), "Run", press("btnRun"), usable("btnRun"), "start apply");
    add("Preview: count changes, edit nothing", "Run", press("btnScan"), usable("btnScan"), "scan");
    add("Stop the run", "Run", press("btnStop"), wasBusy);
    add("Focus review: one at a time", "Review", () => { if (!["changes", "queries"].includes(rvList)) rvList = open("changes") ? "changes" : "queries"; rvRender(); Focus.open(); }, !wasBusy && open("changes") + open("queries") > 0);
    add(rvGrouped ? "List changes in the order of the text" : "Group changes by rule", "Review", press("rvGroup"), RV.size > 0, "stack group");
    add("Undo the last decision", "Review", rvUndo, rvPast.length > 0 && !wasBusy);
    ["changes", "queries", "skipped", "accepted", "rejected"].forEach((f) => add(`Show ${f}`, "Review", () => { showTab("feed"); document.querySelector(`#stats button[data-f="${f}"]`).click(); }, RV.size > 0));
    add("Validate a copyedit", "Tools", press("btnValidate"), usable("btnValidate"), "check excel report");
    add("Ask for a change (experimental)", "Tools", () => Ask.open(), usable("btnAsk"), "ai gemini custom script own rule prompt recommend");
    add("Console", "Tools", () => showTab("console"), true, "messages"); add("Log files", "Tools", press("btnLogs"), true, "folder");
    add("Refresh the documents", "Tools", press("btnDocs"));
    add("Settings", "Settings", openDrawer); add(document.documentElement.dataset.theme === "dark" ? "Light mode" : "Dark mode", "Settings", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"), true, "theme colour");
    add(FX.sound ? "Turn sounds off" : "Turn sounds on", "Settings", press("btnSound"), true, "mute"); add(FX.motion ? "Turn animations off" : "Turn animations on", "Settings", press("optMotion"));
    add("Fold or unfold the sidebar", "Settings", toggleSide);
    if (!wasBusy) document.querySelectorAll("#askMode button").forEach((b) => add(b.textContent.trim(), "How to apply", () => b.click(), !b.classList.contains("on")));
    if (!wasBusy) [...$("profile").options].forEach((o) => add(o.textContent.trim(), "Title profile", () => { $("profile").value = o.value; $("profile").dispatchEvent(new Event("change", { bubbles: true })); }, !o.selected));
    navGroups().forEach((g) => add(navLabel(g), "Category", () => setNav("g:" + g), true, g));
    RULES.forEach((r) => c.push({ t: r.title, s: actLabel(r), on: selected.has(r.id), rule: true, more: `${r.group} ${r.text || ""}`, run: () => openInfo(r.id) }));
    return c;
  }
  function find(q) {
    const all = commands(), w = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!w.length) return all.filter((x) => !x.rule && x.s !== "Category" && x.s !== "Title profile");
    return all.map((x) => {
      const t = x.t.toLowerCase(), s = x.s.toLowerCase(), m = x.more ? x.more.toLowerCase() : ""; let n = x.rule ? 0 : 0.5;
      for (const a of w) { const p = t.indexOf(a); if (p === 0) n += 6; else if (p > 0) n += /\W/.test(t[p - 1]) ? 4 : 2; else if (s.includes(a)) n += 3; else if (m.includes(a)) n += 1; else return null; }
      return { x, n };
    }).filter(Boolean).sort((a, b) => b.n - a.n).slice(0, 40).map((r) => r.x);
  }
  function mark() { [...$("plList").children].forEach((li, i) => { li.setAttribute("aria-selected", i === at); if (i === at) li.scrollIntoView({ block: "nearest" }); }); $("plText").setAttribute("aria-activedescendant", list.length ? `pl${at}` : ""); }
  function draw() {
    list = find($("plText").value); at = 0;
    $("plList").innerHTML = list.map((x, i) => `<li role="option" id="pl${i}" data-i="${i}">${x.rule ? `<i class="pl-dot${x.on ? " on" : ""}" title="${x.on ? "On" : "Off"}"></i>` : '<i class="pl-cmd"></i>'}<span>${esc(x.t)}</span><em>${esc(x.s)}</em></li>`).join("") || '<li class="pl-none muted">Nothing found. Try a word from the rule, or its number such as 2.17.</li>';
    mark();
  }
  function open() {
    if (isOpen()) return;
    if (document.querySelector(".overlay:not(.hidden)") || Focus.on) return;
    closeDrawer(); back = document.activeElement;
    $("palette").classList.remove("hidden"); $("plText").value = ""; draw(); $("plText").focus();
  }
  function close(refocus = true) { $("palette").classList.add("hidden"); if (refocus) back?.focus?.({ preventScroll: true }); }
  function run(i) { const x = list[i]; if (!x) return; close(false); x.run(); }
  function key(e) {
    if (!isOpen()) return false;
    const n = list.length, to = { ArrowDown: at + 1, ArrowUp: at - 1 }[e.key];
    if (e.key === "Escape" || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k")) { e.preventDefault(); close(); }
    else if (to !== undefined) { e.preventDefault(); if (n) { at = (to + n) % n; mark(); } }
    else if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); run(at); }
    else if (e.key === "Tab") e.preventDefault();
    return true;
  }
  function bind() {
    $("btnPalette").onclick = open;
    $("plText").oninput = draw;
    $("plList").onclick = (e) => { const li = e.target.closest("[data-i]"); if (li) run(+li.dataset.i); };
    $("plList").onpointermove = (e) => { const li = e.target.closest("[data-i]"); if (li && +li.dataset.i !== at) { at = +li.dataset.i; [...$("plList").children].forEach((c, i) => c.setAttribute("aria-selected", i === at)); } };
    $("palette").onpointerdown = (e) => { if (e.target === $("palette")) close(); };
  }
  return { open, close, key, bind };
})();

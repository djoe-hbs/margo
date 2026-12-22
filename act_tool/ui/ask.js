// Margo – Ask (experimental): describe a change in plain words. Gemini writes a small script for Margo, or reads the text
// after you agree; you tick the places you want. The changes then go to the review list like all others.

const Ask = (() => {
  let step = "idle", d = null, on = new Set(), ver = -1, sent = false, back = null, kept = false, err = "", msg = "", text = "";
  const IDEAS = ["Change “utilize” to “use”, also in its other forms", "Make “in vitro” and “in vivo” italic everywhere",
    "Rewrite passive sentences in section 2 in the active voice", "Which terms are spelled in more than one way?"];
  const isOpen = () => !$("askOverlay").classList.contains("hidden");
  const n = (k, w) => `${k.toLocaleString("en")} ${w}${k === 1 ? "" : "s"}`;
  const mine = () => RULES.filter((r) => r.custom);
  const ready = () => !!(AI && AI.enabled && AI.keys.length);
  const busy = () => step === "busy";

  function open(t = "") {
    if (wasBusy || rvBusy || isOpen() || document.querySelector(".overlay:not(.hidden)")) return;
    closeDrawer(); back = document.activeElement;
    if (step === "applied" || step === "busy") step = "idle";
    if (t) { text = t; step = "idle"; }
    $("askOverlay").classList.remove("hidden");
    document.querySelectorAll(".sidebar, .main-col").forEach((e) => (e.inert = true));
    FX.play("open"); draw();
  }
  function close() {
    if (busy()) api().stop();
    if (busy()) step = "idle";
    $("askOverlay").classList.add("hidden");
    document.querySelectorAll(".sidebar, .main-col").forEach((e) => (e.inert = false));
    back?.isConnected && back.focus({ preventScroll: true });
  }
  function start(message, call) { step = "busy"; msg = message; err = ""; sent = true; draw(); call(); }
  function go() {
    if (step === "idle") {
      text = $("askText").value.trim();
      if (!text || !ready() || !hasDoc) { $("askText").focus(); return; }
      kept = false;
      start("Gemini is working out how to do it…", () => api().ask($("doc").value, text));
    } else if (step === "consent") start("Gemini is reading the text…", () => api().ask_read(true));
    else if (step === "results" && on.size) start("Making the changes in Word…", () => { lastJob = "run"; runOpen = false; api().ask_apply([...on], $("author").value); });
    else if (step === "answer") { step = "idle"; draw(); }
  }

  async function poll(s, isBusy) {
    if (!sent) { if (s.ask) ver = s.ask[0]; return; }
    if (isBusy) { if (s.message && s.message !== msg) { msg = s.message; const e = $("askMsg"); if (e) e.textContent = msg; } return; }
    if (!s.ask || s.ask[0] === ver) return;
    sent = false; ver = s.ask[0];
    const got = await api().ask_get();
    if (!isOpen()) { step = "idle"; return; }
    if (got.step === "applied") { step = "applied"; close(); return; }
    if (got.step === "error" || got.step === "stopped" || s.status === "error" || !["consent", "results", "answer"].includes(got.step)) {
      step = "idle"; err = got.step === "stopped" ? "Stopped. Nothing was changed." : got.error || s.message || "That did not work."; draw(); return;
    }
    d = got; step = got.step; on = new Set(d.items.filter((i) => !i.advice && !i.warn).map((i) => i.n));
    draw();
  }

  /* ---- drawing */
  const body = {
    idle: () => `
      ${err ? `<div class="notice warn" role="alert">${esc(err)}</div>` : ""}
      ${ready() ? "" : `<div class="notice found ask-key">Turn on AI assist and add a Gemini key first. <button class="btn small" data-a="settings">Open Settings</button></div>`}
      <div><label class="ask-l" for="askText">What should be changed or checked?</label>
      <textarea id="askText" rows="3" maxlength="4000" placeholder="Say it in your own words. An example helps.">${esc(text)}</textarea>
      <div class="chips ask-ideas">${IDEAS.map((t, i) => `<button class="chip" data-idea="${i}">${esc(t)}</button>`).join("")}</div></div>
      <p class="muted small ask-safe">Only this request is sent to Google’s Gemini. If Gemini has to read the chapter, Margo asks you first. Nothing changes in Word until you have seen the list.</p>
      ${mine().length ? `<div><h3>My rules</h3><ul class="ask-mine">${mine().map((r) => `<li><span>${esc(r.title)}</span><button class="link" data-a="info" data-id="${esc(r.id)}">About</button><button class="link danger-text" data-a="delete" data-id="${esc(r.id)}">Delete</button></li>`).join("")}</ul>
      <p class="muted small">They run without Gemini. Switch them on under “My rules” in the rule list.</p></div>` : ""}`,
    busy: () => `<div class="ask-busy">${PAGE_ART("work")}<p id="askMsg" role="status">${esc(msg)}</p></div>`,
    consent: () => `<p class="ask-ex">${esc(d.explain)}</p>
      <div class="notice found">For this, Gemini has to read the text. ${n(d.paras, "paragraph")} (${n(d.chars, "character")})${d.section ? `, section “${esc(d.section)}”,` : ""} will be sent to Google. Make sure your job allows it.</div>
      <p class="muted small">You will get a list of suggestions. Nothing is changed yet.</p>`,
    answer: () => `<div class="ask-ex ask-long">${esc(d.explain)}</div><p class="muted small">Answer by ${esc(d.model || "Gemini")}. It can be wrong and does not know your style sheet.</p>`,
    results: () => {
      const edits = d.items.filter((i) => !i.advice).length, adv = d.items.length - edits;
      return `<p class="ask-ex">${esc(d.explain)}</p>${d.warn ? `<div class="notice warn">${esc(d.warn)}</div>` : ""}
      ${d.summary ? `<div class="quote ask-long">${esc(d.summary)}</div>` : ""}
      ${d.steps.length ? `<details class="ask-script"><summary>The script: ${n(d.steps.length, "step")}</summary><ol>${d.steps.map((s) => `<li>Find <code>${esc(s.find)}</code> and ${vis(s.do)}</li>`).join("")}</ol><p class="muted small">${esc(d.where)}. Margo runs these steps itself; Gemini has not seen the chapter.</p></details>` : ""}
      ${d.items.length ? `<div class="ask-top"><label><input type="checkbox" id="askAll"> <span id="askCount"></span></label>${adv ? `<span class="muted small">Tick a note to add it as an author query</span>` : ""}</div>
      <ul class="ask-list" id="askList">${d.items.map(row).join("")}</ul>`
      : `<div class="ask-none">${PAGE_ART("done")}<p>Nothing was found${d.steps.length ? " by the script" : ""}.</p>${d.steps.length ? `<button class="btn small" data-a="read">Let Gemini read the text instead…</button>` : ""}</div>`}`;
    },
  };
  function row(i) {
    const same = i.new === null || i.new === i.old;
    return `<li class="${i.advice ? "adv" : ""}"><label><input type="checkbox" data-n="${i.n}"${on.has(i.n) ? " checked" : ""}>
      <span class="ask-t">${vis(i.before)}${same ? `<mark>${vis(i.old)}</mark>` : `<del>${vis(i.old)}</del>${i.old && i.new ? " " : ""}<ins>${vis(i.new)}</ins>`}${vis(i.after)}
      ${i.fmt ? `<small>${esc(i.fmt.replace("=on", " on").replace("=off", " off"))}</small>` : ""}${i.query ? `<small class="q">${esc(i.query)}</small>` : ""}${i.note ? `<small>${esc(i.note)}</small>` : ""}${i.warn ? `<small class="w">${esc(i.warn)}</small>` : ""}</span>
      <em>¶ ${i.para + 1}</em></label></li>`;
  }
  function draw() {
    const B = $("askBody"), r = step === "results";
    B.innerHTML = (body[step] || body.idle)();
    B.scrollTop = 0;
    $("askTitle").textContent = { consent: d?.title, results: d?.title, answer: d?.title, busy: "One moment" }[step] || "Ask for a change";
    $("askGo").textContent = { consent: "Send the text", answer: "Ask something else" }[step] || "Ask";
    $("askGo").classList.toggle("hidden", busy() || (r && !d.items.length));
    $("askGo").disabled = step === "idle" && (!ready() || !hasDoc);
    $("askBack").textContent = busy() ? "Stop" : step === "idle" || step === "answer" ? "Close" : "Back";
    $("askKeep").classList.toggle("hidden", !(r && d.steps.length));
    $("askKeep").disabled = kept; $("askKeep").textContent = kept ? "Kept in My rules" : "Keep as a rule";
    count();
    // never the button that sends the text or changes Word: a second Enter must not press it
    (step === "idle" ? $("askText") : $("askAll") || $("askBack")).focus();
  }
  function count() {
    if (step !== "results") return;
    $("askGo").textContent = `Apply ${on.size}`; $("askGo").disabled = !on.size;
    const a = $("askAll");
    if (a) { a.checked = on.size === d.items.length; a.indeterminate = on.size > 0 && on.size < d.items.length; $("askCount").textContent = `${on.size} of ${n(d.items.length, "place")} chosen`; }
  }
  async function rules(call) {
    const r = await call;
    if (r?.error) { toast(r.error, "warn", true); return null; }
    if (r?.rules) { RULES = r.rules; for (const id of [...selected]) if (!RULES.some((x) => x.id === id)) selected.delete(id); renderRules(); selectionChanged(); }
    return r;
  }

  function key(e) {
    if (!isOpen()) return false;
    if (!$("infoOverlay").classList.contains("hidden")) { if (e.key === "Escape") closeInfo(); return true; }
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Enter" && e.target.id === "askText" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); }
    return true;
  }
  function bind() {
    $("btnAsk").onclick = () => open();
    $("askClose").onclick = close;
    $("askGo").onclick = go;
    $("askBack").onclick = () => { if (busy()) { api().stop(); return; } if (["consent", "results"].includes(step)) { step = "idle"; draw(); } else close(); };
    $("askKeep").onclick = async () => {
      $("askKeep").disabled = true;
      if (await rules(api().ask_save())) { kept = true; toast("Kept. You find it under “My rules” in the rule list.", "book"); }
      draw();
    };
    $("askBody").onclick = async (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.idea) { text = $("askText").value = IDEAS[+b.dataset.idea]; $("askText").focus(); return; }
      const a = b.dataset.a;
      if (a === "settings") { text = $("askText").value; close(); openDrawer(); }
      else if (a === "read") start("Counting the text…", () => api().ask_read(false));
      else if (a === "info") openInfo(b.dataset.id);
      else if (a === "delete") {
        if (!b.classList.contains("confirm")) { b.classList.add("confirm"); b.textContent = "Delete it?"; return; }
        text = $("askText").value;
        await rules(api().ask_delete(b.dataset.id)); draw();
      }
    };
    $("askBody").onchange = (e) => {
      const t = e.target;
      if (t.id === "askAll") { on = new Set(t.checked ? d.items.map((i) => i.n) : []); $("askList").querySelectorAll("[data-n]").forEach((c) => (c.checked = t.checked)); }
      else if (t.dataset.n) t.checked ? on.add(+t.dataset.n) : on.delete(+t.dataset.n);
      count();
    };
    $("askBody").oninput = (e) => { if (e.target.id === "askText") text = e.target.value; };
  }
  return { open, close, key, bind, poll };
})();

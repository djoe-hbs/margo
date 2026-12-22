"""Runs the real ui/index.html + app.js in headless Microsoft Edge with a mock pywebview API, clicks through
the console and AI-assist UI, and checks the DOM. Skipped if Edge is not installed."""
import json
import os
import re
import subprocess
import tempfile

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(HERE, "ui")
EDGE = [p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)]

MOCK = r"""
<script>
window.__errors = [];
window.addEventListener('error', e => window.__errors.push(String(e.message)));
window.addEventListener('unhandledrejection', e => window.__errors.push('promise: ' + (e.reason && e.reason.message || e.reason)));
(() => {
const calls = []; window.__calls = calls;
const rules = (ready) => [
  {id:"0.4", group:"0 General & spelling", title:"US spelling", act:"0.4", text:"t", mode:"AUTO", applicable:true, why:"", default:true, ai:false},
  {id:"AI-COLON", group:"AI assist (Gemini)", title:"Lowercase after a colon (AI)", act:"1.16", text:"t", mode:"CONFIRM",
   applicable:ready, why: ready ? "" : "turn on AI assist", default:false, ai:true},
  {id:"AI-INCL", group:"AI assist (Gemini)", title:"Inclusive language (AI)", act:"0.7", text:"t", mode:"FLAG",
   applicable:ready, why:"", default:false, ai:true}];
let AIS = {enabled:false, model:"gemini-3.5-flash-lite", models:["gemini-3.5-flash-lite","gemini-3.5-flash"], ready:false,
  keys:[{id:"k1",label:"Main",hint:"…abcd",state:"limited",wait:35,msg:"Quota"},
        {id:"k2",label:"Backup",hint:"…wxyz",state:"ok"},
        {id:"k3",label:"Old",hint:"…dead",state:"invalid",msg:"API key not valid."}]};
window.__askN = 0;
window.__askStep = (next, st) => { window.__st = {busy:true, status:"asking", message:"Gemini is reading the text… part 1 of 2", ask:[window.__askN, "busy"]};
  setTimeout(() => { window.__ask = {items:[], steps:[], explain:"It changes <b>words</b>.", title:"My request", ...next}; window.__st = {busy:false, status:"asked", message:"Ready", ask:[++window.__askN, next.step], ...st}; }, 700); };
let conQueue = [];
window.__pushConsole = (lines) => conQueue.push(...lines);
window.__pending = null;
const F = (id, status, tab, item, b, a) => ({id, status, tab, item, what:"Do it.", para:id, rule:"x", note:"", reason: status === "Query Pending" ? "Please check" : "",
  include:true, reviewed:false, before:b, after:a, track:[["The ","keep",[]],[b,"del",[]],[a,"ins",["italic"]]]});
window.__F = [F(1,"Query Pending","Other rules","Language edit","big","<i>large</i>"), F(2,"Query Pending","Other rules","Spelling","colour","color"), F(3,"Fixed","Case","Heading","HI","Hi")];
const reply = (err) => ({ai: AIS, rules: rules(AIS.enabled && AIS.keys.length > 0), error: err || null});
const api = {
  get_init: async () => ({docs:[{name:"t.docx", full:"t"}], active:"t", profiles:["p.yaml"], profile:"p.yaml",
     profile_info:{title:"", language:"en", spelling:"US", subject:[], color:"K"}, author:"Me",
     app:{name:"Margo", version:"9.9.9", tagline:"x", guidelines:"y"}, options:{}, rules:rules(false), selected:null,
     theme:"light", open_groups:["AI assist (Gemini)"], ai:AIS, demo_ui:null, open_info:null}),
  rv_show: async (i) => { calls.push(["rv_show", i]); return true; },
  rv_accept: async (l) => { calls.push(["rv_accept", l]); return true; },
  rv_edit: async (i, t) => { calls.push(["rv_edit", i, t]); window.__st = {...(window.__st || {}), rv_busy:true}; return true; },
  rv_restore: async (l) => { calls.push(["rv_restore", l]); window.__st = {...(window.__st || {}), rv_busy:true}; return true; },
  rv_reject: async (l) => { calls.push(["rv_reject", l]); window.__st = {...(window.__st || {}), rv_busy:true}; return true; },
  poll: async (since, conSince, rvRun, rvVer) => { calls.push(["poll", conSince, rvRun, rvVer]); const c = conQueue; conQueue = [];
     return {status:"ready", message:"", busy:false, progress:[0,0], counts:{}, totals:{}, log:[], log_len:0,
             pending: window.__pending, console: c, ...(window.__st || {})}; },
  ai_set: async (o) => { calls.push(["ai_set", o]);
     if (o.model !== undefined && /\s/.test(o.model)) return reply("bad model name");
     if (o.enabled !== undefined) AIS = {...AIS, enabled: o.enabled};
     if (o.model) AIS = {...AIS, model: o.model}; return reply(); },
  ai_add_key: async (k, l) => { calls.push(["ai_add_key", k]);
     if (k.length < 20) return reply("That doesn't look like an API key");
     AIS = {...AIS, keys:[...AIS.keys, {id:"k9", label:"Key 4", hint:"…" + k.slice(-4), state:"untested"}]}; return reply(); },
  ai_remove_key: async (id) => { calls.push(["ai_remove_key", id]); AIS = {...AIS, keys: AIS.keys.filter(k => k.id !== id)}; return reply(); },
  ai_move_key: async (id, d) => { calls.push(["ai_move_key", id, d]); return reply(); },
  ai_rename_key: async (id, l) => { calls.push(["ai_rename_key", id, l]); AIS = {...AIS, keys: AIS.keys.map(k => k.id === id ? {...k, label:l} : k)}; return reply(); },
  ai_test: async () => { calls.push(["ai_test"]); return reply(); },
  ai_get: async () => { calls.push(["ai_get"]); return reply(); },
  val_load: async (d) => { calls.push(["val_load", d]); window.__st = {busy:true, status:"reading", message:"Reading"};
     setTimeout(() => window.__st = {busy:false, status:"val_ready", val_authors:[{name:"Tagging QC",count:90},{name:"Pat Lee",count:12}]}, 400); return true; },
  val_run: async (a, o) => { calls.push(["val_run", a, o]); window.__st = {busy:true, status:"validating", progress:[1,2]};
     setTimeout(() => window.__st = {busy:false, status:"validated", message:"done"}, 400); return true; },
  val_get: async () => ({name:"t.docx", tabs:[{tab:"Case", items:["Heading"]},{tab:"Other rules", items:["Spelling","Language edit"]}],
     findings: window.__F}),
  val_update: async (ids, p) => { calls.push(["val_update", ids, p]); const f = window.__F.find(x => x.id === ids[0]);
     const g = {...f, ...(p.status ? {status:p.status} : {}), ...("include" in p ? {include:p.include} : {}), reviewed:true};
     window.__F = window.__F.map(x => x.id === g.id ? g : x); return [g]; },
  val_export: async () => { calls.push(["val_export"]); return {path:"C:/r.xlsx", name:"r.xlsx"}; },
  ask: async (d, t) => { calls.push(["ask", d, t]); window.__askStep(window.__askNext); return true; },
  ask_read: async (c) => { calls.push(["ask_read", c]); window.__askStep(window.__askNext); return true; },
  ask_apply: async (l, a) => { calls.push(["ask_apply", l, a]); window.__askStep({step:"applied"}, {status:"done", totals:{applied:l.length}}); return true; },
  ask_get: async () => window.__ask,
  ask_save: async () => { calls.push(["ask_save"]); return {id:"MY-1", rules:[...rules(true), {id:"MY-1", group:"My rules (experimental)", title:"Client rule", act:"–", text:"t", mode:"CONFIRM", applicable:true, why:"", default:false, ai:false, custom:true}]}; },
  ask_delete: async (i) => { calls.push(["ask_delete", i]); return {rules: rules(true)}; },
  console_clear: async () => { calls.push(["console_clear"]); return true; },
  console_copy: async () => { calls.push(["console_copy"]); return true; },
};
window.pywebview = {api: new Proxy(api, {get: (t, n) => t[n] || (async (...a) => { calls.push([n, ...a]); return true; })})};
})();
</script>
"""

TESTS = r"""
<script>
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const R = []; const ok = (name, cond, info) => R.push({name, ok: !!cond, info: info === undefined ? "" : String(info)});
const has = (n) => window.__calls.some(c => c[0] === n);
const last = (n) => [...window.__calls].reverse().find(c => c[0] === n);
const click = (el) => el.dispatchEvent(new MouseEvent("click", {bubbles: true}));
const key = (k, target) => (target || document).dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true}));
(async () => {
  try {
  window.dispatchEvent(new Event("pywebviewready"));
  await sleep(800);
  // ---- rules list
  const aiRows = [...document.querySelectorAll('.rule')].filter(r => r.dataset.id.startsWith("AI-"));
  ok("AI rules listed", aiRows.length === 2, aiRows.length + " errors=" + window.__errors.join(" | ") + " rules=" + document.querySelectorAll(".rule").length);
  ok("AI rules show Gemini badge", aiRows.every(r => r.querySelector('.ai-mini')));
  ok("AI rules disabled until ready", aiRows.every(r => r.classList.contains('na')) && /turn on AI assist/.test(aiRows[0].textContent));
  // ---- console: lines, badge, tab, clear, copy
  window.__pushConsole([{n:1,t:"10:00:00",level:"info",src:"Word",msg:"Read 3 paragraphs"},
                        {n:2,t:"10:00:01",level:"warn",src:"Gemini",msg:"Main hit its limit"},
                        {n:3,t:"10:00:02",level:"error",src:"Rule",msg:"<b>boom</b>"}]);
  await sleep(700);
  ok("console lines added", document.querySelectorAll('#console li').length === 3, document.querySelectorAll('#console li').length);
  ok("console escapes HTML", document.querySelector('#console li.error .cm').textContent === "<b>boom</b>" && !document.querySelector('#console b'));
  ok("badge counts warnings while hidden", document.getElementById('conBadge').textContent === "2" && !document.getElementById('conBadge').classList.contains('hidden'),
     document.getElementById('conBadge').textContent);
  ok("poll asks only for new console lines", last("poll")[1] === 3, last("poll")[1]);
  click(document.querySelector('#actTabs button[data-t="console"]'));
  await sleep(50);
  ok("console tab shows pane", !document.getElementById('paneConsole').classList.contains('hidden') && document.getElementById('paneFeed').classList.contains('hidden'));
  ok("opening console clears badge", document.getElementById('conBadge').classList.contains('hidden'));
  ok("line count shown", /3 lines/.test(document.getElementById('conCount').textContent), document.getElementById('conCount').textContent);
  click(document.getElementById('btnConCopy')); await sleep(50);
  ok("copy calls backend", has("console_copy"));
  click(document.getElementById('btnConClear')); await sleep(100);
  ok("clear calls backend", has("console_clear"));
  ok("clear empties console", document.querySelectorAll('#console li').length === 0);
  ok("clear disables buttons", document.getElementById('btnConClear').disabled && document.getElementById('btnConCopy').disabled);
  window.__pushConsole([{n:4,t:"10:00:03",level:"ok",src:"Run",msg:"after clear"}]);
  await sleep(600);
  ok("new lines after clear still arrive", document.querySelectorAll('#console li').length === 1);
  click(document.querySelector('#actTabs button[data-t="feed"]'));
  // ---- AI settings
  click(document.getElementById('btnSettings')); await sleep(200);
  ok("drawer refreshes AI state", has("ai_get"));
  const rows = document.querySelectorAll('#aiKeys .key-row');
  ok("three key rows", rows.length === 3, rows.length);
  ok("resting key shows countdown", /Resting 35s/.test(rows[0].textContent), rows[0].querySelector('.kst').textContent);
  ok("working key shows Works", rows[1].querySelector('.kst').textContent === "Works");
  ok("rejected key shows reason", rows[2].querySelector('.kst').textContent === "Rejected" && /not valid/.test(rows[2].textContent));
  ok("first up / last down disabled", rows[0].querySelector('[data-act=up]').disabled && rows[2].querySelector('[data-act=down]').disabled);
  ok("keys never rendered in full", !/KEY_|AIza/.test(document.getElementById('aiKeys').innerHTML));
  click(rows[1].querySelector('[data-act=up]')); await sleep(50);
  ok("move up sends -1", JSON.stringify(last("ai_move_key")) === JSON.stringify(["ai_move_key","k2",-1]));
  let del = document.querySelectorAll('#aiKeys .key-row')[2].querySelector('[data-act=del]');
  click(del); await sleep(30);
  ok("delete asks first", del.textContent === "Remove?" && !has("ai_remove_key"));
  click(del); await sleep(80);
  ok("second click removes", last("ai_remove_key") && last("ai_remove_key")[1] === "k3" && document.querySelectorAll('#aiKeys .key-row').length === 2);
  // rename
  document.querySelector('#aiKeys .kname').click(); await sleep(30);
  const inp = document.querySelector('#aiKeys .kedit');
  ok("rename opens editor", !!inp);
  inp.value = "Primary"; key("Enter", inp); inp.dispatchEvent(new Event("blur")); await sleep(80);
  ok("rename sent once", window.__calls.filter(c => c[0] === "ai_rename_key").length === 1 && last("ai_rename_key")[2] === "Primary");
  // add key: error keeps input, success clears it
  const nk = document.getElementById('aiNewKey');
  nk.value = "short"; click(document.getElementById('aiAdd')); await sleep(80);
  ok("bad key: error toast, input kept", nk.value === "short" && document.querySelector('.toast.err'));
  nk.value = "KEY_new_xxxxxxxxxxxxxxxxxxxxxxxx9999"; key("Enter", nk); await sleep(80);
  ok("good key via Enter: added and cleared", nk.value === "" && document.querySelectorAll('#aiKeys .key-row').length === 3);
  ok("password field hides the key", nk.type === "password");
  // enable -> rules become available
  const on = document.getElementById('aiOn'); on.checked = true; on.dispatchEvent(new Event("change")); await sleep(100);
  ok("enable sends ai_set", last("ai_set")[1].enabled === true);
  const aiRows2 = [...document.querySelectorAll('.rule')].filter(r => r.dataset.id.startsWith("AI-"));
  ok("AI rules become selectable", aiRows2.length === 2 && aiRows2.every(r => !r.classList.contains('na')));
  // model: typed, datalist, validation error restores
  const m = document.getElementById('aiModel');
  ok("model is a text field with suggestions", m.tagName === "INPUT" && document.querySelectorAll('#aiModels option').length === 2 && m.value === "gemini-3.5-flash-lite");
  m.value = "gemini-9-custom"; m.dispatchEvent(new Event("change")); await sleep(80);
  ok("typed model sent", last("ai_set")[1].model === "gemini-9-custom" && m.value === "gemini-9-custom");
  const n0 = window.__calls.filter(c => c[0] === "ai_set").length;
  m.value = "gemini-9-custom"; m.dispatchEvent(new Event("change")); await sleep(50);
  ok("unchanged model not re-sent", window.__calls.filter(c => c[0] === "ai_set").length === n0);
  m.focus(); m.value = "bad name"; m.dispatchEvent(new Event("change")); await sleep(80);
  ok("invalid model: error shown", !!document.querySelector('.toast.err'));
  m.value = "half typed"; key("Escape", m); await sleep(30);
  ok("Escape restores model", m.value === "gemini-9-custom", m.value);
  ok("Escape in a field keeps settings open", document.getElementById('drawer').classList.contains('open'));
  click(document.getElementById('aiTest')); await sleep(100);
  ok("test keys calls backend and re-enables button", has("ai_test") && !document.getElementById('aiTest').disabled && document.getElementById('aiTest').textContent === "Test keys");
  // shortcuts blocked while drawer open
  window.__pending = {rule:"AI-COLON", act:"1.16", title:"T", text:"x", mode:"CONFIRM", note:"n · suggested by Gemini",
     old:"Cost", new:"cost", query:null, fmt:"", ai:true, index:1, count:2, para:3, style:"Text",
     context:{before:"a: ", match:"Cost", after:" b"}};
  await sleep(600);
  key("s");  await sleep(50);
  ok("shortcuts off while settings open", !has("decide"));
  key("Escape"); await sleep(100);
  ok("Escape closes drawer", !document.getElementById('drawer').classList.contains('open'));
  ok("Gemini chip on AI pause", !document.getElementById('rvAi').classList.contains('hidden'));
  const skOpen = () => !document.getElementById('skipOverlay').classList.contains('hidden');
  const nDecide = () => (window.__calls || []).filter((c) => c[0] === "decide").length;
  key("s"); await sleep(80);
  ok("S asks before skipping", skOpen() && !has("decide"));
  ok("skip dialog shows the change", /Cost/.test(document.getElementById('skChange').textContent) &&
     /cost/.test(document.getElementById('skChange').textContent), document.getElementById('skChange').textContent);
  key("Escape"); await sleep(50);
  ok("Escape cancels the skip", !skOpen() && !has("decide") && !document.getElementById('review').classList.contains('hidden'));
  key("Enter", document.getElementById('bAccept')); await sleep(10);
  const acceptedFirst = has("decide") && last("decide")[1].action === "accept";
  ok("Enter on the review still accepts (dialog closed)", acceptedFirst, JSON.stringify(last("decide")));
  await sleep(600);
  click(document.getElementById('bSkip')); await sleep(50);
  ok("Skip button asks first", skOpen() && last("decide")[1].action === "accept");
  click(document.getElementById('skNo')); await sleep(50);
  ok("Go back keeps the change pending", !skOpen() && last("decide")[1].action === "accept");
  click(document.getElementById('bSkip')); await sleep(50);
  key("Enter"); await sleep(50);
  ok("Enter in the dialog skips", !skOpen() && last("decide")[1].action === "skip", JSON.stringify(last("decide")));
  window.__pending = {...window.__pending, ai:false, rule:"3.2", index:2}; await sleep(600);
  ok("no Gemini chip on normal pause", document.getElementById('rvAi').classList.contains('hidden'));
  const before = nDecide();
  click(document.getElementById('bMore')); await sleep(30);
  click(document.getElementById('bSkipRule')); await sleep(50);
  ok("Skip rest of rule asks first", skOpen() && nDecide() === before &&
     /rest of this rule/.test(document.getElementById('skTitle').textContent), document.getElementById('skTitle').textContent);
  click(document.getElementById('skYes')); await sleep(50);
  ok("confirming skips the rest of the rule", !skOpen() && last("decide")[1].action === "skip_rule", JSON.stringify(last("decide")));
  window.__pending = {...window.__pending, index:1, count:5, mode:"FLAG", old:"x", new:null, query:"AU: Please check."};
  await sleep(600);
  click(document.getElementById('bSkip')); await sleep(50);
  ok("query skip dialog wording", /query/.test(document.getElementById('skTitle').textContent) &&
     /Please check/.test(document.getElementById('skChange').textContent), document.getElementById('skTitle').textContent);
  window.__pending = null; await sleep(600);
  ok("dialog closes if the run moves on", !skOpen());
  // ---- help text of buttons: on top of everything, inside the window
  { document.scrollingElement.scrollTop = document.body.scrollTop = 0; for (let e = document.getElementById("btnSound"); e; e = e.parentElement) e.scrollTop = 0; await sleep(200);
    const tipEl = document.querySelector(".tip"), bad = [];
    for (const id of ["btnSound", "btnTheme", "btnDocs", "btnDefault"]) {
      const b = document.getElementById(id); b.dispatchEvent(new PointerEvent("pointerover", {bubbles:true})); await sleep(600);
      const r = tipEl.getBoundingClientRect(), q = b.getBoundingClientRect(); tipEl.style.pointerEvents = "auto";
      const top = [[r.left + 3, r.top + r.height / 2], [r.right - 3, r.top + r.height / 2], [r.left + r.width / 2, r.bottom - 3]].every(([x, y]) => document.elementFromPoint(x, y) === tipEl);
      tipEl.style.pointerEvents = "";
      if (!(tipEl.classList.contains("on") && tipEl.textContent === b.dataset.tip && top && r.left >= 0 && r.right <= innerWidth && (r.top >= q.bottom || r.bottom <= q.top))) bad.push([id, tipEl.className, tipEl.textContent, top, r.left, r.right, r.top, q.bottom]);
    }
    ok("help text is on top and inside the window", !bad.length, JSON.stringify(bad));
    document.body.dispatchEvent(new PointerEvent("pointerover", {bubbles:true})); ok("help text goes away", !tipEl.classList.contains("on")); }
  // ---- validation report
  const $v = (id) => document.getElementById(id), open = () => !$v('valOverlay').classList.contains('hidden');
  click($v('btnValidate')); await sleep(100);
  ok("validate opens and reads the document", open() && last("val_load")[1] === "t" && $v('vaGo').disabled);
  await sleep(1000);
  const boxes = [...document.querySelectorAll('#vaAuthors input')];
  ok("copyeditor preselected, tagging is not", boxes.length === 2 && !boxes[0].checked && boxes[1].checked && !$v('vaGo').disabled);
  boxes[1].click(); await sleep(30);
  ok("needs an author or an original file", $v('vaGo').disabled);
  boxes[1].click(); click($v('vaGo')); await sleep(1100);
  ok("runs with the chosen author", JSON.stringify(last("val_run")) === JSON.stringify(["val_run", ["Pat Lee"], null]), JSON.stringify(last("val_run")));
  const rowsV = () => document.querySelectorAll('#vaList li[data-i]').length;
  ok("starts with the findings to review", rowsV() === 2 && document.querySelector('.va-chip.on').dataset.v === "Query Pending", rowsV());
  ok("finding text is escaped", /<i>large<\/i>/.test(document.querySelector('#vaDetail .va-change').textContent), $v('vaDetail').textContent.slice(0, 80));
  key("1"); await sleep(80);
  ok("key 1 marks Fixed and moves on", JSON.stringify(last("val_update")) === JSON.stringify(["val_update", [1], {status:"Fixed"}]) && rowsV() === 1 &&
     /color/.test($v('vaDetail').textContent), JSON.stringify(last("val_update")));
  ok("validation keys don't reach the rule review", !window.__calls.slice(-3).some((c) => c[0] === "decide"));
  key("x"); await sleep(80);
  ok("X leaves a finding out", last("val_update")[2].include === false && /1 left out/.test($v('vaHint').textContent), $v('vaHint').textContent);
  click($v('vaShow')); await sleep(30);
  ok("Show in Word", last("val_show") && last("val_show")[1] === 2);
  click($v('vaGo')); await sleep(80);
  ok("export saves and opens the report", has("val_export") && has("val_open") && /r\.xlsx/.test(document.getElementById('toasts').textContent));
  key("Escape"); await sleep(50);
  ok("Escape closes validation", !open());
  window.__st = null;
  // ---- rule filters, action bar, results filters
  const E = (id) => document.getElementById(id), hid = (id) => E(id).classList.contains('hidden');
  const ids = () => [...document.querySelectorAll('.rule')].map((r) => r.dataset.id).sort().join();
  const modeB = (m) => document.querySelector(`#modeFilters button[data-m="${m}"]`);
  const prefs = () => window.__calls.filter((c) => c[0] === "save_prefs" && c[1].open_groups).length;
  await sleep(400);
  ok("rule row shows its description", /ACT 0\.4 · t/.test(document.querySelector('.rule[data-id="0.4"]').textContent));
  ok("action bar is outside the scrolling columns", !E('btnRun').closest('.layout') && !E('btnStop').closest('.layout') && !hid('runButtons') && hid('progressWrap'));
  ok("no matches filter before a preview", hid('hitsFilter'));
  const selBefore = E('selSummary').textContent, savedGroups = prefs();
  click(modeB("FLAG")); await sleep(30);
  ok("Query filter shows only query rules", ids() === "AI-INCL" && modeB("FLAG").getAttribute("aria-pressed") === "true", ids());
  ok("a filter doesn't change the selection", E('selSummary').textContent === selBefore, E('selSummary').textContent);
  click(document.querySelector('.ghead')); await sleep(30);
  ok("closing a category under a filter is not remembered", prefs() === savedGroups);
  click(modeB("CONFIRM")); await sleep(30);
  ok("another filter replaces it", ids() === "AI-COLON", ids());
  click(modeB("CONFIRM")); await sleep(30);
  ok("second click clears the filter", ids().split(",").length === 3, ids());
  window.__st = {counts: {"0.4": 5, "AI-INCL": 0}}; await sleep(500);
  ok("matches filter appears with its count", !hid('hitsFilter') && E('hitsCount').textContent === "1");
  click(E('hitsFilter')); await sleep(30);
  ok("matches filter shows only rules with matches", ids() === "0.4", ids());
  click(E('hitsFilter')); await sleep(30);
  const L = [];
  for (let i = 0; i < 300; i++) L.push({rule:"0.4", action:"applied", old:"colour", new:"color", note:""});
  L.push({rule:"0.4", action:"edited", old:"a", new:"b", note:""}, {rule:"AI-INCL", action:"queried", old:"", new:"AU: Check.", note:""});
  window.__st = {busy:true, message:"Rule 1", progress:[1,2], log:L, log_len:L.length, totals:{applied:300, edited:1, queried:1}}; await sleep(700);
  ok("a run swaps the buttons for progress and Stop", hid('runButtons') && !hid('progressWrap') && !E('btnStop').disabled);
  // ---- review afterwards: cards, counters, accept and reject
  const card = (id, o) => ({id, kind:"changes", state:"", rule:"0.4", title:"US spelling", act:"0.4", mode:"AUTO", ai:false, para:id, page:3, before:"The ", old:"colour", new:"color", after:" is red.", fmt:"", note:"", query:"", err:"", edited:false, can_edit:true, ...o});
  const R = [];
  for (let i = 1; i <= 300; i++) R.push(card(i, i > 290 ? {rule:"3.2", title:"Prefixes", mode:"CONFIRM"} : {}));
  R.push(card(301, {kind:"queries", rule:"1.60", title:"Vague cross-reference", new:"", old:"next chapter", query:"AU: Which <b>chapter</b>?"}), card(302, {kind:"skipped", page:null, note:"Skipped by you"}), card(303, {kind:"gone"}));
  const rv = (items, ver, more) => { window.__st = {...window.__st, review:{run:7, ver, items}, ...more}; };
  const cards = () => [...document.querySelectorAll('#cards .rv')];
  const nOf = (f) => document.querySelector(`#stats button[data-f="${f}"] b`).textContent;
  const pick = async (f) => { click(document.querySelector(`#stats button[data-f="${f}"]`)); await sleep(20); };
  const cb = (n, k) => cards()[n].querySelector(`[data-rv="${k}"]`);
  rv(R, 303); await sleep(900);
  ok("changes are stacked by rule", document.querySelectorAll('#cards .rvg').length === 2 && cards().length === 0 && /US spelling/.test(document.querySelector('#cards .rvg').textContent) && /×290/.test(document.querySelector('#cards .rv-pairs').textContent), document.querySelector('#cards').textContent.slice(0, 160));
  click(E('rvGroup')); await sleep(30);
  ok("every change is listed during the run", cards().length === 300 && nOf("changes") === "300", cards().length);
  ok("nothing can be rejected while the run is busy", cb(0, "reject").disabled && cb(0, "accept").disabled && E('rvAcceptAll').disabled);
  rv([], 303, {busy:false}); await sleep(600);
  ok("buttons work once the run is over", !cb(0, "reject").disabled && !cb(0, "accept").disabled);
  ok("poll says what it already has", JSON.stringify(last("poll").slice(2)) === "[7,303]", last("poll"));
  ok("a card shows page, rule and change", /Page 3/.test(cards()[0].textContent) && /ACT 0\.4/.test(cards()[0].textContent) && cards()[0].querySelector("del").textContent === "colour" && cards()[0].querySelector("ins").textContent === "color", cards()[0].textContent);
  ok("the go button names the page", cb(0, "show").textContent === "Go to page 3 in Word");
  ok("step 2 folds away", E('runCard').classList.contains("mini"));
  click(cb(0, "accept")); await sleep(20);
  ok("accept moves the card", nOf("changes") === "299" && nOf("accepted") === "1" && JSON.stringify(last("rv_accept")[1]) === "[1]");
  click(cb(0, "reject")); await sleep(20);
  ok("reject asks Word, and you can go on meanwhile", JSON.stringify(last("rv_reject")[1]) === "[2]" && !cb(0, "reject").disabled && nOf("rejected") === "1");
  rv([card(2, {state:"rejected"})], 304, {rv_busy:true}); await sleep(500); rv([], 304, {rv_busy:false}); await sleep(500);
  ok("the rejected card moves when Word is done", nOf("changes") === "298" && nOf("rejected") === "1" && !cb(0, "reject").disabled);
  rv([card(3, {err:"This text was changed in Word"})], 305, {rv_note:{n:1, done:0, failed:1}}); await sleep(500);
  ok("a failed reject is explained on the card", /changed in Word/.test(cards()[0].querySelector(".rv-err").textContent) && nOf("changes") === "298");
  await pick("queries");
  ok("a query shows its comment as text", cards().length === 1 && /Which <b>chapter<\/b>/.test(cards()[0].textContent) && !cards()[0].querySelector(".cq b"));
  // ---- editing
  const kd = (el, k, o) => el.dispatchEvent(new KeyboardEvent("keydown", {key:k, bubbles:true, cancelable:true, ...o}));
  const type = (v) => { E("rvText").value = v; E("rvText").dispatchEvent(new Event("input", {bubbles:true})); };
  const nEdit = () => window.__calls.filter((c) => c[0] === "rv_edit").length;
  click(cb(0, "edit")); await sleep(20);
  ok("a query can be edited in place", E("rvText") && E("rvText").value === "AU: Which <b>chapter</b>?" && document.activeElement === E("rvText"));
  type("AU: Which section?"); await sleep(600);
  ok("the editor survives refreshes", E("rvText") && E("rvText").value === "AU: Which section?" && document.activeElement === E("rvText"));
  kd(E("rvText"), "Enter"); ok("Enter makes a new line in a query", nEdit() === 0);
  type("  "); kd(E("rvText"), "Enter", {ctrlKey:true}); ok("an empty query is refused", nEdit() === 0 && !!E("rvText"));
  type("AU: Which section?"); kd(E("rvText"), "Enter", {ctrlKey:true}); await sleep(20);
  ok("Ctrl+Enter saves the query", JSON.stringify(last("rv_edit").slice(1)) === '[301,"AU: Which section?"]' && !E("rvText"), last("rv_edit"));
  rv([R[300]], 306, {rv_busy:false}); await sleep(500);
  await pick("changes");
  click(cards()[2].querySelector("ins")); await sleep(20);
  ok("clicking the new text edits it", E("rvText") && E("rvText").value === "color" && cards()[2].classList.contains("editing"));
  kd(E("rvText"), "Escape"); await sleep(20);
  ok("Esc cancels", !E("rvText") && nEdit() === 1);
  cards()[2].focus(); kd(cards()[2], "e"); await sleep(20); type("hue"); kd(E("rvText"), "Enter"); await sleep(20);
  ok("keyboard: E edits, Enter saves", last("rv_edit")[2] === "hue" && nEdit() === 2, last("rv_edit"));
  rv([card(last("rv_edit")[1], {state:"accepted", new:"hue", edited:true})], 307, {rv_busy:false}); await sleep(500);
  await pick("accepted");
  ok("an edited change is accepted and marked", cards().some((c) => /Your wording/.test(c.textContent) && c.querySelector("ins").textContent === "hue"));
  rv([card(last("rv_edit")[1], {})], 308, {}); await sleep(500);
  await pick("changes");
  const focusId = () => document.activeElement.dataset.id;
  cards()[4].focus(); const c4 = focusId(); kd(document.activeElement, "ArrowDown"); await sleep(10);
  ok("arrow keys move between cards", focusId() === cards()[5].dataset.id && focusId() !== c4);
  await pick("skipped");
  ok("skipped entries have no buttons", cards().length === 1 && !cards()[0].querySelector(".rv-btns"));
  await pick("accepted");
  ok("an accepted change can still be rejected", cards().length === 1 && !cb(0, "accept") && !!cb(0, "reject"));
  await pick("changes");
  click(cards()[297].querySelector('[data-rv="rule"]')); await sleep(20);
  ok("a rule title shows only that rule", cards().length === 10 && !hid('rvOnly'), cards().length);
  const nRej = window.__calls.filter((c) => c[0] === "rv_reject").length;
  const press = (n) => E('rvRejectAll').dispatchEvent(new PointerEvent(n, {bubbles:true, button:0}));
  press("pointerdown"); await sleep(200); press("pointerup"); await sleep(50);
  ok("a short press rejects nothing", window.__calls.filter((c) => c[0] === "rv_reject").length === nRej);
  click(E('rvRejectAll')); await sleep(20);
  ok("reject all asks first", window.__calls.filter((c) => c[0] === "rv_reject").length === nRej && /Really reject 10/.test(E('rvRejectAll').textContent));
  click(E('rvAcceptAll')); await sleep(20);
  ok("accept all takes only the shown rule", last("rv_accept")[1].length === 10 && nOf("accepted") === "11" && nOf("changes") === "288" && hid('rvOnly'));
  press("pointerdown"); await sleep(1500); press("pointerup"); await sleep(50);
  ok("holding rejects all that are shown", last("rv_reject")[1].length === 288, last("rv_reject")[1].length);
  window.__st.rv_busy = false; await sleep(400);
  rv([card(1, {})], 1, {}); window.__st.review.run = 8; await sleep(600);
  // ---- stacks, undo, focus, Ctrl+K
  { const g = () => [1, 2, 3, 4, 5].map((i) => card(i, {lb:"First, the ", la:" is red and wide."})).concat(card(6, {rule:"3.2", title:"Prefixes", old:"co-op", new:"coop"}), card(7, {kind:"queries", rule:"1.60", title:"Vague", new:"", old:"next", query:"AU: Which?"}));
    rv(g(), 20, {rv_busy:false}); window.__st.review.run = 9; await sleep(600);
    const stk = () => document.querySelector('#cards .rvg'), undo = () => document.querySelector('.toast.undo [data-undo]');
    click(E('rvGroup')); await sleep(30);
    ok("a stack and a single card", document.querySelectorAll('#cards > li').length === 2 && stk() && cards().length === 1);
    click(stk().querySelector('[data-rv="fold"]')); await sleep(30);
    ok("a stack fans out", cards().length === 6 && stk().classList.contains("open"));
    click(cb(1, "accept")); await sleep(30);
    ok("one card of a stack can be accepted", nOf("changes") === "5" && stk().querySelector(".rv-n").textContent === "4" && /Accepted “color”/.test(E('toasts').textContent), E('toasts').textContent);
    ok("the ring counts", /1 of 7/.test(E('rvRing').textContent), E('rvRing').textContent);
    click(undo()); await sleep(30);
    const s1 = last("rv_restore")[1];
    ok("undo puts it back", nOf("changes") === "6" && s1.length === 1 && s1[0].state === "" && s1[0].text === "color", JSON.stringify(s1));
    rv(g(), 21, {rv_busy:false}); await sleep(500);
    click(stk().querySelector('[data-rv="gaccept"]')); await sleep(30);
    ok("a whole stack is accepted at once", last("rv_accept")[1].length === 5 && nOf("changes") === "1" && nOf("accepted") === "5", nOf("changes"));
    kd(document.body, "z", {ctrlKey:true}); await sleep(30);
    ok("Ctrl+Z brings the stack back", last("rv_restore")[1].length === 5 && nOf("changes") === "6");
    rv(g(), 22, {rv_busy:false}); await sleep(500);
    stk().focus(); kd(stk(), "r"); await sleep(20); const nr = last("rv_reject")[1].length;
    kd(document.activeElement, "r"); await sleep(20);
    ok("R twice rejects a stack", nr !== 5 && last("rv_reject")[1].length === 5 && nOf("rejected") === "5", nr);
    rv(g(), 23, {rv_busy:false}); await sleep(700);
    document.activeElement.blur(); click(E('rvFocus')); await sleep(30);
    const F = E('focus'), top = () => F.querySelector('.fc-card.top:not(.bye)');
    ok("focus shows the whole sentence", !F.classList.contains('hidden') && /First, the colour color is red and wide\./.test(top().querySelector('.fc-text').textContent), F.textContent.slice(0, 200));
    kd(top(), "ArrowRight"); await sleep(20); kd(top(), "ArrowLeft"); await sleep(20);
    ok("focus: right accepts, left rejects", /2 of 7/.test(F.textContent) && last("rv_accept")[1].length === 1 && last("rv_reject")[1].length === 1);
    kd(top(), "ArrowRight"); await sleep(20);
    ok("no waiting for Word in between", /3 of 7/.test(F.textContent));
    kd(top(), "z", {ctrlKey:true}); await sleep(20);
    ok("focus: undo returns to the card", /2 of 7/.test(F.textContent) && !!top());
    kd(top(), "e"); await sleep(20); E('fcText').value = "hue"; E('fcText').dispatchEvent(new Event("input", {bubbles:true})); kd(E('fcText'), "Enter"); await sleep(20);
    ok("focus: edit", /3 of 7/.test(F.textContent) && !E('fcText'));
    window.__st.rv_busy = false; await sleep(600); window.__st.rv_busy = false; await sleep(600); window.__st.rv_busy = false; await sleep(500);
    ok("jobs for Word go out in order", last("rv_edit")[2] === "hue", JSON.stringify(last("rv_edit")));
    kd(F, "Escape"); await sleep(20);
    ok("Esc leaves focus", F.classList.contains('hidden') && !document.querySelector('.main-col').inert);
    kd(document.body, "k", {ctrlKey:true}); await sleep(20);
    const say = (v) => { E('plText').value = v; E('plText').dispatchEvent(new Event("input", {bubbles:true})); };
    say("dark mode"); ok("Ctrl+K finds a setting", !E('palette').classList.contains('hidden') && /Dark mode|Light mode/.test(E('plList').firstElementChild.textContent), E('plList').textContent.slice(0, 80));
    say(RULES[0].title); kd(E('plText'), "Enter"); await sleep(30);
    ok("Ctrl+K opens a rule", E('palette').classList.contains('hidden') && !E('infoOverlay').classList.contains('hidden') && E('miTitle').textContent === RULES[0].title);
    closeInfo(); say; }
  rv([card(1, {})], 1, {rv_busy:false}); window.__st.review.run = 10; await sleep(600);
  ok("a new document starts a new list", cards().length === 1 && nOf("accepted") === "0", cards().length);
  window.__st = null; await sleep(500);
  ok("buttons return after the run", !hid('runButtons') && hid('progressWrap') && !hid('actionInfo'));
  // ---- sidebar
  const navB = (id) => [...document.querySelectorAll('#nav [data-nav]')].find((b) => b.dataset.nav === id);
  const lastPref = (k) => window.__calls.filter((c) => c[0] === "save_prefs" && k in c[1]).map((c) => c[1][k]).pop();
  if (window.innerWidth < 1020) {
    ok("a small window starts with icons only", E('sidebar').classList.contains('rail'));
    click(E('btnSideOpen')); await sleep(30);
  }
  ok("sidebar starts on All rules", navB("all").classList.contains("on") && E('navTitle').textContent === "All rules");
  ok("a category sits under its section", navB("s:text").nextElementSibling.contains(navB("g:0 General & spelling")));
  click(navB("g:0 General & spelling")); await sleep(30);
  ok("a category shows only its rules", ids() === "0.4" && E('navTitle').textContent === "General & spelling", ids());
  ok("its section is highlighted", navB("s:text").classList.contains("within") && navB("g:0 General & spelling").getAttribute("aria-current") === "page");
  ok("choosing a category doesn't change the selection", E('selSummary').textContent === selBefore, E('selSummary').textContent);
  click(document.querySelector('.ghead')); await sleep(30);
  ok("the only category shown stays open", document.querySelector('.group').classList.contains('open'));
  E('filter').value = "inclusive"; E('filter').dispatchEvent(new Event("input")); await sleep(30);
  ok("search looks in every category", ids() === "AI-INCL" && navB("all").classList.contains("on"), ids());
  click(navB("s:text")); await sleep(30);
  ok("a section shows its categories and clears the search", ids() === "0.4" && E('filter').value === "", ids());
  click(navB("s:text")); await sleep(30);
  ok("a second click folds the section", !navB("g:0 General & spelling") && JSON.stringify(lastPref("nav_closed")) === '["text"]');
  click(navB("s:text").querySelector(".nchev")); await sleep(30);
  ok("the arrow unfolds it", !!navB("g:0 General & spelling") && lastPref("nav_closed").length === 0);
  const rail = () => E('sidebar').classList.contains('rail'), wasRail = rail();
  click(E(wasRail ? 'btnSideOpen' : 'btnSide')); await sleep(30);
  ok("the sidebar collapses and expands", rail() !== wasRail);
  click(E(wasRail ? 'btnSide' : 'btnSideOpen')); await sleep(30);
  ok("and back", rail() === wasRail);
  click(E('btnNavProfile')); await sleep(60);
  ok("the profile row opens Settings on the profile", E('drawer').classList.contains('open') && document.activeElement === E('profile').nextElementSibling && E('navProfile').textContent === "p");
  click(E('btnCloseDrawer')); click(navB("all")); await sleep(30);
  ok("All rules shows everything again", ids().split(",").length === 3, ids());
  // theme still fine
  { const box = E('toasts'); box.innerHTML = ''; toast('Hello', 'pencil');
    ok("messages use drawn icons", !!box.querySelector('.ic svg.i-pencil .a-scribble'));
    const seen = document.body.innerText + [...document.querySelectorAll('[title],[aria-label]')].map((x) => x.title).join(' ');
    ok("no emoji on the page", !/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}]/u.test(seen), (seen.match(/.{0,12}[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}].{0,12}/u) || [''])[0]);
    ok("tree lines: one per sub-category", document.querySelectorAll('#nav .nav-kid').length === document.querySelectorAll('#nav .tree .lit').length); }
  // ---- Ask (experimental)
  window.__st = {}; await sleep(600);
  document.querySelectorAll(".overlay").forEach((o) => o.classList.add("hidden")); closeDrawer(); await sleep(50);
  const say = (t) => { E('askText').value = t; E('askText').dispatchEvent(new Event("input", {bubbles: true})); };
  const shown = (id) => !E(id).classList.contains("hidden"), item = (n, x) => ({n, para:n, before:"The ", old:"client", new:"customer", after:" paid.", query:"", note:"", warn:"", advice:false, fmt:"", ...x});
  AI = {...AI, enabled:false}; click(E('btnAsk')); await sleep(60);
  ok("Ask opens from the sidebar", shown('askOverlay') && document.activeElement === E('askText') && /Experimental/.test(E('askOverlay').textContent));
  ok("Ask needs a key", E('askGo').disabled && /Gemini key/.test(E('askBody').textContent));
  key("Escape", E('askText')); await sleep(50);
  ok("Esc closes Ask", !shown('askOverlay') && !document.querySelector('.main-col').inert);
  AI = {...AI, enabled:true, keys:[{id:"k"}]}; click(E('btnAsk')); await sleep(60);
  ok("Ask says what is sent", /asks you first/.test(E('askBody').textContent));
  say("client to customer <x>");
  window.__askNext = {step:"consent", paras:214, chars:61230};
  key("Enter", E('askText')); await sleep(400);
  ok("Ask sends the request", last("ask")[2] === "client to customer <x>" && shown('askOverlay') && E('askBack').textContent === "Stop" && !shown('askGo'));
  ok("progress is shown", /part 1 of 2/.test(E('askMsg').textContent), E('askMsg') && E('askMsg').textContent);
  await sleep(900);
  ok("the text needs consent", /214 paragraphs \(61,230 characters\)/.test(E('askBody').textContent) && E('askGo').textContent === "Send the text" && !has("ask_read"), E('askBody').textContent);
  ok("Enter can't send the text by accident", document.activeElement !== E('askGo'));
  ok("Gemini's text is escaped", !E('askBody').querySelector(".ask-ex b"));
  window.__askNext = {step:"results", items:[item(0), item(1, {warn:"Changes a number"}), item(2, {advice:true, new:null, note:"Check it"})]};
  click(E('askGo')); await sleep(1300);
  ok("consent is passed on", last("ask_read")[1] === true);
  const tick = (n) => E('askList').querySelector(`[data-n="${n}"]`);
  ok("doubtful places and notes start unticked", tick(0).checked && !tick(1).checked && !tick(2).checked && E('askGo').textContent === "Apply 1", E('askGo').textContent);
  ok("no script, nothing to keep", !shown('askKeep'));
  click(tick(1)); tick(1).dispatchEvent(new Event("change", {bubbles: true}));
  ok("ticking counts", E('askGo').textContent === "Apply 2" && E('askAll').indeterminate, E('askGo').textContent);
  click(E('askGo')); await sleep(1300);
  ok("Apply sends the ticked places and closes", JSON.stringify(last("ask_apply")[1]) === "[0,1]" && !shown('askOverlay'), JSON.stringify(last("ask_apply")));
  window.__st = {...window.__st, status:"ready"}; await sleep(300);
  click(E('btnAsk')); await sleep(60);
  ok("the last request is still there", E('askText').value === "client to customer <x>");
  window.__askNext = {step:"results", items:[item(0)], where:"In headings", steps:[{find:"\\bclient\\b", do:"replace with “customer”"}]};
  click(E('askGo')); await sleep(1300);
  ok("the script can be read", /client/.test(E('askBody').querySelector(".ask-script code").textContent) && /In headings/.test(E('askBody').textContent) && shown('askKeep'));
  click(E('askKeep')); await sleep(100);
  ok("a script becomes a rule", has("ask_save") && E('askKeep').disabled && RULES.some((r) => r.id === "MY-1") && !selected.has("MY-1"));
  click(E('askBack')); await sleep(60);
  ok("my rules are listed", /Client rule/.test(E('askBody').querySelector(".ask-mine").textContent));
  const delB = () => E('askBody').querySelector('[data-a="delete"]');
  click(delB()); await sleep(60);
  ok("deleting asks first", !has("ask_delete") && /Delete it/.test(delB().textContent));
  click(delB()); await sleep(100);
  ok("then deletes", last("ask_delete")[1] === "MY-1" && !RULES.some((r) => r.id === "MY-1"));
  window.__askNext = {step:"results", items:[], steps:[{find:"x", do:"delete"}], where:""};
  click(E('askGo')); await sleep(1300);
  window.__askNext = {step:"consent", paras:1, chars:5};
  click(E('askBody').querySelector('[data-a="read"]')); await sleep(1300);
  ok("nothing found: offers to read, with consent again", last("ask_read")[1] === false && E('askGo').textContent === "Send the text");
  click(E('askBack')); await sleep(60);
  window.__askNext = {step:"error", error:"Quota <b>used</b>"};
  click(E('askGo')); await sleep(1300);
  ok("an error keeps the request", /Quota <b>/.test(E('askBody').querySelector(".notice.warn").textContent) && E('askText').value === "client to customer <x>");
  click(E('askClose')); await sleep(60);
  ok("Ask closes", !shown('askOverlay'));
  ok("no JS errors", window.__errors.length === 0, window.__errors.join(" | "));
  } catch (e) { R.push({name: "harness crashed", ok: false, info: e && e.stack || String(e)}); }
  const pre = document.createElement("pre"); pre.id = "__results"; pre.textContent = JSON.stringify(R);
  document.body.appendChild(pre);
})();
</script>
"""


@pytest.mark.skipif(not EDGE, reason="Microsoft Edge not installed")
def test_ui_in_headless_edge():
    html = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
    base = "file:///" + UI.replace("\\", "/") + "/"
    html = re.sub(r'href="style\.css[^"]*"', lambda _m: f'href="{base}style.css"', html)
    html = re.sub(r'(href|src)="((?:fx|icons|focus|ask)\.(?:css|js))[^"]*"', lambda m: f'{m[1]}="{base}{m[2]}"', html)
    html = re.sub(r'<script src="app\.js[^"]*"></script>',
                  lambda _m: MOCK + f'<script src="{base}app.js"></script>' + TESTS, html)
    d = tempfile.mkdtemp()
    page = os.path.join(d, "harness.html")
    with open(page, "w", encoding="utf-8") as f:
        f.write(html)
    out = subprocess.run([EDGE[0], "--headless=new", "--disable-gpu", "--no-first-run", "--allow-file-access-from-files",
                          f"--user-data-dir={os.path.join(d, 'profile')}", "--virtual-time-budget=90000", "--dump-dom",
                          "file:///" + page.replace("\\", "/")], capture_output=True, text=True, encoding="utf-8", timeout=120)
    m = re.search(r'<pre id="__results">(.*?)</pre>', out.stdout, re.S)
    assert m, "harness produced no results:\n" + out.stdout[-2000:] + out.stderr[-2000:]
    import html as h
    results = json.loads(h.unescape(m.group(1)))
    failed = [f"{r['name']}: {r['info']}" for r in results if not r["ok"]]
    print(f"{len(results)} UI checks")
    assert len(results) >= 170 and not failed, "\n".join(failed)

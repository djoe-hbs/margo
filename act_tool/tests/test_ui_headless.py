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
  poll: async (since, conSince) => { calls.push(["poll", conSince]); const c = conQueue; conQueue = [];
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
  // theme still fine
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
    html = re.sub(r'<script src="app\.js[^"]*"></script>',
                  lambda _m: MOCK + f'<script src="{base}app.js"></script>' + TESTS, html)
    d = tempfile.mkdtemp()
    page = os.path.join(d, "harness.html")
    with open(page, "w", encoding="utf-8") as f:
        f.write(html)
    out = subprocess.run([EDGE[0], "--headless=new", "--disable-gpu", "--no-first-run", "--allow-file-access-from-files",
                          f"--user-data-dir={os.path.join(d, 'profile')}", "--virtual-time-budget=20000", "--dump-dom",
                          "file:///" + page.replace("\\", "/")], capture_output=True, text=True, encoding="utf-8", timeout=120)
    m = re.search(r'<pre id="__results">(.*?)</pre>', out.stdout, re.S)
    assert m, "harness produced no results:\n" + out.stdout[-2000:] + out.stderr[-2000:]
    import html as h
    results = json.loads(h.unescape(m.group(1)))
    failed = [f"{r['name']}: {r['info']}" for r in results if not r["ok"]]
    print(f"{len(results)} UI checks")
    assert len(results) >= 40 and not failed, "\n".join(failed)

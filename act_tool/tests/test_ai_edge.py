"""Edge cases for Gemini support, against a programmable fake Gemini server (no network, no real key).

Client: every error class, retry delays, time-outs, dead network, non-JSON bodies, schema rejection,
fenced / list / cut-off / blocked answers, thought parts, cancellation, concurrent use.
Rules: matching with thin spaces and curly quotes, repeated phrases, position checks for the colon and
numeral rules, malformed items, protected URLs, lone surrogates, bad-batch splitting, caching per
paragraph and per model, large documents. GUI API: key management, readiness, console."""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ai  # noqa: E402
from console import con  # noqa: E402

K1 = "KEY_ONE_aaaaaaaaaaaaaaaaaaaaaaaaaaaa1111"
K2 = "KEY_TWO_bbbbbbbbbbbbbbbbbbbbbbbbbbbb2222"
K3 = "KEY_THREE_cccccccccccccccccccccccccc3333"


def ok_answer(obj=None, text=None, finish="STOP", parts=None):
    t = text if text is not None else json.dumps(obj if obj is not None else {"items": []})
    return 200, {"candidates": [{"content": {"parts": parts or [{"text": t}]}, "finishReason": finish}]}


def err(code, status, msg, reason=None, retry=None):
    details = []
    if reason:
        details.append({"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason})
    if retry:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry})
    return code, {"error": {"code": code, "status": status, "message": msg, "details": details}}


class Fake(BaseHTTPRequestHandler):
    behave = None       # fn(key, path, body, n) -> (code, payload) | ("raw", code, bytes) | ("sleep", s, result)
    calls = []
    lock = threading.Lock()

    def log_message(self, *a):
        pass

    def _handle(self, body):
        key = self.headers.get("x-goog-api-key", "")
        with Fake.lock:
            Fake.calls.append((key, self.path, body))
            n = len(Fake.calls)
        res = Fake.behave(key, self.path, body, n) if Fake.behave else ok_answer()
        if res[0] == "sleep":
            time.sleep(res[1])
            res = res[2]
        if res[0] == "raw":
            code, data = res[1], res[2]
            ctype = "text/html"
        else:
            code, data, ctype = res[0], json.dumps(res[1]).encode(), "application/json"
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            pass

    def do_GET(self):
        self._handle(None)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._handle(json.loads(raw.decode("utf-8")))


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = ai.BASE_URL
    ai.BASE_URL = f"http://127.0.0.1:{srv.server_address[1]}"
    yield srv
    ai.BASE_URL = old
    srv.shutdown()


@pytest.fixture(autouse=True)
def reset():
    Fake.behave = None
    Fake.calls = []
    yield
    ai.service = None


def svc_with(*keys, model=None):
    s = ai.GeminiService({}, store=ai.MemoryStore())
    for k in keys:
        s.add_key(k)
    s.set_options(enabled=True, model=model)
    return s


def gen(s, prompt="hi", schema={"type": "OBJECT"}):
    return s.generate_json("sys", prompt, schema)


def keys_used():
    return [c[0] for c in Fake.calls]


# =============================================================================== client: errors per key
@pytest.mark.parametrize("res,state", [
    (err(429, "RESOURCE_EXHAUSTED", "Quota exceeded"), "limited"),
    (err(403, "PERMISSION_DENIED", "Your API key was reported as leaked."), "invalid"),
    (err(401, "UNAUTHENTICATED", "Request had invalid authentication credentials."), "invalid"),
    (err(400, "INVALID_ARGUMENT", "API key expired. Please renew the API key.", reason="API_KEY_EXPIRED"), "invalid"),
    (err(500, "INTERNAL", "Internal error"), "error"),
    (err(503, "UNAVAILABLE", "The model is overloaded."), "error"),
    (("raw", 502, b"<html>Bad Gateway</html>"), "error"),
])
def test_each_failure_moves_to_next_key(server, res, state):
    Fake.behave = lambda key, path, body, n: res if key == K1 else ok_answer()
    s = svc_with(K1, K2)
    _, label, _ = gen(s)
    assert label == "Key 2"
    assert s.public()["keys"][0]["state"] == state


def test_rate_limit_without_retry_info_rests_60s(server):
    Fake.behave = lambda key, path, body, n: err(429, "RESOURCE_EXHAUSTED", "Quota") if key == K1 else ok_answer()
    s = svc_with(K1, K2)
    gen(s)
    assert 55 <= s.public()["keys"][0]["wait"] <= 60


def test_short_rate_limit_on_every_key_is_waited_out(server):
    def b(key, path, body, n):
        return err(429, "RESOURCE_EXHAUSTED", "Slow down", retry="1.5s") if n <= 2 else ok_answer()
    Fake.behave = b
    s = svc_with(K1, K2)
    t0 = time.time()
    _, label, _ = gen(s)
    assert 1.3 <= time.time() - t0 < 6
    assert keys_used() == [K1, K2, K1]


def test_request_errors_do_not_blame_the_key(server):
    Fake.behave = lambda *a: err(400, "INVALID_ARGUMENT", "Invalid JSON payload received.")
    s = svc_with(K1, K2)
    with pytest.raises(ai.AIError) as e:
        gen(s, schema=None)
    assert "refused" in str(e.value)
    assert len(Fake.calls) == 1 and s.public()["keys"][0]["state"] == "untested"


def test_dead_network_gives_clear_error(server):
    old = ai.BASE_URL
    ai.BASE_URL = "http://127.0.0.1:9"          # nothing listens there
    t0 = time.time()
    try:
        s = svc_with(K1, K2)
        with pytest.raises(ai.AIError) as e:
            gen(s)
        assert "Can't reach" in str(e.value) and time.time() - t0 < 15
    finally:
        ai.BASE_URL = old


def test_timeout_moves_to_next_key(server):
    old = ai.TIMEOUT
    ai.TIMEOUT = 1
    try:
        Fake.behave = lambda key, path, body, n: ("sleep", 2.5, ok_answer()) if key == K1 else ok_answer()
        s = svc_with(K1, K2)
        _, label, _ = gen(s)
        assert label == "Key 2" and s.public()["keys"][0]["state"] == "error"
    finally:
        ai.TIMEOUT = old


def test_schema_rejected_retries_without_schema(server):
    def b(key, path, body, n):
        if "responseSchema" in body["generationConfig"]:
            return err(400, "INVALID_ARGUMENT", 'Invalid JSON payload received. Unknown name "responseSchema"')
        assert "JSON only" in body["contents"][0]["parts"][0]["text"]
        return ok_answer(text='Sure:\n```json\n{"items": [{"p": 1}]}\n```')
    Fake.behave = b
    data, _, _ = gen(svc_with(K1))
    assert data == {"items": [{"p": 1}]}


@pytest.mark.parametrize("res,expect", [
    (ok_answer(text='```json\n{"items": []}\n```'), {"items": []}),
    (ok_answer(text='[{"p": 0}]'), {"items": [{"p": 0}]}),
    (ok_answer(parts=[{"text": "thinking...", "thought": True}, {"text": '{"items": []}'}]), {"items": []}),
    (ok_answer(text='{"items": []}', finish="MAX_TOKENS"), {"items": []}),
])
def test_answer_shapes(server, res, expect):
    Fake.behave = lambda *a: res
    data, _, _ = gen(svc_with(K1))
    assert data == expect


@pytest.mark.parametrize("res", [
    ok_answer(text='{"items": [{"p": 0, "quote": "cut', finish="MAX_TOKENS"),
    ok_answer(text="I cannot help with that."),
    (200, {"promptFeedback": {"blockReason": "SAFETY"}}),
    ok_answer(text="", finish="SAFETY"),
])
def test_unusable_answers_raise_bad_answer(server, res):
    Fake.behave = lambda *a: res
    with pytest.raises(ai.AIBadAnswer):
        gen(svc_with(K1))


def test_cancel_interrupts_waiting(server):
    Fake.behave = lambda *a: err(429, "RESOURCE_EXHAUSTED", "x", retry="15s")
    s = svc_with(K1)
    threading.Timer(0.5, s.cancel.set).start()
    t0 = time.time()
    with pytest.raises(ai.AICancelled):
        gen(s)
    assert time.time() - t0 < 3


def test_concurrent_requests_share_key_state(server):
    Fake.behave = lambda key, path, body, n: err(429, "RESOURCE_EXHAUSTED", "q") if key == K1 else ok_answer()
    s = svc_with(K1, K2)
    out, errs = [], []

    def run():
        try:
            out.append(gen(s)[1])
        except Exception as e:      # pragma: no cover
            errs.append(e)
    ts = [threading.Thread(target=run) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs and out == ["Key 2"] * 8
    # requests already in flight may all hit key 1 once; after that it rests and is skipped
    Fake.calls = []
    ts = [threading.Thread(target=run) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert K1 not in keys_used() and len(out) == 16


def test_key_never_in_url_or_console(server):
    s = svc_with(K1)
    s.test_keys()
    gen(s)
    assert all(K1 not in c[1] for c in Fake.calls)
    assert K1 not in con.text()


# =============================================================================== rules: matching & validation
def make_doc(tmp_path, paras):
    import samples
    from docx_snapshot import OfflineDoc
    p = str(tmp_path / "t.docx")
    samples.build_docx(p, [(st, t) for st, t in paras])
    return OfflineDoc(p)


def scan(doc, ids, profile="default_US.yaml"):
    from core import Ctx
    from engine import Lexicons, load_profile, load_rules, scan_rule
    from rules import ai_assist
    rules = {r.id: r for r in load_rules()}
    prof = load_profile(os.path.join(HERE, "profiles", profile))
    prof["_ai_ready"] = True
    lex = Lexicons(os.path.join(HERE, "lexicons"))
    ai_assist.begin_job(ids)
    out = {}
    for rid in ids:
        out[rid] = scan_rule(rules[rid], Ctx(doc.snap, prof, lex, font=doc.font, formatted=doc.formatted))
    return out


def answer_items(items):
    return lambda key, path, body, n: ok_answer({"items": items}) if path.endswith(":generateContent") else ok_answer()


@pytest.fixture()
def fresh():
    from rules import ai_assist
    ai_assist.clear_cache()
    ai.service = svc_with(K1)
    return ai.service


def test_thin_spaces_and_curly_quotes_are_matched_and_kept(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "Each 5 mL sample were stored at 4 °C."),
                              ("Text", "He called it “the best methods” and the data shows it is.")])
    Fake.behave = answer_items([
        {"p": 0, "check": "AI-GRAMMAR", "quote": "5 mL sample were stored", "replacement": "5 mL samples were stored", "reason": "agreement"},
        {"p": 1, "check": "AI-GRAMMAR", "quote": 'it "the best methods" and', "replacement": 'it "the best method" and', "reason": "x"},
    ])
    h = scan(doc, ["AI-GRAMMAR"])["AI-GRAMMAR"]
    assert [(x.old, x.new) for x in h] == [
        ("5 mL sample were stored", "5 mL samples were stored"),          # thin space kept
        ("it “the best methods” and", "it “the best method” and")]  # curly quotes kept


def test_repeated_phrase_gets_one_hit_per_occurrence(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "The cells was washed, then the cells was dried and the cells was fixed.")])
    it = {"p": 0, "check": "AI-GRAMMAR", "quote": "cells was", "replacement": "cells were", "reason": "agreement"}
    Fake.behave = answer_items([it, it, it, it])          # one too many
    h = scan(doc, ["AI-GRAMMAR"])["AI-GRAMMAR"]
    assert sorted(x.start for x in h) == [4, 31, 55]


@pytest.mark.parametrize("text,quote,repl,ok", [
    ("Three things matter: Cost and speed.", "matter: Cost", "matter: cost", True),
    ("Three things matter: “Cost” and speed.", "matter: “Cost", "matter: “cost", True),
    ("We met Cost and Speed in Paris today.", "met Cost and", "met cost and", False),     # no colon
    ("Three things matter: Cost and speed.", "matter: Cost and", "Matter: cost and", False),  # 2 letters
    ("Three things matter: Cost and speed.", "matter: Cost", "matter: costs", False),
])
def test_colon_rule_position_checks(server, fresh, tmp_path, text, quote, repl, ok):
    doc = make_doc(tmp_path, [("Text", text)])
    Fake.behave = answer_items([{"p": 0, "check": "AI-COLON", "quote": quote, "replacement": repl, "reason": "r"}])
    assert bool(scan(doc, ["AI-COLON"])["AI-COLON"]) is ok


@pytest.mark.parametrize("text,quote,ok", [
    ("250 samples were collected from the river.", "250 samples were collected", True),
    ("It rained. 250 samples were collected from the river.", "250 samples were collected", True),
    ("It rained. (250 samples were collected from the river.)", "250 samples were collected", True),
    ("We say that 250 samples were collected from the river.", "250 samples were collected", False),
    ("See Table 2.1. 3 samples failed.", "3 samples failed", True),
])
def test_numeral_rule_needs_sentence_start(server, fresh, tmp_path, text, quote, ok):
    doc = make_doc(tmp_path, [("Text", text)])
    Fake.behave = answer_items([{"p": 0, "check": "AI-NUMSTART", "quote": quote,
                                 "replacement": "A total of " + quote, "reason": "r"}])
    assert bool(scan(doc, ["AI-NUMSTART"])["AI-NUMSTART"]) is ok


def test_malformed_items_are_ignored_safely(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "Three things matter: Cost, speed and reliability."),
                              ("Text", "A second paragraph that is long enough to be sent.")])
    Fake.behave = answer_items([
        "not a dict", 42, None, {}, {"p": "0", "check": "AI-COLON", "quote": "matter: Cost", "replacement": "matter: cost"},
        {"p": 0, "check": "AI-COLON", "quote": 7, "replacement": "x"},
        {"p": 0, "check": "NOPE", "quote": "matter: Cost", "replacement": "matter: cost"},
        {"p": 1, "check": "AI-COLON", "quote": "matter: Cost", "replacement": "matter: cost"},    # wrong paragraph
        {"p": 99, "check": "AI-COLON", "quote": "matter: Cost", "replacement": "matter: cost"},
        {"p": 0, "check": "AI-COLON", "quote": "matter: Cost", "replacement": None},
        {"p": 0, "check": "AI-COLON", "quote": "matter: Cost", "replacement": "matter: cost", "reason": ["list"]},
    ])
    h = scan(doc, ["AI-COLON"])["AI-COLON"]
    assert [(x.para, x.old, x.new) for x in h] == [(0, "matter: Cost", "matter: cost")]


def test_url_and_code_are_never_touched(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "Data are at https://example.com/Data-Sets and is public for everyone."),
                              ("Code", "x = 1  # The data is here, and are fine")])
    Fake.behave = answer_items([{"p": 0, "check": "AI-GRAMMAR", "quote": "example.com/Data-Sets", "replacement": "example.com/data-sets"}])
    h = scan(doc, ["AI-GRAMMAR"])["AI-GRAMMAR"]
    assert h == []
    sent = json.dumps([c[2] for c in Fake.calls if c[2]])
    assert "x = 1" not in sent                         # code paragraphs are never sent


def test_queries_get_au_prefix_and_default_text(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "The chairman asked the manpower team to blacklist two suppliers.")])
    Fake.behave = answer_items([
        {"p": 0, "check": "AI-INCL", "quote": "chairman", "query": "Consider 'chair'.", "reason": "gendered"},
        {"p": 0, "check": "AI-INCL", "quote": "manpower", "query": "", "reason": "gendered"},
    ])
    h = scan(doc, ["AI-INCL"])["AI-INCL"]
    assert [x.query for x in h] == ["AU: Consider 'chair'.", "AU: Please check “manpower”. gendered"]


def test_lone_surrogate_is_sent_safely(server, fresh, tmp_path):
    from docx_snapshot import OfflineDoc  # noqa: F401
    doc = make_doc(tmp_path, [("Text", "Sample text with a broken character here and more words after it.")])
    p = doc.snap.paras[0]
    p.text = p.text.replace("broken", "bro\ud835en")          # simulate what Word can hand us
    Fake.behave = answer_items([])
    scan(doc, ["AI-GRAMMAR"])
    prompt = Fake.calls[-1][2]["contents"][0]["parts"][0]["text"]
    assert "bro�en" in prompt


def test_bad_batch_is_split_and_only_the_bad_paragraph_skipped(server, fresh, tmp_path):
    from rules import ai_assist
    paras = [("Text", f"Paragraph number {i} has an error that are obvious to anyone.") for i in range(6)]
    paras[3] = ("Text", "POISON paragraph that makes the fake model answer nonsense every time.")
    doc = make_doc(tmp_path, paras)

    def b(key, path, body, n):
        prompt = body["contents"][0]["parts"][0]["text"]
        if "POISON" in prompt:
            return ok_answer(text="{broken json")
        ps = json.loads(prompt.split("Paragraphs (JSON):\n", 1)[1])
        return ok_answer({"items": [{"p": x["p"], "check": "AI-GRAMMAR", "quote": "error that are",
                                     "replacement": "error that is", "reason": "agreement"} for x in ps]})
    Fake.behave = b
    old = ai_assist.CHUNK_CHARS
    ai_assist.CHUNK_CHARS = 10000                      # everything in one batch first
    try:
        h = scan(doc, ["AI-GRAMMAR"])["AI-GRAMMAR"]
    finally:
        ai_assist.CHUNK_CHARS = old
    assert sorted(x.para for x in h) == [0, 1, 2, 4, 5]
    assert "not checked" in con.text()


def test_every_batch_bad_raises(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "Only paragraph, and the fake model always answers with garbage text.")])
    Fake.behave = lambda *a: ok_answer(text="garbage")
    with pytest.raises(ai.AIError):
        scan(doc, ["AI-GRAMMAR"])


def test_large_document_batches_and_cache(server, fresh, tmp_path):
    from rules import ai_assist
    doc = make_doc(tmp_path, [("Text", f"Sentence {i}: " + "word " * 40) for i in range(120)])
    Fake.behave = answer_items([])
    scan(doc, ["AI-GRAMMAR", "AI-COLON"])
    n_first = len(Fake.calls)
    total = sum(len(p.text) for p in doc.snap.paras)
    assert n_first >= total // ai_assist.CHUNK_CHARS and n_first <= total // ai_assist.CHUNK_CHARS + 2
    scan(doc, ["AI-GRAMMAR", "AI-COLON"])
    assert len(Fake.calls) == n_first                  # Apply after Preview: all cached
    doc.snap.paras[5].text += " Edited."               # one paragraph changed (e.g. by another rule)
    scan(doc, ["AI-GRAMMAR", "AI-COLON"])
    assert len(Fake.calls) == n_first + 1
    sent = json.loads(Fake.calls[-1][2]["contents"][0]["parts"][0]["text"].split("Paragraphs (JSON):\n", 1)[1])
    assert [x["p"] for x in sent] == [5]
    ai.service.set_options(model="gemini-other")       # another model: fresh answers
    scan(doc, ["AI-GRAMMAR"])
    assert len(Fake.calls) > n_first + 1


def test_german_profile_tells_gemini_the_language(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "Die Proben wurden bei Raumtemperatur gelagert und danach gemessen.")])
    Fake.behave = answer_items([])
    scan(doc, ["AI-GRAMMAR"], profile="default_DE.yaml")
    assert "Language: German" in Fake.calls[-1][2]["contents"][0]["parts"][0]["text"]


def test_short_and_non_text_paragraphs_not_sent(server, fresh, tmp_path):
    doc = make_doc(tmp_path, [("Text", "Too short."), ("Text", "12345 67890 12345 67890 12345 67890"),
                              ("Refs", "1. A. Author, Some reference title that is quite long, J. Chem. 2020, 1, 1.")])
    Fake.behave = answer_items([])
    assert scan(doc, ["AI-GRAMMAR"])["AI-GRAMMAR"] == []
    assert not [c for c in Fake.calls if c[1].endswith(":generateContent")]


# =============================================================================== GUI API
@pytest.fixture()
def api(tmp_path, monkeypatch):
    import act_gui
    monkeypatch.setattr(act_gui, "SETTINGS", str(tmp_path / "settings.json"))
    return act_gui.Api(ai_store=ai.MemoryStore())


def test_api_key_flow_and_rule_readiness(server, api, tmp_path):
    ready = lambda r: {x["id"]: x["applicable"] for x in r["rules"]}["AI-COLON"]  # noqa: E731
    r = api.ai_add_key("nope")
    assert r["error"] and not ready(r)
    r = api.ai_add_key(K1)
    assert r["error"] is None and not ready(r)                 # added, but AI assist still off
    r = api.ai_set({"enabled": True})
    assert ready(r)
    r = api.ai_set({"model": "bad model name"})
    assert r["error"] and r["ai"]["model"] == ai.DEFAULT_MODEL
    r = api.ai_set({"model": "gemini-x-1"})
    assert r["ai"]["model"] == "gemini-x-1"
    saved = open(tmp_path / "settings.json", encoding="utf-8").read()
    assert K1 not in saved and "gemini-x-1" in saved
    r = api.ai_test()
    assert r["ai"]["keys"][0]["state"] == "ok"
    kid = r["ai"]["keys"][0]["id"]
    r = api.ai_remove_key(kid)
    assert r["ai"]["keys"] == [] and not ready(r)
    r = api.ai_set({"enabled": False})
    assert not ready(r)


def test_api_console_poll_and_clear(api):
    con.info("hello from test", "T")
    s = api.poll(0, 0)
    assert any(x["msg"] == "hello from test" for x in s["console"])
    last = max(x["n"] for x in s["console"])
    assert api.poll(0, last)["console"] == []
    api.console_clear()
    assert api.poll(0, 0)["console"] == []


@pytest.mark.parametrize("text,quote,ok", [
    ("Note the following: Smith and Jones proposed it, as Smith later confirmed.", "following: Smith", False),
    ("Note the following: Smith et al. proposed it first in their paper.", "following: Smith", False),
    ("Two parts follow: FTIR spectra and the XRD data of every sample.", "follow: FTIR", False),
    ("Two parts follow: Spectra were taken, and then the data were fitted.", "follow: Spectra", True),
])
def test_colon_rule_keeps_proper_nouns(server, fresh, tmp_path, text, quote, ok):
    doc = make_doc(tmp_path, [("Text", text)])
    k = len(quote) - len(quote.split(": ")[1])
    repl = quote[:k] + quote[k].lower() + quote[k + 1:]
    Fake.behave = answer_items([{"p": 0, "check": "AI-COLON", "quote": quote, "replacement": repl, "reason": "r"}])
    assert bool(scan(doc, ["AI-COLON"])["AI-COLON"]) is ok


def test_overloaded_single_key_retries_with_backoff(server, monkeypatch):
    orig = ai.GeminiService.classify
    monkeypatch.setattr(ai.GeminiService, "classify", staticmethod(
        lambda code, payload: ("transient", "overloaded", 0.3) if code == 503 else orig(code, payload)))
    monkeypatch.setattr(ai, "BACKOFF", 0.2)
    Fake.behave = lambda key, path, body, n: err(503, "UNAVAILABLE", "high demand") if n <= 3 else ok_answer()
    s = svc_with(K1)
    t0 = time.time()
    gen(s)
    assert len(Fake.calls) == 4 and time.time() - t0 < 5


def test_overloaded_forever_gives_up(server, monkeypatch):
    monkeypatch.setattr(ai.GeminiService, "classify", staticmethod(lambda code, payload: ("transient", "overloaded", 0.3)))
    monkeypatch.setattr(ai, "BACKOFF", 0.2)
    monkeypatch.setattr(ai, "ROUNDS", 3)
    Fake.behave = lambda *a: err(503, "UNAVAILABLE", "high demand")
    with pytest.raises(ai.AIError):
        gen(svc_with(K1))
    assert len(Fake.calls) == 3


"""Gemini support, tested against a local fake Gemini server (no real key, no network).

Covers: key fallback order, rate limits, rejected keys, server errors, bad model, key storage
(keys never in settings), one combined request for all AI checks, caching between Preview and
Apply, verbatim-quote validation, and that AI suggestions always pause for review."""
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

GOOD = "KEY_GOOD_aaaaaaaaaaaaaaaaaaaaaaaa1111"
GOOD2 = "KEY_GOOD_bbbbbbbbbbbbbbbbbbbbbbbb2222"
LIMITED = "KEY_LIMITED_cccccccccccccccccccc3333"
INVALID = "KEY_INVALID_dddddddddddddddddddd4444"
DOWN = "KEY_DOWN_eeeeeeeeeeeeeeeeeeeeeeeeee5555"


class Fake(BaseHTTPRequestHandler):
    calls = []          # (key, path)
    items = []          # canned suggestions
    model_missing = False

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _key_error(self, key):
        if key.startswith("KEY_LIMITED"):
            return 429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded",
                                   "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "30s"}]}}
        if key.startswith("KEY_INVALID"):
            return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "API key not valid.",
                                   "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]}}
        if key.startswith("KEY_DOWN"):
            return 503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "The model is overloaded."}}
        return None

    def do_GET(self):
        key = self.headers.get("x-goog-api-key", "")
        Fake.calls.append((key, self.path))
        err = self._key_error(key)
        if err:
            return self._send(*err)
        self._send(200, {"models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]}]})

    def do_POST(self):
        key = self.headers.get("x-goog-api-key", "")
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        Fake.calls.append((key, self.path))
        assert "key=" not in self.path            # key must travel in a header, not the URL
        err = self._key_error(key)
        if err:
            return self._send(*err)
        if Fake.model_missing:
            return self._send(404, {"error": {"code": 404, "status": "NOT_FOUND", "message": "models/x is not found"}})
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        text = json.dumps({"items": Fake.items})
        self._send(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    old = ai.BASE_URL
    ai.BASE_URL = f"http://127.0.0.1:{srv.server_address[1]}"
    yield srv
    ai.BASE_URL = old
    srv.shutdown()


def make_service(keys):
    settings = {}
    svc = ai.GeminiService(settings, store=ai.MemoryStore())
    for k in keys:
        svc.add_key(k)
    svc.set_options(enabled=True)
    return svc, settings


def gen_calls():
    return [c for c in Fake.calls if c[1].endswith(":generateContent")]


# --------------------------------------------------------------------------- fallback
def test_falls_back_past_limited_and_invalid_keys(server):
    Fake.calls.clear()
    Fake.items = []
    svc, _ = make_service([LIMITED, INVALID, GOOD])
    data, label, _ = svc.generate_json("sys", "hi", {"type": "OBJECT"})
    assert data == {"items": []}
    assert label == "Key 3"
    assert [c[0] for c in gen_calls()] == [LIMITED, INVALID, GOOD]
    st = {k["hint"]: k["state"] for k in svc.public()["keys"]}
    assert st == {"…3333": "limited", "…4444": "invalid", "…1111": "ok"}
    # next request skips the resting and the rejected key straight away
    Fake.calls.clear()
    svc.generate_json("sys", "again", {"type": "OBJECT"})
    assert [c[0] for c in gen_calls()] == [GOOD]


def test_server_error_moves_to_next_key(server):
    Fake.calls.clear()
    svc, _ = make_service([DOWN, GOOD2])
    _, label, _ = svc.generate_json("sys", "hi", {"type": "OBJECT"})
    assert label == "Key 2"


def test_all_keys_failing_raises_clear_error(server):
    svc, _ = make_service([LIMITED, INVALID])
    t0 = time.time()
    with pytest.raises(ai.AIError) as e:
        svc.generate_json("sys", "hi", {"type": "OBJECT"})
    assert "All Gemini keys failed" in str(e.value)
    assert time.time() - t0 < 5          # a 30 s rest is not waited out


def test_only_invalid_key_fails_fast_with_clear_message(server):
    svc, _ = make_service([INVALID])
    for _ in range(2):                    # second call: key already known invalid, nothing to try
        t0 = time.time()
        with pytest.raises(ai.AIError) as e:
            svc.generate_json("sys", "hi", {"type": "OBJECT"})
        assert "rejected by Google as not valid" in str(e.value)
        assert time.time() - t0 < 1.5     # no "all keys busy" retries


def test_missing_model_does_not_burn_keys(server):
    Fake.model_missing = True
    try:
        svc, _ = make_service([GOOD, GOOD2])
        with pytest.raises(ai.AIError) as e:
            svc.generate_json("sys", "hi", {"type": "OBJECT"})
        assert "not available" in str(e.value)
        assert all(k["state"] == "untested" for k in svc.public()["keys"][1:])
    finally:
        Fake.model_missing = False


def test_test_keys_reports_each_key_and_lists_models(server):
    svc, _ = make_service([GOOD, LIMITED, INVALID])
    pub = svc.test_keys()
    assert [k["state"] for k in pub["keys"]] == ["ok", "limited", "invalid"]
    assert pub["models"][0] == "gemini-3-flash"                 # newest stable flash first
    assert "gemini-2.5-flash-preview-tts" not in pub["models"] and "text-embedding-004" not in pub["models"]


# --------------------------------------------------------------------------- key handling
def test_keys_never_stored_in_settings_and_validation():
    svc, settings = make_service([GOOD, GOOD2])
    dumped = json.dumps(settings)
    assert GOOD not in dumped and GOOD2 not in dumped
    assert [k["hint"] for k in settings["ai"]["keys"]] == ["…1111", "…2222"]
    with pytest.raises(ai.AIError):
        svc.add_key(GOOD)                          # duplicate
    with pytest.raises(ai.AIError):
        svc.add_key("short")
    with pytest.raises(ai.AIError):
        svc.add_key("has spaces in it which is not a key")
    k2 = svc.keys()[1]["id"]
    svc.move_key(k2, -1)
    assert [k["hint"] for k in svc.keys()] == ["…2222", "…1111"]
    svc.rename_key(k2, "Backup")
    assert svc.public()["keys"][0]["label"] == "Backup"
    svc.remove_key(k2)
    assert [k["hint"] for k in svc.keys()] == ["…1111"]
    assert svc.store.get(k2) is None


def test_windows_credential_store_round_trip():
    store = ai.CredStore()
    kid = "pytest-" + str(os.getpid())
    try:
        store.set(kid, GOOD)
        assert store.get(kid) == GOOD
    finally:
        store.delete(kid)
    assert store.get(kid) is None


# --------------------------------------------------------------------------- rules end to end
@pytest.fixture()
def doc(tmp_path):
    import samples
    path = str(tmp_path / "ai.docx")
    samples.build_docx(path, [
        ("Text", "Three things matter: Cost, speed and reliability in every design."),
        ("Text", "We read {i:Science} and Nature Chemistry every week for new ideas on catalysts."),
        ("Text", "250 samples were collected from the river during the summer months."),
        ("Code", "print('Three things matter: Cost')"),
    ])
    from docx_snapshot import OfflineDoc
    return OfflineDoc(path)


def test_ai_rules_combined_pass_cache_and_validation(server, doc):
    from core import CONFIRM, FLAG, Ctx
    from engine import Lexicons, load_profile, load_rules, scan_rule
    from rules import ai_assist
    ai_assist.clear_cache()
    svc, _ = make_service([GOOD])
    ai.service = svc
    Fake.calls.clear()
    Fake.items = [
        {"p": 0, "check": "AI-COLON", "quote": "matter: Cost, speed", "replacement": "matter: cost, speed", "reason": "Not a proper noun."},
        {"p": 0, "check": "AI-COLON", "quote": "matter: Cost", "replacement": "matter: costs", "reason": "bad"},       # more than case
        {"p": 1, "check": "AI-TITLES", "quote": "Nature Chemistry", "replacement": "", "reason": "Journal title."},
        {"p": 1, "check": "AI-TITLES", "quote": "Science", "replacement": "", "reason": "already italic"},
        {"p": 2, "check": "AI-NUMSTART", "quote": "250 samples were collected", "replacement": "A total of 250 samples were collected", "reason": "Starts with a numeral."},
        {"p": 2, "check": "AI-GRAMMAR", "quote": "text that is not there", "replacement": "x", "reason": "hallucinated"},
        {"p": 1, "check": "AI-INCL", "quote": "every week", "query": "Consider rephrasing.", "reason": "test"},
    ]
    try:
        rules = {r.id: r for r in load_rules()}
        prof = load_profile(os.path.join(HERE, "profiles", "default_US.yaml"))
        prof["_ai_ready"] = True
        lex = Lexicons(os.path.join(HERE, "lexicons"))
        ids = ["AI-COLON", "AI-TITLES", "AI-NUMSTART", "AI-GRAMMAR", "AI-INCL"]
        ai_assist.begin_job(ids)
        hits = {}
        for rid in ids:
            ctx = Ctx(doc.snap, prof, lex, font=doc.font, formatted=doc.formatted)
            hits[rid] = scan_rule(rules[rid], ctx)
        assert len(gen_calls()) == 1, "all AI checks must share one request"
        assert [(h.old, h.new) for h in hits["AI-COLON"]] == [("matter: Cost, speed", "matter: cost, speed")]
        assert [(h.old, h.fmt) for h in hits["AI-TITLES"]] == [("Nature Chemistry", [(20, 36, {"italic": True})])]
        assert hits["AI-NUMSTART"][0].new.startswith("A total of 250")
        assert hits["AI-GRAMMAR"] == []
        q = hits["AI-INCL"][0]
        assert q.mode == FLAG and q.query.startswith("AU:")
        assert all(h.ai and h.mode in (CONFIRM, FLAG) for hs in hits.values() for h in hs)
        assert "suggested by Gemini" in hits["AI-COLON"][0].note
        # code paragraph is never sent
        assert "print(" not in json.dumps(Fake.items)  # sanity: canned
        # Apply after Preview: served from cache, no new request
        ai_assist.begin_job(ids)
        ctx = Ctx(doc.snap, prof, lex, font=doc.font, formatted=doc.formatted)
        scan_rule(rules["AI-COLON"], ctx)
        assert len(gen_calls()) == 1
    finally:
        ai.service = None


def test_ai_rules_not_offered_without_key():
    from engine import load_rules
    r = next(x for x in load_rules() if x.id == "AI-COLON")
    assert r.applicable({"language": "en"})[0] is False
    assert r.applicable({"language": "en", "_ai_ready": True})[0] is True
    assert r.default_on is False


def test_ai_hits_always_pause_even_in_dont_ask_mode():
    from core import AUTO, CONFIRM, FLAG, Hit
    import runner as rn
    eff = rn.Runner._effective_mode
    edit = Hit("AI-COLON", 0, 0, 1, "C", "c", CONFIRM, ai=True)
    query = Hit("AI-INCL", 0, 0, 1, "x", None, FLAG, query="AU: q", ai=True)
    assert eff(None, edit, {"accept_all": True}, False) == CONFIRM
    assert eff(None, query, {"accept_all": True}, False) == FLAG
    assert eff(None, edit, {}, True) == AUTO            # user chose "accept all of this rule"
    normal = Hit("3.2", 0, 0, 1, "-", "", CONFIRM)
    assert eff(None, normal, {"accept_all": True}, False) == AUTO


def test_console_buffer_and_clear():
    con.clear()
    n0 = con.last()
    con.info("hello", "Test")
    con.error("boom", "Test")
    got = con.since(n0)
    assert [x["level"] for x in got] == ["info", "error"]
    assert "ERROR Test: boom" in con.text()
    con.clear()
    assert con.since(0) == [] and con.last() == n0 + 2     # numbering continues after a clear


def test_model_default_typed_names_and_upgrade():
    svc = ai.GeminiService({}, store=ai.MemoryStore())
    assert svc.model == "gemini-3.5-flash-lite"
    old = ai.GeminiService({"ai": {"model": "gemini-2.5-flash"}}, store=ai.MemoryStore())
    assert old.model == "gemini-3.5-flash-lite"                       # old default upgraded
    chosen = ai.GeminiService({"ai": {"model": "gemini-2.5-flash", "model_chosen": True}}, store=ai.MemoryStore())
    assert chosen.model == "gemini-2.5-flash"                         # user's own pick kept
    svc.set_options(model="models/gemini-4-custom-preview")
    assert svc.model == "gemini-4-custom-preview"
    for bad in ("gemini 3", "../x", "a/b", "x" * 120):
        with pytest.raises(ai.AIError):
            svc.set_options(model=bad)
    svc.set_options(model="")
    assert svc.model == "gemini-3.5-flash-lite"


def test_unreadable_key_is_error_not_rejected(server):
    class Broken(ai.MemoryStore):
        def get(self, kid):
            return None
    svc = ai.GeminiService({}, store=Broken())
    svc.cfg["keys"] = [{"id": "x1", "hint": "…zzzz"}]
    svc.set_options(enabled=True)
    pub = svc.test_keys()
    assert pub["keys"][0]["state"] == "error" and "Credential Manager" in pub["keys"][0]["msg"]


def test_review_afterwards_never_pauses():
    """"Review afterwards": Ask, Query and Gemini hits are all applied and only listed for review."""
    from core import AUTO, CONFIRM, FLAG, Hit
    from runner import Runner
    r = Runner()

    def hit(mode, ai):
        h = Hit("X", 0, 0, 1, "a", "b", mode=mode)
        h.ai = ai
        return h
    after = {"accept_all": True, "after": True}
    modes = [r._effective_mode(hit(m, ai), after, False) for m in (AUTO, CONFIRM, FLAG) for ai in (False, True)]
    assert CONFIRM not in modes and FLAG not in modes, modes
    # the other settings still stop at Gemini suggestions
    assert r._effective_mode(hit(CONFIRM, True), {"accept_all": True}, False) == CONFIRM


def test_review_list_sends_only_news():
    from types import SimpleNamespace

    from review import Review
    rule = SimpleNamespace(id="X", title="T", act="1", mode="AUTO")
    rv = Review()
    a, b = rv.add("changes", rule), rv.add("changes", rule)
    first = rv.since(0, 0)
    assert len(first["items"]) == 2 and rv.since(first["run"], first["ver"])["items"] == []
    rv.accept([a.id])
    assert [i["id"] for i in rv.since(first["run"], first["ver"])["items"]] == [a.id] and b.state == ""
    assert len(rv.since(first["run"] + 1, 99)["items"]) == 2          # the window shows another run: send all

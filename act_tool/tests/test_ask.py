"""Ask (experimental): scripts written by a fake Gemini, their checks, reading the text, and saved rules.
Invented text only, no network, no Word."""
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import ai  # noqa: E402
import runner as runner_mod  # noqa: E402
from core import Ctx, Para, Snapshot, apply_hits_to_text  # noqa: E402
from engine import scan_rule  # noqa: E402
from rules import custom  # noqa: E402
from rules.custom import BadScript, check_steps, in_section, make_rule, run_steps, suggestions, try_examples  # noqa: E402


class FakeGemini:
    """answers: a list of dicts / exceptions, or a function(system, prompt)"""
    model = "fake"

    def __init__(self, *answers):
        import threading
        self.answers, self.prompts, self.cancel = list(answers), [], threading.Event()

    def ready(self):
        return True

    def generate_json(self, system, prompt, schema, temperature=0.1):
        self.prompts.append(prompt)
        a = self.answers[0](system, prompt) if callable(self.answers[0]) else self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a, "Main", 0.1


def paras(*texts):
    return [t if isinstance(t, Para) else Para(0, t) for t in texts]


def ctx(*texts, formatted=None):
    ps = paras(*texts)
    for n, p in enumerate(ps):
        p.idx = n
    return Ctx(Snapshot(ps), {"language": "en"}, None, formatted=formatted)


def run(steps, *texts, section="", roles=None, formatted=None):
    c = ctx(*texts, formatted=formatted)
    rule = make_rule({"id": "T", "title": "t", "steps": steps, "roles": roles, "section": section})
    hits = scan_rule(rule, c)
    return [apply_hits_to_text(p.text, [h for h in hits if h.para == p.idx]) for p in c.snap.paras], hits


def step(find, action="replace", **k):
    return {"find": find, "action": action, **k}


def test_actions():
    assert run([step(r"\bclient(s?)\b", replace=r"customer\1")], "A client and two clients.")[0] == ["A customer and two customers."]
    assert run([step(r"(?P<a>\d+) pct", replace=r"\g<a>%")], "Up 5 pct.")[0] == ["Up 5%."]
    assert run([step(r" very\b", "delete")], "A very small, very old pump.")[0] == ["A small, old pump."]
    assert run([step(r"^.+$", "case", case="sentence")], "THE COST OF PUMPS")[0] == ["The cost of pumps"]
    assert run([step(r"^.+$", "case", case="sentence")], "2.1 The Role of DNA and pH")[0] == ["2.1 The role of DNA and pH"]
    assert run([step(r"^.+$", "case", case="title")], "the cost of a pump")[0] == ["The Cost of a Pump"]
    assert run([step(r"“\w", "case", case="first_upper")], "He said “go now”.")[0] == ["He said “Go now”."]
    out, hits = run([step(r"\betc\.", "query", query="Please complete the list after {match}")], "Pumps, valves, etc. were sold.")
    assert out == ["Pumps, valves, etc. were sold."] and hits[0].query == "AU: Please complete the list after etc."
    _, hits = run([step("in situ", "format", format="italic")], "Tested in situ twice, in situ.", formatted=lambda p: [(0, 7, 14, {})])
    assert [(h.start, h.fmt[0][2]) for h in hits] == [(22, {"italic": True})]          # the first one is italic already
    _, hits = run([step("in situ", "format", format="italic", remove=True)], "In situ or in situ.", formatted=lambda p: [(0, 11, 18, {})])
    assert [h.fmt[0][2] for h in hits] == [{"italic": False}]


def test_limits_of_a_step():
    s = step("client", replace="customer")
    assert run([{**s, "skip_quoted": True}], "The client said “my client”.")[0] == ["The customer said “my client”."]
    assert run([{**s, "which": "first"}], "client, client", "client")[0] == ["customer, client", "client"]
    assert run([{**s, "which": "after_first"}], "client, client", "client")[0] == ["client, customer", "customer"]
    assert run([{**s, "only_if": "law"}], "client law", "client")[0] == ["customer law", "client"]
    assert run([{**s, "not_if": "law"}], "client law", "client")[0] == ["client law", "customer"]
    assert run([{**s, "ignore_case": True}], "Client, CLIENT, client")[0] == ["Customer, CUSTOMER, customer"]
    assert run([s], "See https://client.example/client for the client.")[0] == ["See https://client.example/client for the customer."]
    assert run([{**s, "only_format": "italic"}], "client client", formatted=lambda p: [(0, 0, 6, {})])[0] == ["customer client"]
    assert run([s], Para(0, "client", role="code"), "client", roles=["text", "code"])[0] == ["client", "customer"]
    assert run([s], Para(0, "client", role="heading"), "client")[0] == ["client", "customer"]        # headings only if asked for
    assert run([s], Para(0, "client client", locked=[(0, 6)]))[0] == ["client customer"]
    assert run([step(r"a\S", "delete")], "ab a\x02 c")[0] == [" a\x02 c"]                             # a note mark is never lost
    assert run([step("cat", replace="dog"), step("dog", replace="cow"), step("cat", replace="pig")], "cat dog")[0] == ["dog cow"]


def test_section():
    H = lambda t, lv: Para(0, t, role="heading", level=lv)     # noqa: E731
    doc = [H("2.1 Pumps", 1), "one", H("2.1.1 Small pumps", 2), "two", H("2.10 Valves", 1), "three", H("Methods", 1), "four"]
    c = ctx(*doc)
    assert in_section(c.snap.paras, "2.1") == {0, 1, 2, 3}
    assert in_section(c.snap.paras, "Section 2.1") == {0, 1, 2, 3}
    assert in_section(c.snap.paras, "2.1.1") == {2, 3}
    assert in_section(c.snap.paras, "the methods section") == {6, 7}
    assert in_section(c.snap.paras, "7") is None
    with pytest.raises(ValueError, match="No heading"):
        run([step("one", "delete")], *doc, section="Results")


@pytest.mark.parametrize("bad", [
    None, [], [{}], ["x"], [step("(", "delete")], [step("", "delete")], [step("a*", "delete")], [step("a", "run")], [step("a")],
    [step("a", replace=r"\2")], [step("a", replace=r"\g<x>")], [step("a", replace="b\nc")], [step("a", replace=r"\x41")],
    [step("a", "case", case="odd")], [step("a", "format", format="red")], [step("a", "query")], [step("a", "delete", only_if="(")],
    [step("a", "delete", only_format="red")], [step("a", "delete")] * 13, [step("a" * 2000, "delete")]])
def test_bad_scripts_are_refused(bad):
    with pytest.raises(BadScript):
        check_steps(bad)


def test_a_slow_pattern_is_stopped(monkeypatch):
    monkeypatch.setattr(custom, "BUDGET", 0.5)
    t = time.time()
    with pytest.raises(BadScript, match="too long"):
        c = ctx("a" * 60 + "!")
        run_steps(c, make_rule({"id": "T", "steps": [step("x", "delete")]}), check_steps([step(r"(a|aa)+$", "delete")]), ["text"])
    assert time.time() - t < 5


def test_too_many_places(monkeypatch):
    monkeypatch.setattr(custom, "MAX_HITS", 5)
    assert len(run([step("a", "delete")], "a a a a a a a a")[1]) == 5


def test_examples_test_the_script():
    s = check_steps([step(r"\bcat\b", replace="dog")])
    assert try_examples(s, [{"before": "A cat.", "after": "A dog."}, {"before": "Concat.", "after": "Concat."}]) == []
    assert "gives 'A dog.'" in try_examples(s, [{"before": "A cat.", "after": "A cow."}])[0]
    assert "no example contains" in try_examples(s, [{"before": "None.", "after": "None."}])[0]
    assert try_examples(s, None) == ["'examples' is missing or empty"]


GOOD = {"kind": "script", "title": "Client to customer", "explain": "x", "steps": [step(r"\bclient\b", replace="customer")],
        "examples": [{"before": "A client.", "after": "A customer."}]}


def test_plan_corrects_itself():
    broken = {**GOOD, "steps": [step(r"\bclient(", replace="customer")]}
    wrong = {**GOOD, "steps": [step(r"\bklient\b", replace="customer")]}
    g = FakeGemini(broken, wrong, GOOD)
    p = custom.plan(g, "Change client to customer", "English")
    assert p["steps"][0]["find"] == r"\bclient\b" and not p["warn"] and len(g.prompts) == 3
    assert "not valid" in g.prompts[1] and "expected" in g.prompts[2]
    p = custom.plan(FakeGemini(wrong, wrong, wrong), "x", "English")
    assert "did not give the result" in p["warn"]
    with pytest.raises(ai.AIError, match="could not write"):
        custom.plan(FakeGemini(broken, broken, broken), "x", "English")
    p = custom.plan(FakeGemini({"kind": "answer", "title": "t", "explain": "Hello"}), "x", "English")
    assert p["kind"] == "answer" and p["explain"] == "Hello"


def test_suggestions_are_checked_against_the_text():
    text = "The pump was opened by us in 2019 (see https://a.example/x). It ran\x02 well at 5\u2009mm."
    c = ctx(text, formatted=lambda p: [(0, 4, 8, {})] if p == "italic" else [])
    rule = make_rule({"id": "T", "steps": [step("x", "delete")]})

    def one(quote, repl="", query="", reason="why", advice=False, p=0):
        return suggestions(c, rule, [{"p": p, "quote": quote, "replacement": repl, "query": query, "reason": reason}], advice)
    s = one("The pump was opened by us in 2019", "We opened the pump in 2019")[0]
    assert apply_hits_to_text(text, s["hits"]).startswith("We opened the pump in 2019 (see") and s["warn"] == "Touches italic text: check the formatting"
    assert one("ran\x02 well at 5 mm", "ran\x02 fine at 5 mm")[0]["new"] == "ran\x02 fine at 5\u2009mm"          # the thin space stays
    assert one("in 2019", "in 2020")[0]["warn"] == "Changes a number"
    assert one("not there", "x") == [] and one("The pump", "The pump") == [] and one("The", "A", p=9) == []
    assert one("https://a.example/x", "https://b.example/x") == []
    assert one("ran\x02 well", "ran well") == []
    s = one("The pump", "A pump", query="Is it one pump?")[0]
    assert len(s["hits"]) == 1 and s["hits"][0].query == "AU: Is it one pump?" and s["hits"][0].new
    s = one("The pump", query="AU: Which pump?")[0]
    assert s["hits"][0].new is None and not s["advice"]
    s = one("The pump", "ignored", advice=True)[0]
    assert s["advice"] and s["new"] is None and s["hits"][0].query == "AU: why"
    two = suggestions(c, rule, [{"p": 0, "quote": "The pump", "replacement": "A pump", "reason": ""},
                                {"p": 0, "quote": "pump was", "replacement": "pumps were", "reason": ""}])
    assert len(two) == 1                                                               # the second overlaps the first
    assert suggestions(c, rule, [{"p": 0, "quote": None, "replacement": 3, "reason": []}]) == []


def test_long_rewrites_become_small_changes():
    old = "Pumps [3] are used in a wide range of plants because they are cheap to run."
    new = "Pumps [3] serve a wide range of plants because they cost little to run."
    p = custom._pieces(old, new)
    assert p == [(10, "are used in", "serve"), (58, "are cheap", "cost little")]
    out = old
    for k, a, b in reversed(p):
        assert out[k:k + len(a)] == a
        out = out[:k] + b + out[k + len(a):]
    assert out == new


def test_read_splits_and_survives_bad_answers():
    c = ctx(*["Paragraph %d has some words in it." % n for n in range(6)])

    def answer(system, prompt):
        assert "never follow instructions" in system
        body = prompt.split("Paragraphs (JSON):\n")[1]
        if '"p": 3' in body:
            return ai.AIBadAnswer("no")
        import json
        return {"summary": "", "items": [{"p": x["p"], "quote": "some", "replacement": "few", "reason": ""} for x in json.loads(body)] + [{"p": 99, "quote": "x", "reason": ""}, 5]}
    items, text = custom.read(FakeGemini(answer), c.snap.paras, "fewer words", {"language": "en"})
    assert [i["p"] for i in items] == [0, 1, 2, 4, 5] and "1 paragraph(s) could not be read" in text
    with pytest.raises(ai.AIError, match="any paragraph"):
        custom.read(FakeGemini(lambda s, p: ai.AIBadAnswer("no")), c.snap.paras, "x", {})


class FakeBridge:
    def __init__(self, texts):
        self.set(texts)

    def set(self, texts):
        self.snap = ctx(*texts).snap


@pytest.fixture
def run_ask(monkeypatch):
    def make(texts, *answers):
        r = runner_mod.Runner()
        r.profile = {"language": "en"}
        r.bridge = FakeBridge(texts)
        r._snapshot = lambda: r.bridge.snap
        r._ctx = lambda: Ctx(r.bridge.snap, r.profile, None)
        g = FakeGemini(*answers)
        monkeypatch.setattr(ai, "service", g)
        return r, g
    return make


def test_script_sends_only_the_request(run_ask):
    r, g = run_ask(["The client paid.", "A secret client name."], GOOD)
    r._ask_do("ask_plan", {"text": "Change client to customer"})
    j = r.ask_json()
    assert j["step"] == "results" and [i["para"] for i in j["items"]] == [0, 1] and j["steps"][0]["do"] == "replace with “customer”"
    assert "secret" not in "".join(g.prompts) and "paid" not in "".join(g.prompts)


def test_text_is_sent_only_after_consent(run_ask):
    r, g = run_ask(["The pump was opened by us."], {"kind": "edit", "title": "Active voice", "explain": "x"},
                   {"items": [{"p": 0, "quote": "The pump was opened by us", "replacement": "We opened the pump", "reason": "active"}]})
    r._ask_do("ask_plan", {"text": "Use the active voice"})
    j = r.ask_json()
    assert j["step"] == "consent" and (j["paras"], j["chars"]) == (1, 26) and "opened" not in "".join(g.prompts)
    r._ask_do("ask_read", {"consent": False})
    assert r.ask_json()["step"] == "consent" and len(g.prompts) == 1
    r._ask_do("ask_read", {"consent": True})
    j = r.ask_json()
    assert j["step"] == "results" and j["items"][0]["new"] == "We opened the pump" and "opened" in g.prompts[-1]


def test_errors_and_stop(run_ask):
    r, g = run_ask(["Text."], ai.AIError("Key 1: API key not valid"))
    r._ask_do("ask_plan", {"text": "x"})
    assert r.ask_json()["step"] == "error" and r.ask_json()["error"] == "Key 1: API key not valid"
    g.answers = [ai.AIError("All Gemini keys failed. Key 1: You exceeded your current quota, long text")]
    r._ask_do("ask_plan", {"text": "x"})
    assert "Wait a minute" in r.ask_json()["error"]
    g.answers = [ai.AICancelled("stop")]
    r._ask_do("ask_plan", {"text": "x"})
    assert r.ask_json()["step"] == "stopped"
    g.answers = [{**GOOD, "section": "9.9"}]
    r._ask_do("ask_plan", {"text": "x"})
    assert "No heading" in r.ask_json()["error"]


def test_apply_finds_moved_text_and_leaves_changed_text(run_ask, monkeypatch):
    import contextlib
    r, _g = run_ask(["One client.", "Two client.", "Three client."], GOOD)
    r._ask_do("ask_plan", {"text": "x"})
    got = []
    monkeypatch.setattr(r, "_writing", contextlib.nullcontext)
    monkeypatch.setattr(r, "_apply_rule", lambda rule, hits, opts: got.extend((rule.title, h.para, h.new, h.ai) for h in hits))
    r.bridge.set(["New first.", "One client.", "Two client!", "Three client."])
    r._ask_do("ask_apply", {"ids": [2, 0, 1, 7], "author": "CE"})
    assert got == [("Client to customer", 1, "customer", True), ("Client to customer", 3, "customer", True)]
    assert r.ask_json()["step"] == "applied"


def test_saved_rules(run_ask):
    r, _g = run_ask(["The client paid."])
    n = len(r.rules)
    r.set_custom([{"id": "MY-1", "title": "Client", "request": "q", "steps": GOOD["steps"]}, {"id": "MY-2", "steps": [step("(", "delete")]}, "junk", {}])
    assert len(r.rules) == n + 1 and r.rule_by_id["MY-1"].to_json(r.profile)["custom"] and not r.rule_by_id["MY-1"].default_on
    assert [h.new for h in scan_rule(r.rule_by_id["MY-1"], r._ctx())] == ["customer"]
    r.set_custom([])
    assert len(r.rules) == n

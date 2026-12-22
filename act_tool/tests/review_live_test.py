"""Live test of "Review afterwards" with a private, hidden Word and an invented document. Your own Word is not used.

usage: python tests/review_live_test.py [edits|wording|run|ask]
"""
import os
import sys
import tempfile
import time

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()          # own settings: Margo itself may be running
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
import private_word  # noqa: E402
import word_bridge  # noqa: E402
from core import CONFIRM, Hit  # noqa: E402
from engine import Rule  # noqa: E402
from review import Review  # noqa: E402

FAILED = []


def ok(name, cond, info=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"   -> {info}"), flush=True)
    if not cond:
        FAILED.append(name)


def main():
    app = private_word.start()
    try:
        if "ask" in sys.argv:
            ask(app)
        elif "run" not in sys.argv:
            unit(app)
            if "wording" not in sys.argv:
                two_runs(app)
        if not {"edits", "wording", "ask"} & set(sys.argv):
            whole_run(app)
    finally:
        app.ScreenUpdating = True
    print("FAILED: " + ", ".join(FAILED) if FAILED else "all live checks passed")
    sys.exit(bool(FAILED))


def rule(n):
    return Rule({"id": f"R{n}", "title": f"Rule {n}", "act": "1", "mode": "AUTO", "group": "g", "handler": "x", "text": ""})


def unit(app):
    """Edits of every kind, each rejected on its own; the text must come back exactly."""
    def setup(text, other=None, earlier=None):
        d = app.Documents.Add()
        d.Content.Text = text
        if other:
            app.UserName, d.TrackRevisions = "Other", True
            d.Range(d.Content.End - 1, d.Content.End - 1).InsertAfter(other)
        b = word_bridge.WordBridge(d.FullName)
        b.begin("CE")
        if earlier:
            d.Range(d.Content.End - 1, d.Content.End - 1).InsertAfter(earlier)
        b.snapshot()
        return d, b, Review(b, "CE")

    def text(b):
        b._final_view()
        return (b.doc.Content.Text or "").rstrip("\r")

    def edit(b, rv, old, new, n=1, fmt=None, para=0):
        t = b.current_text(para)
        s = t.index(old)
        h = Hit(f"R{n}", para, s, s + len(old), old, new, fmt=[(s, s + len(old), fmt)] if fmt else [])
        pre = rv.before_edit(para, s, h)
        b.apply_hit(h, s)
        return rv.after_edit(pre, rule(n), h)

    if "wording" in sys.argv:
        return edits(app, setup, text, edit)
    base = "The colour was 10-20 mins in vivo and 32mA here."
    d, b, rv = setup(base)
    its = [edit(b, rv, "colour", "color"), edit(b, rv, "10-20", "10–20"), edit(b, rv, "in vivo", None, fmt={"italic": True}),
           edit(b, rv, "32mA", "32 mA"), edit(b, rv, "The ", "")]
    done = text(b)
    ok("edits applied", done == "color was 10–20 mins in vivo and 32 mA here.", done)
    b.end()
    ok("each edit has its own card", len([x for x in rv.items if x.kind == "changes"]) == 5)
    rv.reject([its[1].id])
    ok("reject one, keep the others", text(b) == "color was 10-20 mins in vivo and 32 mA here.", text(b))
    rv.reject([its[2].id])
    ok("formatting is taken back", not d.Range(its[2].rng.Start, its[2].rng.End).Italic and its[2].state == "rejected", its[2].err)
    rv.reject([x.id for x in its])
    ok("reject the rest: original text", text(b) == base and all(x.state == "rejected" for x in its), text(b) + str([x.err for x in its]))
    ok("no tracked changes left", d.Revisions.Count == 0, d.Revisions.Count)
    d.Close(0)

    d, b, rv = setup("Take ten mins, then 32mA.")
    a = edit(b, rv, "mins", "minutes", 1)
    c = edit(b, rv, "ten minutes", "10 hours", 2)
    u = edit(b, rv, "32", "33", 3)
    v = edit(b, rv, "mA", " mA", 4)
    ok("a change on a change becomes one card", a.kind == "gone" and c.title == "Rule 1 + Rule 2" and (c.old, c.new) == ("ten mins", "10 hours"),
       (a.kind, c.title, c.old, c.new))
    ok("touching changes stay separate", u.kind == v.kind == "changes", (u.kind, v.kind))
    b.end()
    rv.reject([u.id])
    ok("reject the left one only", text(b) == "Take 10 hours, then 32 mA.", text(b) + u.err)
    rv.reject([v.id])
    ok("then its neighbour", text(b) == "Take 10 hours, then 32mA.", text(b) + v.err)
    rv.reject([c.id])
    ok("combined change goes back to the original", text(b) == "Take ten mins, then 32mA.", text(b) + c.err)
    d.Close(0)

    d, b, rv = setup("Base. ", other="Other colour text.")
    x = edit(b, rv, "colour", "color")
    b.end()
    rv.reject([x.id])
    ok("another person's tracked text survives", text(b) == "Base. Other colour text." and d.Revisions.Count == 1 and d.Revisions(1).Author == "Other",
       text(b) + x.err)
    d.Close(0)

    d, b, rv = setup("Base. ", other="It grew in vivo here.")
    x = edit(b, rv, "in vivo", None, fmt={"italic": True})
    b.end()
    rv.reject([x.id])
    ok("formatting inside another person's insertion", not d.Range(x.rng.Start, x.rng.End).Italic and x.state == "rejected" and
       text(b) == "Base. It grew in vivo here.", x.err)
    d.Close(0)

    d, b, rv = setup("Base. ", earlier="An old colour text.")
    x, y = edit(b, rv, "colour", "color"), edit(b, rv, "old ", "")
    b.end()
    ok("before", text(b) == "Base. An color text.", text(b))
    rv.reject([x.id])
    ok("text from an earlier run is not lost", text(b) == "Base. An colour text." and x.state == "rejected", text(b) + x.err)
    rv.reject([y.id])
    ok("a deletion in it comes back", text(b) == "Base. An old colour text." or (y.err and text(b) == "Base. An colour text."), text(b) + y.err)
    d.Close(0)

    d, b, rv = setup("Take ten mins now.")
    x, y = edit(b, rv, "mins", "min"), edit(b, rv, "ten min", "10 minutes")
    b.end()
    ok("edits that only touch keep their own cards", x.kind == y.kind == "changes" and (y.old, y.new) == ("ten min", "10 minutes"), (x.kind, y.old))
    rv.reject([y.id])
    ok("the later one goes back first", text(b) == "Take ten min now.", text(b) + y.err)
    rv.reject([x.id])
    ok("then the earlier one", text(b) == "Take ten mins now.", text(b) + x.err)
    d.Close(0)

    d, b, rv = setup("The colour is red.")
    x = edit(b, rv, "red", "blue")
    b.end()
    d.Range(x.rng.Start + 2, x.rng.Start + 2).InsertAfter("ZZ")
    rv.reject([x.id])
    ok("text the user edited since is left alone", "blZZue" in text(b) and x.state == "" and "changed in Word" in x.err, text(b) + x.err)
    d.Range(0, 0).InsertBefore("New start. ")
    rv.accept([x.id])
    ok("accept keeps the tracked change", x.state == "accepted" and d.Revisions.Count > 0)
    d.Close(0)


def edits(app, setup, text, edit):
    """The user's own wording for a change or a query."""
    d, b, rv = setup("The colour was 10-20 mins and 32mA here.")
    x, y, z = edit(b, rv, "colour", "color"), edit(b, rv, "10-20", "10\u201320"), edit(b, rv, "32mA", "32 mA")
    b.end()
    rv.edit(y.id, "10 to 20")
    ok("edit a change", text(b) == "The color was 10 to 20 mins and 32 mA here." and y.state == "accepted" and y.edited, text(b) + y.err)
    rv.edit(x.id, "hue")
    ok("edit past the changed letter", text(b) == "The hue was 10 to 20 mins and 32 mA here.", text(b) + x.err)
    rv.edit(x.id, "shade of it")
    ok("edit it again", text(b) == "The shade of it was 10 to 20 mins and 32 mA here.", text(b) + x.err)
    rv.reject([x.id])
    ok("an edited change can be rejected", text(b) == "The colour was 10 to 20 mins and 32 mA here.", text(b) + x.err)
    rv.edit(x.id, "tint")
    ok("a rejected change can be brought back with other words", text(b) == "The tint was 10 to 20 mins and 32 mA here." and x.state == "accepted",
       text(b) + x.err)
    rv.edit(z.id, "")
    ok("empty text deletes the words", text(b) == "The tint was 10 to 20 mins and  here.", text(b) + z.err)
    rv.edit(y.id, "10-20")
    ok("typing the original is a reject", text(b) == "The tint was 10-20 mins and  here." and y.state == "rejected", text(b) + y.err)
    rv.reject([x.id, z.id])
    ok("back to the original after all edits", text(b) == "The colour was 10-20 mins and 32mA here.", text(b) + x.err + z.err)
    ok("no tracked changes left after edits", d.Revisions.Count == 0, d.Revisions.Count)
    d.Close(0)

    base = "The colour was 10-20 mins in vivo here. It is fine."
    d, b, rv = setup(base)
    x, y, f = edit(b, rv, "colour", "color"), edit(b, rv, "10-20", "10\u201320"), edit(b, rv, "in vivo", None, fmt={"italic": True})
    b.end()
    ok("the whole sentence is kept for the focus view", x.lb.startswith("The ") and x.la.endswith(" in vivo here."), x.lb + "|" + x.la)
    done = text(b)

    def snap(*its):
        return [{"id": i.id, "state": i.state, "text": i.new, "edited": i.edited} for i in its]
    was = snap(x, y, f)
    rv.reject([x.id, y.id, f.id])
    ok("rejected before undo", text(b) == base and d.Revisions.Count == 0)
    rv.restore(was)
    ok("undo brings all changes back", text(b) == done and all(i.state == "" and not i.edited for i in (x, y, f)), text(b) + x.err + y.err + f.err)
    ok("undo is tracked, also formatting", bool(d.Range(f.rng.Start, f.rng.End).Italic) and all(v.Author == "CE" for v in d.Revisions)
       and d.Revisions.Count >= 3, d.Revisions.Count)
    was = snap(x)
    rv.edit(x.id, "hue")
    rv.restore(was)
    ok("undo an edit", text(b) == done and x.state == "" and not x.edited and x.new == "color", text(b) + x.err)
    rv.accept([y.id])
    rv.restore([{"id": y.id, "state": "", "text": y.new, "edited": False}])
    ok("undo an accept", y.state == "" and text(b) == done)
    rv.reject([x.id, y.id, f.id])
    ok("and they can still be rejected", text(b) == base and d.Revisions.Count == 0, text(b) + x.err + y.err + f.err)
    d.Close(0)

    d, b, rv = setup("The colour is red.")
    app.UserName = "Someone else"
    b.undo_start("rule")
    x = edit(b, rv, "colour", "color")
    b.undo_end()
    ok("the author name is put right if another Word changed it", all(v.Author == "CE" for v in d.Revisions))
    b.end()
    d.Close(0)

    d, b, rv = setup("It grew in vivo in the next chapter.")
    f = edit(b, rv, "in vivo", None, fmt={"italic": True})
    h = Hit("R1", 0, 23, 35, "next chapter", None, query="AU: Which chapter?")
    q = rv.comment(rule(1), h, 23, "AU: Which chapter?")
    b.add_comment(0, 23, 35, "AU: Which chapter?")
    b.end()
    rv.edit(f.id, "in vitro")
    ok("edit the words of a formatting change", text(b).startswith("It grew in vitro in the") and d.Range(f.rng.Start, f.rng.End).Italic, text(b) + f.err)
    n0 = d.Revisions.Count
    rv.edit(q.id, "AU: Is this Chapter 5?")
    ok("edit a query", d.Comments.Count == 1 and d.Comments(1).Range.Text == "AU: Is this Chapter 5?" and q.state == "accepted", q.err)
    ok("editing a query is not tracked", d.Revisions.Count == n0 and d.Comments(1).Author == "CE", d.Comments(1).Author)
    rv.reject([q.id])
    ok("an edited query can be rejected", d.Comments.Count == 0, q.err)
    rv.restore([{"id": q.id, "state": "", "text": "AU: Is this Chapter 5?", "edited": False}])
    ok("undo a rejected query", d.Comments.Count == 1 and q.state == "", q.err)
    rv.reject([q.id])
    rv.edit(q.id, "AU: Back again")
    ok("a rejected query can be brought back", d.Comments.Count == 1 and d.Comments(1).Range.Text == "AU: Back again", q.err)
    d.Close(0)


def two_runs(app):
    """Applying another rule to the same document adds to the list."""
    from runner import Runner
    d = app.Documents.Add()
    d.Content.Text = "The colour rose by 64 percent.\rThe flavour was good."
    r = Runner()
    r.set_profile("default_US.yaml")
    r._attach({"doc": d.FullName})
    go = {"options": {"accept_all": True, "after": True}, "author": "CE"}
    r._run({"rules": ["0.4"], **go})
    first = r.rv
    r._run({"rules": ["SI-percent"], **go})
    ch = [i for i in r.rv.items if i.kind == "changes"]
    ok("a second run keeps the first run's cards", r.rv is first and [i.new for i in ch] == ["color", "flavor", "%"], [i.new for i in ch])
    r._rv_do("rv_reject", {"ids": [ch[0].id]})
    r._run({"rules": ["0.4"], **go})
    again = [i for i in r.rv.items if i.kind == "changes" and i.state == ""]
    ok("a rejected change can be found again by a new run", sorted(i.new for i in again) == ["%", "color", "flavor"], [(i.old, i.new) for i in again])
    r._rv_do("rv_reject", {"ids": [i.id for i in again]})
    ok("all runs can be taken back", (d.Content.Text or "").rstrip("\r") == "The colour rose by 64 percent.\rThe flavour was good.", d.Content.Text)
    d.Close(0)


def ask(app):
    """Ask (experimental) with a pretend Gemini: preview, apply the ticked places, reject and undo them."""
    import ai
    from runner import Runner
    from test_ask import FakeGemini
    lines = ["Every client [3] gets a pump.", "Each client said \u201cthe client is right\u201d.", "The samples were heated by us in vitro for 10 min.",
             "Nothing here."]
    d = app.Documents.Add()
    d.Content.Text = "\r".join(lines)
    d.Paragraphs(3).Range.Words(8).Font.Italic = True          # "vitro"
    cite = d.Range(13, 16)
    cite.Font.Superscript = True
    r = Runner()
    r.set_profile("default_US.yaml")
    r._attach({"doc": d.FullName})

    def text():
        r.bridge._final_view()
        return (d.Content.Text or "").rstrip("\r").split("\r")

    def do(kind, **k):
        r._stop.clear()
        r._ask_do(kind, k)
        return r.ask_json()
    ai.service = FakeGemini(
        {"kind": "script", "title": "Client to customer", "explain": "x", "examples": [{"before": "A client.", "after": "A customer."}],
         "steps": [{"find": r"\bclient\b", "action": "replace", "replace": "customer", "skip_quoted": True},
                   {"find": r"\bpump\b", "action": "format", "format": "bold", "query": "AU: Which {match}?"}]})
    j = do("ask_plan", text="x")
    ok("ask: the places are listed", [(i["para"], i["old"], i["new"]) for i in j["items"]] == [(0, "client", "customer"), (0, "pump", None), (1, "client", "customer")], j)
    ok("ask: the preview changes nothing", text() == lines and d.Revisions.Count == 0)
    d.Range(0, 0).InsertBefore("Typed later.\r")
    j = do("ask_apply", ids=[0, 1, 2], author="CE")
    want = ["Typed later.", "Every customer [3] gets a pump.", "Each customer said \u201cthe client is right\u201d."] + lines[2:]
    ok("ask: applied, although the text moved", text() == want and j["step"] == "applied", (text(), j))
    ok("ask: tracked, with the author name", d.Revisions.Count >= 3 and all(v.Author == "CE" for v in d.Revisions))
    ok("ask: format and query on one place", d.Comments.Count == 1 and d.Comments(1).Range.Text == "AU: Which pump?")
    its = [i for i in r.rv.items if i.kind in ("changes", "queries")]
    ok("ask: every change has a card marked as Gemini", len(its) == 4 and all(i.ai and i.title == "Client to customer" and i.page for i in its), [(i.old, i.new, i.kind) for i in its])

    ai.service = FakeGemini({"kind": "edit", "title": "Active voice", "explain": "x"},
                            {"items": [{"p": 3, "quote": "The samples were heated by us in vitro", "replacement": "We heated the samples in vitro", "reason": "active"},
                                       {"p": 4, "quote": "Nothing here.", "replacement": "", "query": "AU: Nothing?", "reason": "odd"}]})
    ok("ask: consent before the text is sent", do("ask_plan", text="y")["step"] == "consent")
    j = do("ask_read", consent=True)
    ok("ask: suggestions", [i["new"] for i in j["items"]] == ["We heated the samples in vitro", None], j)
    do("ask_apply", ids=[0, 1], author="CE")
    ok("ask: rewritten in small changes", text()[3] == "We heated the samples in vitro for 10 min.", text()[3])
    s = d.Paragraphs(4).Range
    ok("ask: italic next to the change is kept", s.Words(s.Words.Count - 5).Font.Italic or any(w.Font.Italic and w.Text.strip() == "vitro" for w in s.Words))
    ok("ask: the note is a comment", d.Comments.Count == 2)
    its = [i for i in r.rv.items if i.kind in ("changes", "queries")]
    was = [{"id": i.id, "state": i.state, "text": i.query if i.kind == "queries" else i.new, "edited": i.edited} for i in its]
    done = text()
    r._rv_do("rv_reject", {"ids": [i.id for i in its]})
    ok("ask: everything can be rejected", text() == ["Typed later."] + lines and d.Comments.Count == 0, (text(), [i.err for i in its]))
    r._rv_do("rv_restore", {"specs": was})
    ok("ask: and undone", text() == done, (text(), [i.err for i in its]))
    r.set_custom([{"id": "MY-1", "title": "Mine", "steps": [{"find": "Nothing", "action": "replace", "replace": "Something"}]}])
    ai.service = None
    r._run({"rules": ["MY-1"], "options": {"accept_all": True, "after": True}, "author": "CE"})
    ok("ask: a kept rule runs without Gemini", text()[4] == "Something here.", text())
    d.Close(0)


def whole_run(app):
    """The real Runner with every recommended rule on an invented chapter: nothing pauses, and rejecting
    everything gives back the original text."""
    from runner import Runner
    lines = ["1 Introduction", "The colour of the 10-20 mins sample was 64 percent, and 2,010,000 litres were used at 80°C.",
             "Eight billion people use non-toxic coatings; the current was 32mA for 5 mins (see Fig. 1).",
             "Chemical oxygen demand (COD) was high. The chemical oxygen demand fell by 64%-100% in the next chapter.",
             "The favourite method has three steps: 1) weigh the sample, 2) heat it, and 3) cool it."] * 3
    d = app.Documents.Add()
    d.Content.Text = "\r".join(lines)
    path = os.path.join(tempfile.mkdtemp(), "review_test.docx")
    d.SaveAs2(path)
    r = Runner()
    r.set_profile("default_US.yaml")
    ids = [x.id for x in r.rules if x.default_on and x.applicable(r.profile)[0]]
    # run the jobs on this thread (the Runner's own thread would need a second Word connection)
    paused = []
    r._wait = lambda: paused.append(1) or {"action": "accept"}
    t0 = time.time()
    r._attach({"doc": path})
    r._run({"type": "run", "rules": ids, "options": {"accept_all": True, "after": True}, "author": "CE"})
    s = r.state()
    ok("the run never pauses", s["status"] == "done" and not paused, (s["message"], len(paused)))
    items = s["review"]["items"]
    ch, qu = [i for i in items if i["kind"] == "changes"], [i for i in items if i["kind"] == "queries"]
    print(f"      {len(ch)} changes, {len(qu)} queries, {sum(i['kind'] == 'skipped' for i in items)} skipped, "
          f"{sum(i['kind'] == 'gone' for i in items)} joined, in {time.time() - t0:.1f} s")
    ok("changes are listed with page and place", ch and all(i["page"] and i["para"] for i in ch), ch[:1])
    ok("page numbers agree with Word", all(r.rv.by_id[i["id"]].rng.Information(3) == i["page"] for i in ch[::9]))
    ok("nothing is marked as reviewed yet", all(i["state"] == "" for i in items))
    ok("queries are Word comments", len(qu) == d.Comments.Count, (len(qu), d.Comments.Count))
    r._rv_do("rv_show", {"id": ch[-1]["id"]})
    # Word's Range.Revisions can list the whole document after a rejection: the others must survive
    mid = [i for i in ch if i["old"] and i["new"] and i["old"] != i["new"]][len(ch) // 3]
    n0 = d.Revisions.Count
    r._rv_do("rv_reject", {"ids": [mid["id"]]})
    ok("rejecting one change leaves all others in place", 1 <= n0 - d.Revisions.Count <= 4, (n0, d.Revisions.Count, mid))
    r._rv_do("rv_show", {"id": ch[-1]["id"]})
    ok("Go to page selects the change", app.Selection.End > app.Selection.Start)
    t0 = time.time()
    r._rv_do("rv_reject", {"ids": [i["id"] for i in ch + qu]})
    print(f"      rejected {len(ch + qu)} in {time.time() - t0:.1f} s")
    left = [(i["title"], i["old"], i["new"], i["err"]) for i in r.state()["review"]["items"] if i["kind"] in ("changes", "queries") and i["state"] != "rejected"]
    ok("everything can be rejected", not left, left)
    f = d.ActiveWindow.View.RevisionsFilter
    f.View, f.Markup = 0, 1
    now = (d.Content.Text or "").rstrip("\r").split("\r")
    ok("the original text is back", now == lines, [(a, b) for a, b in zip(lines, now) if a != b][:3])
    ok("no comments left", d.Comments.Count == 0, d.Comments.Count)
    d.Close(0)


if __name__ == "__main__":
    main()

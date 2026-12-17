"""Live Word test of the Gemini rules (needs Word; uses a local fake Gemini server, no real key).

Opens a COPY of a crafted document, runs the AI rules in "Don't ask" mode, checks that every AI suggestion
still pauses, answers the pauses (accept / skip / edit / query), then verifies the Word document:
tracked text changes, italic applied as a tracked format change, AU: comments, author name.

    python tests/ai_live_test.py
"""
import json
import os
import shutil
import sys
import threading
import time
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import ai  # noqa: E402
import samples  # noqa: E402
import test_ai_edge as fake  # noqa: E402
from console import con  # noqa: E402

PARAS = [
    ("Text", "Three things matter: Cost, speed and reliability in every reactor design."),
    ("Text", "The method was described in Nature Chemistry and later in the journal Joule by others."),
    ("Text", "250 samples were collected from the river during the summer months."),
    ("Text", "The chairman asked the team to review the results before the audit."),
    ("Text", "The cells was washed twice and the medium were replaced every day."),
]
SUGGEST = {
    0: [("AI-COLON", "matter: Cost", "matter: cost", None)],
    1: [("AI-TITLES", "Nature Chemistry", "", None), ("AI-TITLES", "Joule", "", None)],
    2: [("AI-NUMSTART", "250 samples were collected", "A total of 250 samples were collected", None)],
    3: [("AI-INCL", "chairman", "", "AU: Consider 'chair' (inclusive language).")],
    4: [("AI-GRAMMAR", "cells was washed", "cells were washed", None),
        ("AI-GRAMMAR", "medium were replaced", "medium was replaced", None)],
}
PLAN = {  # (rule, nth pause of that rule) -> decision
    ("AI-COLON", 1): {"action": "accept"},
    ("AI-TITLES", 1): {"action": "accept"},
    ("AI-TITLES", 2): {"action": "skip"},
    ("AI-NUMSTART", 1): {"action": "edit", "text": "In total, 250 samples were collected"},
    ("AI-INCL", 1): {"action": "accept", "query": "AU: Consider 'chair' (inclusive language)."},
    ("AI-GRAMMAR", 1): {"action": "accept"},
    ("AI-GRAMMAR", 2): {"action": "skip"},
}


def behave(key, path, body, n):
    if not path.endswith(":generateContent"):
        return fake.ok_answer()
    prompt = body["contents"][0]["parts"][0]["text"]
    sent = json.loads(prompt.split("Paragraphs (JSON):\n", 1)[1])
    items = []
    for x in sent:
        for i, (_, text) in enumerate(PARAS):
            if x["text"].replace("<i>", "").replace("</i>", "") == text:
                for check, quote, repl, query in SUGGEST.get(i, []):
                    items.append({"p": x["p"], "check": check, "quote": quote, "replacement": repl,
                                  "query": query or "", "reason": "test"})
    return fake.ok_answer({"items": items})


def main():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fake.Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ai.BASE_URL = f"http://127.0.0.1:{srv.server_address[1]}"
    fake.Fake.behave = behave
    ai.service = ai.GeminiService({}, store=ai.MemoryStore())
    ai.service.add_key(fake.K1)
    ai.service.set_options(enabled=True)

    src = os.path.join(samples.OUT, "ai_live_src.docx")
    work = os.path.join(samples.OUT, "ai_live.docx")
    samples.build_docx(src, PARAS)
    shutil.copy2(src, work)
    try:
        app = win32com.client.GetActiveObject("Word.Application")
    except Exception:
        app = win32com.client.Dispatch("Word.Application")
    app.Visible = True
    doc = app.Documents.Open(work)
    fails = []
    try:
        from runner import Runner
        r = Runner()
        r.set_profile("default_US.yaml")
        ids = ["AI-COLON", "AI-TITLES", "AI-NUMSTART", "AI-INCL", "AI-GRAMMAR"]
        r.submit({"type": "attach", "doc": doc.FullName})
        r.submit({"type": "run", "rules": ids, "options": {"accept_all": True}, "author": "Margo"})
        seen, nth, pauses = None, {}, []
        t0 = time.time()
        time.sleep(0.5)
        while time.time() - t0 < 180:
            s = r.state()
            p = s.get("pending")
            if p and (p["rule"], p["index"]) != seen:
                seen = (p["rule"], p["index"])
                nth[p["rule"]] = nth.get(p["rule"], 0) + 1
                d = PLAN.get((p["rule"], nth[p["rule"]]), {"action": "skip"})
                pauses.append((p["rule"], p["mode"], p.get("ai"), p["old"], d["action"]))
                print(f"PAUSE {p['rule']:12} {p['mode']:7} ai={p.get('ai')} {p['old']!r} -> {p['new']!r} => {d['action']}")
                r.decide(d)
            if not s["busy"] and r.jobs.empty() and s["status"] in ("done", "stopped", "error"):
                break
            time.sleep(0.15)
        s = r.state()
        print("status:", s["status"], s["message"])
        if s["status"] != "done":
            fails.append(f"run ended with {s['status']}: {s['message']}")
        if len(pauses) != 7:
            fails.append(f"expected 7 pauses in Don't-ask mode, got {len(pauses)}")
        if not all(x[2] for x in pauses):
            fails.append("a pause was not marked as Gemini")

        doc.ActiveWindow.View.RevisionsFilter.Markup = 0
        doc.ActiveWindow.View.RevisionsFilter.View = 0
        texts = [doc.Paragraphs(i + 1).Range.Text.rstrip("\r") for i in range(len(PARAS))]
        expect = {
            0: "Three things matter: cost, speed",
            2: "In total, 250 samples were collected",
            4: "The cells were washed twice and the medium were replaced",
        }
        for i, sub in expect.items():
            if sub not in texts[i]:
                fails.append(f"para {i}: expected {sub!r} in {texts[i]!r}")

        def italic(i, sub):
            rng = doc.Paragraphs(i + 1).Range
            f = rng.Find
            f.ClearFormatting()
            if not f.Execute(FindText=sub, MatchCase=True, Forward=True, Wrap=0):
                return None
            return rng.Font.Italic
        if italic(1, "Nature Chemistry") != -1:
            fails.append("Nature Chemistry was not italicised")
        if italic(1, "Joule") == -1:
            fails.append("Joule was italicised although skipped")
        comments = [(c.Scope.Text, c.Range.Text, c.Author) for c in doc.Comments]
        print("comments:", comments)
        if not any(sc == "chairman" and "chair" in tx for sc, tx, _a in comments):
            fails.append("AU query on 'chairman' missing")
        authors = {c[2] for c in comments}
        if authors and authors != {"Margo"}:
            fails.append(f"comment author {authors}")
        print("--- console (Gemini) ---")
        print("\n".join(ln for ln in con.text().splitlines() if "Gemini" in ln or "Run" in ln))
    finally:
        doc.Save()
        doc.Close(SaveChanges=False)
        srv.shutdown()
    print("\nFAILURES:" if fails else "\nALL LIVE AI CHECKS PASSED")
    for f in fails:
        print("  FAIL", f)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

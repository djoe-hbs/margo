"""Live Word test for the reviewer's screenshot: the subscript 2 of M_MnO2 was spelled out as "two".
Runs every rule plus 2.15-spell on (a) an inline equation in a text paragraph and (b) a formula written as text
with subscript formatting, and checks that only the ordinary number in the sentence is spelled out.

    python tests/formula_digit_live_test.py
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
OUT = os.path.abspath(os.path.join(HERE, "..", "test_runs", "variety"))


def main():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    os.makedirs(OUT, exist_ok=True)
    app = win32com.client.GetActiveObject("Word.Application")
    path = os.path.join(OUT, "formula_digits.docx")
    for d in list(app.Documents):
        if os.path.normcase(d.FullName) == os.path.normcase(path):
            d.Close(False)
    doc = app.Documents.Add()
    fails = []
    try:
        doc.Content.Text = "The yield was measured on 2 samples, where EQ is the mass of 3 electrodes."
        doc.Content.InsertParagraphAfter()
        doc.Paragraphs(2).Range.InsertBefore("In 2 runs, MMnO2 and H2O gave 4 values.")
        # (a) inline equation in place of EQ
        f = doc.Paragraphs(1).Range.Find
        f.Execute("EQ")
        r = f.Parent
        r.Text = "M_MnO2"
        doc.OMaths.Add(r).OMaths(1).BuildUp()
        # (b) formula as text: M with subscript MnO2, H2O with subscript 2
        p2 = doc.Paragraphs(2).Range
        t = p2.Text
        k = t.find("MMnO2")
        doc.Range(p2.Start + k + 1, p2.Start + k + 5).Font.Subscript = True
        k = t.find("H2O")
        doc.Range(p2.Start + k + 1, p2.Start + k + 2).Font.Subscript = True
        if os.path.exists(path):
            os.remove(path)
        doc.SaveAs2(path, 16)
        eq0 = doc.OMaths(1).Range.Text
        from engine import load_rules
        from runner import Runner
        ids = [x.id for x in load_rules() if x.default_on and not x.d.get("ai")
               and x.id not in ("14.1-EQ", "14.4-EQBAL")] + ["2.15-spell"]   # equation styling: eq_live_test
        r = Runner()
        r.set_profile("26-2499_Saji.yaml")
        r.submit({"type": "attach", "doc": doc.FullName})
        r.submit({"type": "run", "rules": ids, "options": {"accept_all": True}, "author": "Margo Test"})
        time.sleep(0.5)
        t0 = time.time()
        while time.time() - t0 < 300:
            s = r.state()
            if s.get("pending"):
                r.decide({"action": "accept"})
            if not s["busy"] and r.jobs.empty() and s["status"] in ("done", "error", "stopped"):
                break
            time.sleep(0.2)
        s = r.state()
        print("status:", s["status"], s["message"])
        for e in s["log"]:
            if e["action"] == "applied":
                print("   ", e["rule"], repr(e["old"]), "->", repr(e["new"]))
        eq1 = doc.OMaths(1).Range.Text
        if eq1 != eq0:
            fails.append(f"equation changed: {eq0!r} -> {eq1!r}")
        v = doc.ActiveWindow.View.RevisionsFilter
        v.Markup, v.View = 0, 0                       # final text, no markup
        txt = doc.Content.Text
        print("text:", repr(txt))
        if "MnOtwo" in txt or "Htwo" in txt or "MnO two" in txt:
            fails.append("a formula digit was spelled out")
        if "two samples" not in txt:
            fails.append("the ordinary number (2 samples) was not spelled out: rule not active?")
        for rv in doc.Revisions:
            try:
                rt = rv.Range.Text or ""
            except Exception:
                rt = ""
            if rv.Author == "Margo Test" and rt.strip() in ("two", "2") and rv.Range.Font.Subscript:
                fails.append("a subscript digit was changed")
    finally:
        doc.Close(False)
    print("\nFAILURES:" if fails else "\nFORMULA DIGIT CHECKS PASSED")
    for f in fails:
        print("  FAIL", f)


if __name__ == "__main__":
    main()

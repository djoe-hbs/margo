"""Live Word test of the equation rules (14.1-EQ, 14.4-EQBAL) on the equations from the c02 reviewer feedback.

    python tests/eq_live_test.py
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
OUT = os.path.abspath(os.path.join(HERE, "..", "test_runs", "variety"))

EQS = [
    "rate=i/(nFA)=j/(nF)",
    "J_a=M_MnO2/G_MnO2×100%",
    "Mn^(n+)+ne^-→M",
    "η_IR=(I.d)/(A.κ)",
    "Fe→Fe^(3+)+3e^-",
    "Al^(3+)+3H_2 O→Al(OH)_3+3H^+",
    "2H_2 O+2e^-→H_2+2OH^-",
    "E=E^0-RT/(nF) ln Q",
]


def styled(disp):
    """'MnO2' with italic letters shown as _x_."""
    from rules.equations import _italic, _plain
    return "".join(f"_{_plain(c)}_" if _italic(c) else _plain(c) for c in disp)


def leaves(bridge):
    out = []
    for eq in bridge.equations():
        out.append(" | ".join(f"{lf['role'][:3]}:{styled(lf['disp'])}" for lf in eq["leaves"]))
    return out


def main():
    import word_bridge  # noqa: F401  (first: it sets the folder for the generated Word wrappers)
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    os.makedirs(OUT, exist_ok=True)
    app = __import__("private_word").start(100)
    doc = app.Documents.Add()
    path = os.path.join(OUT, "equations.docx")
    fails = []
    try:
        doc.Content.Text = "Equations from the feedback:"
        for t in EQS:
            doc.Content.InsertParagraphAfter()
            r = doc.Paragraphs(doc.Paragraphs.Count).Range
            r.InsertBefore(t)
            r = doc.Paragraphs(doc.Paragraphs.Count).Range
            rr = doc.Range(r.Start, r.End - 1)
            doc.OMaths.Add(rr).OMaths(1).BuildUp()
        if os.path.exists(path):
            os.remove(path)
        doc.SaveAs2(path, 16)
        from word_bridge import WordBridge
        b = WordBridge(doc.FullName)
        b.snapshot()
        before = leaves(b)
        text0 = doc.Content.Text
        print("BEFORE"), [print("  ", x) for x in before]
        from runner import Runner
        r = Runner()
        r.set_profile("26-2499_Saji.yaml")
        r.submit({"type": "attach", "doc": doc.FullName})
        r.submit({"type": "run", "rules": ["14.1-EQ", "14.4-EQBAL"], "options": {"accept_all": True}, "author": "CE"})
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
            print("   log", e["rule"], e["action"], repr(e["old"]), "->", repr(e["new"]), e["note"][:90])
        b2 = WordBridge(doc.FullName)
        b2.snapshot()
        after = leaves(b2)
        print("AFTER"), [print("  ", x) for x in after]
        joined = "\n".join(after)
        expect = ["bas:rate=", "sub:MnO2", "sub:a", "sub:IR", "_I_·_d_", "_A_·_κ_", "bas:ln", "bas:_E_="]
        for x in expect:
            if x not in joined:
                fails.append(f"expected {x!r} after the run")
        for bad in ["_r__a__t__e_", "_M__n__O_", "_F__e_", "_H_", "_O_", "_A__l_", "_l_"]:
            if bad in joined:
                fails.append(f"still italic: {bad}")
        if after[2].count("_n_") != 2:
            fails.append("n in Mn^n+ and ne− must stay italic, the n of Mn roman: " + after[2])
        if not after[2].startswith("bas:M | bas:n"):
            fails.append("Mn must be roman: " + after[2])
        revs = [rv for rv in doc.Revisions if rv.Author == "CE"]
        if not revs:
            fails.append("equation changes are not tracked")
        qs = [c.Range.Text for c in doc.Comments]
        print("queries:", qs)
        if not any("“M”" in q and "Mn" in q for q in qs):
            fails.append("missing AU query for M vs Mn")
        if s["status"] != "done":
            fails.append(f"run ended {s['status']}")
        # reject everything -> original equations back
        doc.Revisions.RejectAll()
        for c in list(doc.Comments):
            c.Delete()
        b3 = WordBridge(doc.FullName)
        b3.snapshot()
        if leaves(b3) != before:
            fails.append("rejecting the changes did not restore the equations: " + str(leaves(b3)))
    finally:
        doc.Close(False)
    print("\nFAILURES:" if fails else "\nALL EQUATION CHECKS PASSED")
    for f in fails:
        print("  FAIL", f)


if __name__ == "__main__":
    main()

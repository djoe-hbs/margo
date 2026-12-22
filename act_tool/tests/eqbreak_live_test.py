"""Live test of 14-EQBREAK and 14.5.12 in a private, hidden Word with invented equations. usage: python tests/eqbreak_live_test.py"""
import review_live_test as L
import sys

import private_word
from runner import Runner

LONG = "y=(a+b+c+d+f+g)+(h+i+j+k+l+m+n)-(p+q+r+s+t+u+v)×(w+x+z+a+b+c+d)+(a_1+a_2+a_3+a_4+a_5+a_6)=(b_1+b_2+b_3+b_4+b_5)+c_1"
FRAC = LONG.replace("+(a_1", "+(a+b)/(c+d)+(a_1")
EQS = [(FRAC, ""), ("y=(a+b)/(c+d)+√(a+b)+(a+b)^2-∑_(i=1)^n▒x_i", ""), ("y=a+b+c+d+f+g+h+i+j+k+l+m+n+p+q+r+s+t+u+v+w+x+z+a+b+c+d+a+b+c+d+f+g", ""),
       ("aA(aq)+bB(aq)+cC(aq)→"+LONG[2:], ""), (LONG, "\t(2.1)"), (LONG, "")]


def main():
    app = private_word.start()
    try:
        d = app.Documents.Add()
        d.Content.Text = "\r".join(["The Feline and streptococcal data."] + [e + n for e, n in EQS] + ["End."])
        d.Range(15, 28).Font.Italic = True
        for k in range(len(EQS), 0, -1):
            r = d.Paragraphs(k + 1).Range
            r.MoveEnd(1, -1 - len(EQS[k - 1][1]))
            d.OMaths.Add(r)
        for k in range(1, d.OMaths.Count + 1):
            d.OMaths(k).BuildUp()
        for k in range(len(EQS)):
            d.Paragraphs(k + 2).Style = L_style(d)
        r = Runner()
        r.set_profile("default_US.yaml")
        r._attach({"doc": d.FullName})
        before = d.Content.Text
        r._scan({"rules": ["14-EQBREAK", "14.5.12"]})
        L.ok("preview counts, changes nothing", r.state()["counts"] == {"14-EQBREAK": 2, "14.5.12": 2} and d.OMaths(1).Breaks.Count == 0, r.state()["counts"])
        app.Selection.SetRange(33, 33)
        d.Bookmarks.Add('here', app.Selection.Range)
        r._run({"rules": ["14-EQBREAK", "14.5.12"], "options": {"accept_all": True, "after": True}, "author": "CE"})
        counts = [d.OMaths(k).Breaks.Count for k in range(1, 7)]
        L.ok("only the long display equation is broken", counts[0] >= 1 and counts[1:] == [0] * 5, counts)
        om = d.OMaths(1)
        at = [om.Breaks(k).Range.Start for k in range(1, counts[0] + 1)]
        L.ok("the cursor is where it was", app.Selection.Start == d.Bookmarks('here').Range.Start, (app.Selection.Start, d.Bookmarks('here').Range.Start))
        L.ok("each break is before a symbol after a bracket", all((om.Breaks(k).Range.Text or "")[0] in "=+−×" for k in range(1, counts[0] + 1)), at)
        L.ok("no more bad breaks", not [e for e in r.bridge.long_equations() if not e["inline"]])
        L.ok("derived words", d.Paragraphs(1).Range.Text.startswith("The feline and") or "feline" in r.bridge.current_text(0), d.Paragraphs(1).Range.Text)
        L.ok("roman", not any(c.Italic for c in d.Paragraphs(1).Range.Characters))
        its = [i for i in r.rv.items if i.rule == "14-EQBREAK"]
        print("     ", [(i.kind, i.old, i.new, i.note[:60]) for i in its])
        L.ok("cards: one change, one left for the user", sorted(i.kind for i in its) == ["changes", "skipped"])
        it = next(i for i in its if i.kind == "changes")
        r._rv_do("rv_reject", {"ids": [it.id]})
        L.ok("reject removes the breaks", d.OMaths(1).Breaks.Count == 0 and it.state == "rejected", it.err)
        r._rv_do("rv_restore", {"specs": [{"id": it.id, "state": "", "text": it.new, "edited": False}]})
        L.ok("undo puts them back", d.OMaths(1).Breaks.Count == counts[0] and it.state == "", it.err)
        r._rv_do("rv_reject", {"ids": [i.id for i in r.rv.items if i.kind == "changes"]})
        L.ok("everything back", d.Content.Text == before and d.Revisions.Count == 0, d.Revisions.Count)
        d.Close(0)
    finally:
        app.ScreenUpdating = True
    print("FAILED: " + ", ".join(L.FAILED) if L.FAILED else "all live checks passed")
    sys.exit(bool(L.FAILED))


def L_style(d):
    try:
        return d.Styles("DispEq")
    except Exception:
        return d.Styles.Add("DispEq", 1)


if __name__ == "__main__":
    main()

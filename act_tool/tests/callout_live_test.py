"""Live test of 14.2-callout (equation number in brackets) in a private, hidden Word with invented text."""
import sys

import private_word
import review_live_test as L
from runner import Runner

TEXT = ["From Eq. 2.1 we get the rate.", "The rate (Eq. 2.12) is high.", "Equation 2.3 and equations 2.4 and 2.5 agree.",
        "The field Eq. @ is linked.", "The linked rate (Eq. @) is high.", "See also Eq. @"]
WANT = ["From Eq. (2.1) we get the rate.", TEXT[1], "Equation (2.3) and Eqs. (2.4) and (2.5) agree.",
        "The field Eq. (2.7) is linked.", "The linked rate (Eq. 2.7) is high.", "See also Eq. (2.7)"]


def main():
    app = private_word.start()
    d = app.Documents.Add()
    d.Content.Text = "\r".join(TEXT)
    for k, t in enumerate(TEXT, 1):
        if "@" in t:                                         # a field that shows 2.7, as a cross-reference does
            a = d.Paragraphs(k).Range.Start + t.index("@")
            r = d.Range(a, a + 1)
            r.Text = ""
            d.Fields.Add(r, -1, 'QUOTE "2.7"', False)

    def texts():
        d.ActiveWindow.View.RevisionsFilter.Markup = 0
        d.ActiveWindow.View.RevisionsFilter.View = 0
        return [(p.Range.Text or "").strip("\r") for p in d.Paragraphs]
    before = texts()
    L.ok("fields show their number", before[3] == "The field Eq. 2.7 is linked.", before[3])
    job = {"rules": ["14.2-callout"], "options": {"accept_all": True, "after": True}, "author": "CE"}

    def run():
        r = Runner()
        r.set_profile("default_US.yaml")
        r._attach({"doc": d.FullName})
        r._run(job)
        return r, [i for i in r.rv.items if i.kind in ("changes", "queries", "skipped")]
    r, its = run()
    after = texts()
    L.ok("callouts", after == WANT, after)
    L.ok("all tracked", d.Revisions.Count > 0 and all(x.Author == "CE" for x in d.Revisions), d.Revisions.Count)
    r2, again = run()
    L.ok("a second run changes nothing", not again and texts() == WANT, [(i.old, i.new) for i in again])
    r._rv_do("rv_reject", {"ids": [i.id for i in its]})
    L.ok("reject gives everything back", texts() == before, [(i.state, i.err) for i in its if i.err] or texts())
    run()
    app.UserName, d.TrackRevisions = "CE", False
    d.Fields.Update()
    L.ok("the brackets stay when the fields are updated", d.Fields.Count == 3 and texts() == WANT, texts())
    d.Close(0)
    print("FAILED: " + ", ".join(L.FAILED) if L.FAILED else "all live checks passed")
    sys.exit(bool(L.FAILED))


if __name__ == "__main__":
    main()

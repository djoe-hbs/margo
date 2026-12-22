"""Live test of 9.12 (unit conversions in table footnotes) in a private, hidden Word with invented tables."""
import sys

import private_word
import review_live_test as L
from runner import Runner

TABLES = [  # caption, rows, note below the table (or None), the next paragraph's style
    ("Table 1 Energy of wood.", [["Sample", "Energy (J; 1 cal = 4.184 J)"], ["Oak", "25"]], None, "Heading 1"),
    ("Table 2 Pressure.", [["Sample", "Pressure (kPa; 1 atm = 101.3 kPa)"], ["Oak", "30"]], "Values are means.", "Normal"),
    ("Table 3 Work.", [["Sample", "Work (J)"], ["Oak", "35"]], "To convert J to cal, divide by 4.184.", "Normal"),
    ("Table 4 Mass.", [["Sample", "Mass (kg)"], ["Oak", "45"]], None, "Normal"),
]


def main():
    app = private_word.start()
    d = app.Documents.Add()
    fn = d.Styles.Add("Table Footnote", 1)
    fn.BaseStyle = "Normal"
    for cap, rows, note, nxt in TABLES:
        for t, style in ((cap, "Caption"), ("@", "Normal"), (note, "Table Footnote"), ("Next part", nxt)):
            if t is None:
                continue
            r = d.Paragraphs(d.Paragraphs.Count).Range
            if t == "@":
                d.Content.InsertParagraphAfter()             # the paragraph after the table
                tb = d.Tables.Add(r, len(rows), len(rows[0]))
                for i, row in enumerate(rows, 1):
                    for k, c in enumerate(row, 1):
                        tb.Cell(i, k).Range.Text = c
                continue
            r.InsertBefore(t)
            d.Paragraphs(d.Paragraphs.Count).Style = style
            d.Content.InsertParagraphAfter()
            d.Paragraphs(d.Paragraphs.Count).Style = "Normal"

    def texts():
        d.ActiveWindow.View.RevisionsFilter.Markup = 0
        d.ActiveWindow.View.RevisionsFilter.View = 0
        return [((p.Range.Text or "").strip("\r\x07"), p.Style.NameLocal) for p in d.Paragraphs]
    before, n0 = texts(), d.Content.Text
    r = Runner()
    r.set_profile("default_US.yaml")
    r._attach({"doc": d.FullName})
    job = {"rules": ["9.12"], "options": {"accept_all": True, "after": True}, "author": "CE"}
    r._run(job)
    after = texts()
    [print("     ", x) for x in after if x[0]]
    flat = [t for t, _ in after]
    L.ok("headings", all(x in flat for x in ("Energy (Ja)", "Pressure (kPaa)", "Work (Ja)", "Mass (kg)")))
    k = flat.index("a To convert J to cal, divide by 4.184.")
    L.ok("new footnote directly below the table, with the footnote style", after[k][1] == "Table Footnote" and not d.Paragraphs(k + 1).Range.Information(12)
         and flat[k + 1] == "Next part" and after[k + 1][1] == "Heading 1", after[k:k + 2])
    k2 = flat.index("a To convert kPa to atm, divide by 101.3.")
    L.ok("after the existing note", flat[k2 - 1] == "Values are means." and after[k2][1] == "Table Footnote")
    raised = []
    for p in d.Paragraphs:
        cs = [c for c in p.Range.Characters if c.Font.Superscript]
        raised += ["".join(c.Text for c in cs)] if cs else []
    L.ok("only the marks are raised", raised == ["a"] * 6, raised)
    its = [i for i in r.rv.items if i.kind in ("changes", "queries", "skipped")]
    print("     ", [(i.kind, i.old, i.new, i.fmt) for i in its])
    L.ok("all tracked", d.Revisions.Count >= 6 and all(x.Author == "CE" for x in d.Revisions), d.Revisions.Count)
    n = len(its)
    r2 = Runner()
    r2.set_profile("default_US.yaml")
    r2._attach({"doc": d.FullName})
    r2._run(job)
    L.ok("a second run changes nothing", not [i for i in r2.rv.items if i.kind != "gone"] and texts() == after, [(i.old, i.new) for i in r2.rv.items])
    r._rv_do("rv_reject", {"ids": [i.id for i in its]})
    L.ok("reject gives everything back", texts() == before and d.Content.Text == n0 and n >= 6, [(i.state, i.err) for i in its if i.err] or [x for x in zip(before, texts()) if x[0] != x[1]][:4])
    d.Close(0)
    print("FAILED: " + ", ".join(L.FAILED) if L.FAILED else "all live checks passed")
    sys.exit(bool(L.FAILED))


if __name__ == "__main__":
    main()

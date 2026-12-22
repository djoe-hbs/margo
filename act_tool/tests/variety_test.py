"""Runs every applicable rule on many different kinds of Word document, built through Word itself,
and checks invariants that must hold for any document:

  1. the run finishes without errors and Word's own settings are restored afterwards;
  2. every change and comment Margo makes is tracked under the Margo author name;
  3. rejecting Margo's changes (and deleting its comments) gives back the original text exactly, and
     fields, hyperlinks, equations, notes, comments, content controls, bookmarks, tables, shapes,
     headers and paragraph count are all intact;
  4. after accepting Margo's changes, the structure is still intact and a second run finds nothing
     more to edit (no rule fights another) and adds no duplicate queries.

    python tests/variety_test.py [variant ...]

Documents are created in ../test_runs/variety/ and only those are opened/closed."""
import os
import shutil
import sys
import time
import traceback

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
OUT = os.path.abspath(os.path.join(HERE, "..", "test_runs", "variety"))
PNG = os.path.join(HERE, "packaging", "margo.png")
AUTHOR = "Margo Test"   # distinct from anything Word or a builder could use

EN = [
    "The non-conductive electrode was heated to 80◦C for 30 mins.",
    "We optimised the aluminium cell and the colour of the electrolyte changed.",
    "A 32mA current flowed across the electrode-electrolyte interface.",
    "The Michaelis-Menten model gave values of 20-30 mM.",
    "Crystals of Na2SO4 10H2O and Ca++ ions were dissolved in water at 25 °C.",
    "The sample was collected on June 2nd, 2026 and analysed later.",
    "10 samples were tested in the the cell.",
    "The extent — as shown — is large and the range is 5 - 10 V.",
    "Escherichia coli was grown in 1.5-M HCl with poly vinyl chloride and iron (II) chloride.",
    'He said "this works" to the team. See the next chapter and page 192 for details.',
    "The reactor is shown in Fig. 2.1 and earlier work (1, 2) reported similar results.",
]
DE = [
    'Der Autor schrieb: "Das ist wichtig" und z.B. auch d.h. mehr.',
    "In den 1980'er Jahren stieg der Anteil auf 5 % bei 3,5 m.",
    "Siehe Fig. 2.1 und Table 3.2 sowie die DIN 1055-100 Norm.",
]


# ============================================================================ building documents
def add(doc, text, style=None):
    """Append a paragraph; returns its Range (without the paragraph mark)."""
    last = doc.Paragraphs(doc.Paragraphs.Count).Range
    if len(last.Text) > 1:
        doc.Content.InsertParagraphAfter()
        last = doc.Paragraphs(doc.Paragraphs.Count).Range
    start = last.Start
    last.InsertBefore(text)
    r = doc.Range(start, start + len(text.encode("utf-16-le")) // 2)
    if style:
        try:
            r.Paragraphs(1).Style = style
        except Exception:
            pass
    return r


def sub(doc, r, needle, nth=1):
    """Range of the nth occurrence of needle inside range r (Word Find: safe around fields)."""
    end = r.End
    rng = doc.Range(r.Start, end)
    for _ in range(nth):
        f = rng.Find
        f.ClearFormatting()
        ok = f.Execute(FindText=needle, MatchCase=True, Forward=True, Wrap=0, MatchWildcards=False)
        assert ok and rng.End <= end, (needle, r.Text)
        found = doc.Range(rng.Start, rng.End)
        rng = doc.Range(rng.End, end)
    return found


def act_styles(doc):
    for name in ["Text", "Chap title", "1 hd", "2 hd", "Refs", "Ref title", "Fig title", "T title", "Code", "DispEq"]:
        try:
            doc.Styles(name)
        except Exception:
            doc.Styles.Add(name, 1)
    doc.Styles("Code").Font.Name = "Courier New"


def b_builtin(app, doc):
    add(doc, "ELECTROCHEMICAL TESTING", "Title")
    add(doc, "1.1 INTRODUCTION", "Heading 1")
    for t in EN:
        add(doc, t, "Normal")
    add(doc, "Fig. 2.1. Schematic of the reactor", "Caption")
    add(doc, "References", "Heading 1")
    add(doc, "1. J. A. Smith, B. Doe and K. Lee. Title. J. Electrochem. Soc. 2020, 12, 100-110. DOI: 10.1000/xyz", "Normal")
    add(doc, "2. Brown, C. Another paper. Nature 2019, 5, 1-5. in press", "Normal")


def b_act(app, doc):
    act_styles(doc)
    add(doc, "ELECTROCHEMICAL TESTING", "Chap title")
    add(doc, "1.1 INTRODUCTION", "1 hd")
    for t in EN:
        add(doc, t, "Text")
    add(doc, "for i in range(10):  print(i-1)   # non-trivial  80C  2nd", "Code")
    add(doc, "Fig. 2.1. Schematic of the reactor", "Fig title")
    add(doc, "References", "Ref title")
    add(doc, "1. J. A. Smith, B. Doe and K. Lee. Title. J. Electrochem. Soc. 2020, 12, 100-110. DOI: 10.1000/xyz", "Refs")
    add(doc, "3. Green, J. A.; White, B. Semicolon list. Chem. Rev. 2018, 3, 1-9.", "Refs")


def b_fields(app, doc):
    act_styles(doc)
    r = add(doc, "See the reactor (link) and the colour data for 20-30 mins here.", "Text")
    doc.Hyperlinks.Add(Anchor=sub(doc, r, "(link)"), Address="https://example.com/non-linear-20-30",
                       TextToDisplay="the optimised reactor at 80◦C")
    r = add(doc, "Figure X. Schematic of the aluminium cell at 20-30 mins.", "Fig title")
    doc.Fields.Add(sub(doc, r, "X"), -1, "SEQ Figure \\* ARABIC", False)
    r = add(doc, "Earlier work CIT reported the colour change at 20-30 mins.", "Text")
    f = doc.Fields.Add(sub(doc, r, "CIT"), -1, 'ADDIN EN.CITE <EndNote><Cite><Author>Smith</Author></Cite></EndNote>', False)
    f.Result.Text = "(1, 2)"
    r = add(doc, "As shown in REFX the optimised cell worked on page PG for 30 mins.", "Text")
    doc.Bookmarks.Add("fig1", sub(doc, doc.Paragraphs(2).Range, "Schematic"))
    doc.Fields.Add(sub(doc, r, "REFX"), -1, "REF fig1 \\h", False)
    doc.Fields.Add(sub(doc, r, "PG"), 33, "", False)            # PAGE
    r = add(doc, "Date of analysis: DT, and the the colour was noted.", "Text")
    doc.Fields.Add(sub(doc, r, "DT"), -1, 'DATE \\@ "MMMM d, yyyy"', False)
    for t in EN[:4]:
        add(doc, t, "Text")


def b_notes(app, doc):
    act_styles(doc)
    for t in EN[:6]:
        r = add(doc, t, "Text")
    r = doc.Paragraphs(2).Range
    doc.Footnotes.Add(doc.Range(r.End - 1, r.End - 1), Text="We optimised the aluminium cell for 30 mins.")
    r = doc.Paragraphs(3).Range
    doc.Endnotes.Add(doc.Range(r.End - 1, r.End - 1), Text="The colour changed at 20-30 mV.")
    doc.Comments.Add(sub(doc, doc.Paragraphs(4).Range, "Michaelis-Menten"), "Existing comment from the editor.")
    doc.Sections(1).Headers(1).Range.Text = "Running head: optimised colour 20-30"
    doc.Sections(1).Footers(1).Range.Text = "Footer non-linear text"


def b_tracked(app, doc):
    act_styles(doc)
    for t in EN:
        add(doc, t, "Text")
    old = (app.Options.UseLocalUserInfo, app.UserName, app.UserInitials)
    try:
        app.Options.UseLocalUserInfo = True
        app.UserName, app.UserInitials = "Other Editor", "OE"
        doc.TrackRevisions = True
        sub(doc, doc.Paragraphs(1).Range, "non-").Delete()                    # deletion inside the word
        sub(doc, doc.Paragraphs(2).Range, "aluminium").InsertAfter(" foil")   # insertion
        doc.Paragraphs(4).Range.Delete()                                        # whole paragraph deleted
        sub(doc, doc.Content, "June").Font.Bold = True                         # formatting change
        r = sub(doc, doc.Content, "the the")
        r.Text = "the test"                                                     # replaced text
        doc.TrackRevisions = False
    finally:
        app.Options.UseLocalUserInfo, app.UserName, app.UserInitials = old
    doc.ActiveWindow.View.RevisionsFilter.Markup = 2      # all markup
    doc.ActiveWindow.View.RevisionsFilter.View = 1        # "Original" view – Margo must cope and restore it


def b_objects(app, doc):
    act_styles(doc)
    r = add(doc, "The energy EQN of the optimised cell rose by 20-30 mV.", "Text")
    e = sub(doc, r, "EQN")
    e.Text = "E=mc^2"
    m = doc.OMaths.Add(e)
    m.OMaths(1).BuildUp()
    r = add(doc, "x=a/b", "DispEq")
    doc.OMaths.Add(r).OMaths(1).BuildUp()
    r = add(doc, "where x is the colour index and the the value is 30 mins.", "Text")
    r = add(doc, "We optimised the aluminium cell in the second run.", "Text")
    doc.ContentControls.Add(1, sub(doc, r, "optimised the aluminium"))
    r = add(doc, "A picture PIC of the non-conductive electrode at 80◦C.", "Text")
    p = sub(doc, r, "PIC")
    p.Text = ""
    doc.InlineShapes.AddPicture(PNG, False, True, p)
    r = add(doc, "Bookmarked 20-30 mins of the colour test.", "Text")
    doc.Bookmarks.Add("bm_span", sub(doc, r, "20-30 mins of the colour"))
    s = doc.Shapes.AddTextbox(1, 300, 300, 200, 60)
    s.TextFrame.TextRange.Text = "Text box: optimised colour 20-30 mins"
    r = add(doc, "Hidden HID text and the colour here.", "Text")
    h = sub(doc, r, "HID")
    h.Text = "optimised aluminium "
    h.Font.Hidden = True


def b_chars(app, doc):
    act_styles(doc)
    add(doc, "Emoji \U0001f600 and math \U0001d465 with non-linear behaviour.", "Text")
    add(doc, "Soft­hyphen and non‑breaking hyphen in the optimised colour.", "Text")
    add(doc, "Line\x0bbreak inside the the paragraph at 20-30 mins.", "Text")
    add(doc, "Tab\tseparated  values , before punctuation .", "Text")
    add(doc, "No break space 5 mL and thin 5 mL at 80◦C.", "Text")
    add(doc, "Zero​width and combining é accent with aluminium.", "Text")
    add(doc, "Arabic العربية mixed with optimised colour.", "Text")
    r = add(doc, "Before page break PB after the colour.", "Text")
    sub(doc, r, "PB").InsertBreak(7)                       # page break
    add(doc, "x" * 3000 + " non-linear " + "y" * 3000, "Text")
    add(doc, "Ends with a number 5", "Text")
    add(doc, "", "Text")
    add(doc, "   ", "Text")


def b_tables(app, doc):
    act_styles(doc)
    add(doc, "The table shows the colour after 30 mins.", "Text")
    r = add(doc, "TABLE", "Text")
    t = doc.Tables.Add(r, 4, 3)
    cells = [["TIME (hrs).", "TEMPERATURE", "colour"], ["2 hrs", "80 °C", "optimised"],
             ["4 hrs", "20-30 mins", "non-linear"], ["x", "y", "z"]]
    for i, row in enumerate(cells, 1):
        for j, v in enumerate(row, 1):
            t.Cell(i, j).Range.Text = v
    t.Cell(4, 1).Range.Text = "First para of cell\rthe the second para"
    t.Cell(4, 2).Merge(t.Cell(4, 3))
    inner = t.Cell(3, 3).Tables.Add(t.Cell(3, 3).Range, 2, 2)
    inner.Cell(1, 1).Range.Text = "aluminium"
    inner.Cell(2, 2).Range.Text = "5 - 10 V"
    add(doc, "After the table the the text continues for 30 mins.", "Text")


def b_lists(app, doc):
    act_styles(doc)
    add(doc, "The steps were as follows", "Text")
    for t in ["optimise the aluminium cell", "Heat to 80◦C for 30 mins", "measure the colour"]:
        r = add(doc, t, "Text")
        r.ListFormat.ApplyNumberDefault()
    add(doc, "Bullets:", "Text")
    for t in ["non-linear behaviour.", "20-30 mins"]:
        r = add(doc, t, "Text")
        r.ListFormat.ApplyBulletDefault()


def b_german(app, doc):
    act_styles(doc)
    add(doc, "Elektrochemische Verfahren", "Chap title")
    for t in DE:
        add(doc, t, "Text")
    add(doc, "Figure 2.1 Aufbau des Reaktors", "Fig title")


def b_big(app, doc):
    doc.Content.Text = "\r".join(EN[i % len(EN)] for i in range(int(os.environ.get("BIG", 1500))))


def b_empty(app, doc):
    pass


VARIANTS = {   # name: (builder, profile, save-format or None for unsaved, extra)
    "builtin_styles": (b_builtin, "default_US.yaml", "docx"),
    "act_styles": (b_act, "default_US.yaml", "docx"),
    "fields": (b_fields, "default_US.yaml", "docx"),
    "notes_comments_headers": (b_notes, "default_US.yaml", "docx"),
    "tracked_other_author": (b_tracked, "default_US.yaml", "docx"),
    "objects": (b_objects, "default_US.yaml", "docx"),
    "special_chars": (b_chars, "default_US.yaml", "docx"),
    "tables": (b_tables, "default_US.yaml", "docx"),
    "lists": (b_lists, "default_US.yaml", "docx"),
    "german": (b_german, "default_DE.yaml", "docx"),
    "uk_profile_saji": (b_act, "26-2499_Saji.yaml", "docx"),
    "legacy_doc": (b_act, "default_US.yaml", "doc"),
    "rtf": (b_builtin, "default_US.yaml", "rtf"),
    "unsaved_new": (b_act, "default_US.yaml", None),
    "protected_tracked_only": (b_act, "default_US.yaml", "docx"),
    "protected_read_only": (b_act, "default_US.yaml", "docx"),
    "big_1500": (b_big, "default_US.yaml", "docx"),
    "empty": (b_empty, "default_US.yaml", "docx"),
}
FORMATS = {"docx": (16, ".docx"), "doc": (0, ".doc"), "rtf": (6, ".rtf")}


# ============================================================================ inspection
def final_text(doc):
    try:
        doc.ActiveWindow.View.RevisionsFilter.View = 0
    except Exception:
        pass
    return doc.Content.Text


def structure(doc):
    def safe(fn):
        try:
            return fn()
        except Exception as e:
            return f"<{type(e).__name__}>"
    s = {
        "paragraphs": doc.Paragraphs.Count,
        "fields": [(f.Type, f.Code.Text) for f in doc.Fields],
        "field_results": [f.Result.Text for f in doc.Fields if f.Type not in (33, 31)],   # not PAGE/DATE
        "hyperlinks": [h.Address for h in doc.Hyperlinks],
        "omaths": [m.Range.Text for m in doc.OMaths],
        "footnotes": [f.Range.Text for f in doc.Footnotes],
        "endnotes": [f.Range.Text for f in doc.Endnotes],
        "comments": sorted((c.Range.Text, c.Scope.Text) for c in doc.Comments if c.Author != AUTHOR),
        "content_controls": [c.Type for c in doc.ContentControls],
        "bookmarks": sorted(b.Name for b in doc.Bookmarks),
        "inline_shapes": doc.InlineShapes.Count,
        "shapes": [safe(lambda sh=sh: sh.TextFrame.TextRange.Text) for sh in doc.Shapes],
        "tables": [(t.Rows.Count, t.Columns.Count, t.Tables.Count) for t in doc.Tables],
        "headers": [doc.Sections(1).Headers(1).Range.Text, doc.Sections(1).Footers(1).Range.Text],
        "other_revisions": sorted((rv.Type, rv.Range.Text) for rv in doc.Revisions if rv.Author != AUTHOR),
    }
    return s


def word_opts(app):
    o = app.Options
    return {"SmartCutPaste": o.SmartCutPaste, "UseLocalUserInfo": o.UseLocalUserInfo,
            "UserName": app.UserName, "UserInitials": app.UserInitials, "ScreenUpdating": app.ScreenUpdating}


def margo_revisions(doc):
    return [rv for rv in doc.Revisions if rv.Author == AUTHOR]


# ============================================================================ running
def run_margo(runner, doc, profile, timeout=900):
    runner.set_profile(profile)
    ids = [r.id for r in runner.rules if not getattr(r, "ai", False) and r.applicable(runner.profile)[0]
           and not r.d.get("ai")]
    with runner.lock:
        runner.log.clear()
    runner.submit({"type": "attach", "doc": doc.FullName})
    runner.submit({"type": "run", "rules": ids, "options": {"accept_all": True}, "author": AUTHOR})
    time.sleep(0.4)
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = runner.state()
        if s.get("pending"):
            runner.decide({"action": "accept"})
        if not s["busy"] and runner.jobs.empty() and s["status"] in ("done", "error", "stopped"):
            break
        time.sleep(0.15)
    s = runner.state()
    with runner.lock:
        log = list(runner.log)
    return s, log, time.time() - t0, len(ids)


def build(app, name):
    builder, profile, fmt = VARIANTS[name]
    doc = app.Documents.Add()
    doc.TrackRevisions = False
    builder(app, doc)
    if name == "protected_tracked_only":
        doc.Protect(0, True, "")
    if name == "protected_read_only":
        doc.Protect(3, True, "")
    path = None
    if fmt:
        code, ext = FORMATS[fmt]
        path = os.path.join(OUT, name + ext)
        for d in list(app.Documents):          # a copy of this harness file left open by an earlier run
            try:
                if os.path.normcase(d.FullName) == os.path.normcase(path):
                    d.Close(SaveChanges=False)
            except Exception:
                pass
        if os.path.exists(path):
            os.remove(path)
        doc.SaveAs2(path, FileFormat=code)
    return doc, path


def settle(doc, verb):
    """Reject or accept Margo's changes. Word needs about a second to find a revision by number in a long document,
    so all at once when there are no others."""
    if len(margo_revisions(doc)) == doc.Revisions.Count:
        getattr(doc.Revisions, verb + "All")()
        return
    for k in range(doc.Revisions.Count, 0, -1):
        rv = doc.Revisions(k)
        if rv.Author == AUTHOR:
            getattr(rv, verb)()


def check_variant(app, runner, name):
    problems, notes = [], []
    _, profile, fmt = VARIANTS[name]
    doc, path = build(app, name)
    view_before = doc.ActiveWindow.View.RevisionsFilter.View
    markup_before = doc.ActiveWindow.View.RevisionsFilter.Markup
    text0 = final_text(doc)
    doc.ActiveWindow.View.RevisionsFilter.View = view_before
    st0 = structure(doc)
    opts0 = word_opts(app)
    try:
        s, log, secs, nrules = run_margo(runner, doc, profile)
        acts = {}
        for e in log:
            acts[e["action"]] = acts.get(e["action"], 0) + 1
        notes.append(f"{nrules} rules, {secs:.1f}s, {acts}")
        if name == "protected_read_only":
            if s["status"] != "error" or "protect" not in (s["message"] or "").lower():
                problems.append(f"read-only protection: expected a clear error, got {s['status']}: {s['message']}")
            else:
                notes.append("clear error: " + s["message"])
            return problems, notes, doc, path
        if s["status"] != "done":
            problems.append(f"run ended {s['status']}: {s['message']}")
        for e in log:
            if e["action"] in ("error",):
                problems.append(f"{e['rule']} error p{e['para']}: {e['note']} {e['old']!r}")
        stale = [e for e in log if e["action"] == "stale"]
        if stale:
            notes.append(f"{len(stale)} stale: " + "; ".join(f"{e['rule']} {e['old']!r}" for e in stale[:5]))
        if word_opts(app) != opts0:
            problems.append(f"Word options not restored: {opts0} -> {word_opts(app)}")
        v = doc.ActiveWindow.View.RevisionsFilter
        if (v.View, v.Markup) != (view_before, markup_before):
            problems.append(f"revisions view changed {(view_before, markup_before)} -> {(v.View, v.Markup)}")
        # every new comment is Margo's
        margo_comments = [c for c in doc.Comments if c.Author == AUTHOR]
        n_q = sum(1 for e in log if e["action"] == "queried")
        if len(margo_comments) != n_q:
            problems.append(f"{n_q} queries logged but {len(margo_comments)} Margo comments")
        n_rev = len(margo_revisions(doc))
        edits = sum(1 for e in log if e["action"] in ("applied", "edited"))
        if edits and not n_rev:
            problems.append("edits logged but no Margo revisions")
        # untracked change detector: everything except Margo's tracked changes must be original
        if path:
            doc.Save()
            run_copy = path.replace(".", "_run.", 1) if False else os.path.splitext(path)[0] + "_run" + os.path.splitext(path)[1]
            shutil.copy2(path, run_copy)
        if name == "protected_tracked_only":
            doc.Unprotect("")
        settle(doc, "Reject")
        for c in [c for c in doc.Comments if c.Author == AUTHOR]:
            c.Delete()
        text1 = final_text(doc)
        if text1 != text0:
            import difflib
            sm = difflib.SequenceMatcher(None, text0, text1, autojunk=False)
            diffs = [(op, text0[a1 - 15:a2 + 15], text1[b1 - 15:b2 + 15]) for op, a1, a2, b1, b2 in sm.get_opcodes()
                     if op != "equal"][:4]
            problems.append(f"UNTRACKED CHANGE: text after rejecting Margo's changes differs: {diffs}")
        st1 = structure(doc)
        for k in st0:
            if st0[k] != st1[k]:
                problems.append(f"after reject, {k} differs: {str(st0[k])[:200]} -> {str(st1[k])[:200]}")
        # accepted copy: structure intact, second run idempotent
        if path:
            doc.Close(SaveChanges=False)
            doc = None
            acc = os.path.splitext(path)[0] + "_acc" + os.path.splitext(path)[1]
            shutil.copy2(run_copy, acc)
            d2 = app.Documents.Open(acc)
            try:
                if name == "protected_tracked_only":
                    d2.Unprotect("")
                settle(d2, "Accept")
                if name == "protected_tracked_only":
                    d2.Protect(0, True, "")
                st2 = structure(d2)
                for k in st0:
                    if k in ("comments",):
                        continue
                    if k == "field_results":
                        if st0[k] != st2[k]:
                            problems.append(f"field result text edited: {st0[k]} -> {st2[k]}")
                        continue
                    if k == "content_controls" or k == "shapes" or k == "other_revisions" or k == "footnotes" \
                            or k == "endnotes" or k == "headers":
                        if st0[k] != st2[k] and k not in ("other_revisions",):
                            notes.append(f"{k} changed after accept: {str(st2[k])[:120]}")
                        continue
                    if st0[k] != st2[k]:
                        problems.append(f"after accept, {k} differs: {str(st0[k])[:200]} -> {str(st2[k])[:200]}")
                q_before = sum(1 for c in d2.Comments if c.Author == AUTHOR)
                s2, log2, secs2, _ = run_margo(runner, d2, profile)
                again = [e for e in log2 if e["action"] in ("applied", "edited")]
                if again:
                    problems.append(f"second run changed {len(again)} more: " +
                                    "; ".join(f"{e['rule']} {e['old']!r}->{e['new']!r} in {e['context']!r}" for e in again[:8]))
                q_after = sum(1 for c in d2.Comments if c.Author == AUTHOR)
                if q_after > q_before:
                    problems.append(f"second run added {q_after - q_before} duplicate queries")
                if s2["status"] != "done":
                    problems.append(f"second run ended {s2['status']}: {s2['message']}")
                d2.Save()
            finally:
                d2.Close(SaveChanges=False)
        return problems, notes, doc, path
    except Exception:
        problems.append("HARNESS/TOOL EXCEPTION: " + traceback.format_exc(limit=4))
        return problems, notes, doc, path


def main():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    os.makedirs(OUT, exist_ok=True)
    app = __import__("private_word").start(3600)
    app.Visible = True
    names = sys.argv[1:] or list(VARIANTS)
    from runner import Runner
    runner = Runner()
    total = 0
    for name in names:
        t0 = time.time()
        problems, notes, doc, path = check_variant(app, runner, name)
        if doc is not None:
            try:
                doc.Close(SaveChanges=False)
            except Exception:
                pass
        total += len(problems)
        print(f"\n=== {name}: {'OK' if not problems else f'{len(problems)} PROBLEM(S)'}  ({time.time() - t0:.0f}s)")
        for n in notes:
            print("   ·", n)
        for p in problems:
            print("   ✗", p)
    print(f"\nTOTAL PROBLEMS: {total}")


if __name__ == "__main__":
    main()

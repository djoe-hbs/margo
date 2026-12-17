"""Hand-crafted test manuscripts with planted errors and expected outcomes.

    python tests/samples.py build            # writes ../test_runs/samples/*.docx
    python tests/samples.py offline          # runs every rule offline and checks the expectations
    python tests/samples.py live [name]      # same through real Word (accept-all), checks the saved text

Each sample: profile, paragraphs [(style, text)], and checks:
    expect   - substrings that must appear in the result text
    absent   - substrings that must NOT appear
    keep     - paragraph indexes whose text must come out unchanged (false-positive guard)
Inline markup in paragraph text: {i:..} italic, {sup:..}, {sub:..}.
Table: ("TABLE", [[cell, ...], ...])
Tracked change in input: {ins:..} / {del:..}
"""
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(os.path.join(HERE, "..", "test_runs", "samples"))
sys.path.insert(0, HERE)

STYLES = ["Text", "Chap title", "1 hd", "2 hd", "Refs", "Ref title", "Fig title", "T title", "T cell",
          "DispEq", "Code", "KWD txt", "Abs para"]

SAMPLES = {
    # ------------------------------------------------------------------ A: English chemistry chapter, errors planted
    "A_chem_en": dict(
        profile="default_US.yaml", subject=["chemistry"],
        paras=[
            ("Chap title", "ELECTROCHEMICAL TESTING OF BIOFILMS"),
            ("1 hd", "1.1 INTRODUCTION"),
            ("Text", "The non-conductive electrode was heated to 80◦C for 30 mins."),                 # 1
            ("Text", "We optimised the aluminium cell and the colour of the electrolyte changed."),        # 2
            ("Text", "A 32mA current flowed across the electrode-electrolyte interface."),                # 3
            ("Text", "The Michaelis-Menten model gave K{sub:m} values of 20-30 mM."),                     # 4
            ("Text", "Crystals of Na2SO4 10H2O and Ca++ ions were dissolved in water at 25 °C."),    # 5
            ("Text", "The sample was collected on June 2nd, 2026 and analysed later."),                   # 6
            ("Text", "10 samples were tested in the the cell."),                                          # 7
            ("Text", "The extent — as shown — is large and the range is 5 - 10 V."),           # 8
            ("Text", "Escherichia coli and Bacillus subtilis were grown in 1.5-M HCl solution."),        # 9
            ("Text", "The poly vinyl chloride membrane contained iron (II) chloride."),                  # 10
            ("Text", 'He said "this works" to the team.'),                                                # 11
            ("Text", "The cost is key. Three things matter: Cost, speed and reliability."),                               # 12
            ("Text", "Earlier work (1, 2) reported similar results, as did refs. (3-5)."),               # 13
            ("Text", "See the next chapter and page 192 for details."),                                  # 14
            ("Fig title", "Fig. 2.1. Schematic of the reactor"),                                          # 15
            ("Text", "The reactor is shown in Fig. 2.1 and in Figure 2.2a ."),                           # 16
            ("TABLE", [["TIME (hrs).", "TEMPERATURE"], ["2 hrs", "80 °C"]]),                         # 17
            ("Ref title", "References"),
            ("Refs", "1. J. A. Smith, B. Doe and K. Lee. Title of article. J. Electrochem. Soc. 2020, 12, 100-110. DOI: 10.1000/xyz"),
            ("Refs", "3. Green, J. A.; White, B. Semicolon list. Chem. Rev. 2018, 3, 1-9."),
            ("Refs", "2. Brown, C. Another paper. Nature 2019, 5, 1-5. in press"),
        ],
        expect=["nonconductive", "80 °C", "30 minutes", "optimized", "aluminum", "color of",
                "32 mA", "electrode–electrolyte", "Michaelis–Menten", "20–30",
                "2 June 2026", "Ten samples", "extent—as shown—is", "1.5 M HCl",
                "poly(vinyl chloride)", "iron(II)", "“this works”", "matter: cost",
                "[1,2]", "Figure 2.1", "https://doi.org/10.1000/xyz", "Introduction"],
        absent=["non-conductive", "◦", "mins", "optimised", "aluminium", "the the", "iron (II)",
                "poly vinyl", "Ca++", "DOI:", " and Lee", "INTRODUCTION", "J. Green, A."],
        keep=[],
        formats=[   # (paragraph index, substring, property, expected)
            (6, "2", "subscript", True), (6, "2+", "superscript", True),
            (10, "Escherichia coli", "italic", True), (10, "Bacillus subtilis", "italic", True),
        ],
    ),
    # ------------------------------------------------------------------ B: things that must NOT change
    "B_no_touch": dict(
        profile="default_US.yaml", subject=["chemistry"],
        paras=[
            ("Text", "The non-profit-making body studied cross-section data from a semi-infinite medium."),
            ("Text", "Re-entry and re-examine were kept, as was the non-Newtonian fluid."),
            ("Text", "Visit https://www.example.com/a-b/c-d?x=1-2 or https://doi.org/10.1016/j.cej.2020.01-02 for more."),
            ("Code", "for i in range(10):  print(i-1)   # non-trivial  80C  2nd"),
            ("Text", "The pH of the 0.5 M NaOH solution was 13.2 and the e.g., rate was 5 mL min−1."),
            ("Text", "Cobalt (Co) and carbon (C) and sodium (Na) are elements; CO is carbon monoxide."),
            ("Text", "In Figure 3.1 the energy-efficient process is compared (see Table 2.3)."),
            ("Text", "It was a well-known, state-of-the-art, in situ measurement at 25 °C."),
        ],
        expect=[], absent=[], keep=[0, 1, 2, 3, 4, 5, 6, 7], formats=[],
    ),
    # ------------------------------------------------------------------ C: German
    "C_german": dict(
        profile="default_DE.yaml", subject=[],
        paras=[
            ("Chap title", "Elektrochemische Verfahren"),
            ("Text", 'Der Autor schrieb: "Das ist wichtig" und z.B. auch d.h. mehr.'),
            ("Text", "In den 1980'er Jahren stieg der Anteil auf 5 % bei 3,5 m."),
            ("Fig title", "Figure 2.1 Aufbau des Reaktors"),
            ("Text", "Siehe Fig. 2.1 und Table 3.2 sowie die DIN 1055-100 Norm."),
        ],
        expect=["„", "z. B.", "d. h.", "1980er-Jahren", "Abb."],
        absent=['"Das', "1980'er"],
        keep=[], formats=[],
    ),
    # ------------------------------------------------------------------ D: robustness (tracked changes, empties, odd text)
    "D_edge": dict(
        profile="default_US.yaml", subject=[],
        paras=[
            ("Text", ""),
            ("Text", "   "),
            ("Text", "Already {del:non-}{ins:co-}conductive and tracked, optimised afterwards."),
            ("Text", "Emoji \U0001f600 and math \U0001d465 surrogates with non-linear behaviour."),
            ("Text", "Tabs\tand  double  spaces , before punctuation ."),
            ("Text", "x" * 6000 + " non-linear " + "y" * 6000),
            ("Text", "Ends with a number 5"),
        ],
        expect=["nonlinear behavior", "optimized", "double spaces, before punctuation."],
        absent=["non-linear behaviour"], keep=[], formats=[],
    ),
}


# ---------------------------------------------------------------------------------------------- docx writer
def _runs(text):
    """Inline markup -> run XML."""
    out = []
    for part in re.split(r"(\{(?:i|sup|sub|ins|del):[^}]*\})", text):
        if not part:
            continue
        m = re.fullmatch(r"\{(i|sup|sub|ins|del):([^}]*)\}", part)
        kind, t = (m.group(1), m.group(2)) if m else (None, part)
        rpr = {"i": "<w:i/>", "sup": '<w:vertAlign w:val="superscript"/>', "sub": '<w:vertAlign w:val="subscript"/>'}.get(kind, "")
        rpr = f"<w:rPr>{rpr}</w:rPr>" if rpr else ""
        if kind == "del":
            out.append(f'<w:del w:id="1" w:author="Tagger" w:date="2026-01-01T00:00:00Z"><w:r><w:delText xml:space="preserve">{escape(t)}</w:delText></w:r></w:del>')
        else:
            r = f'<w:r>{rpr}<w:t xml:space="preserve">{escape(t)}</w:t></w:r>'
            out.append(f'<w:ins w:id="2" w:author="Tagger" w:date="2026-01-01T00:00:00Z">{r}</w:ins>' if kind == "ins" else r)
    return "".join(out)


def _para(style, text):
    return f'<w:p><w:pPr><w:pStyle w:val="{style.replace(" ", "")}"/></w:pPr>{_runs(text)}</w:p>'


def build_docx(path, paras):
    body = []
    for style, content in paras:
        if style == "TABLE":
            rows = "".join("<w:tr>" + "".join(f"<w:tc><w:tcPr><w:tcW w:w=\"2400\" w:type=\"dxa\"/></w:tcPr>{_para('T cell', c)}</w:tc>" for c in row) + "</w:tr>"
                           for row in content)
            body.append(f'<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr>{rows}</w:tbl>')
        else:
            body.append(_para(style, content))
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>{"".join(body)}<w:sectPr/></w:body></w:document>'
    styles = "".join(f'<w:style w:type="paragraph" w:styleId="{s.replace(" ", "")}"><w:name w:val="{s}"/><w:basedOn w:val="Normal"/></w:style>' for s in STYLES)
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {ns}>'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/><w:sz w:val="24"/></w:rPr></w:rPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>' + styles + "</w:styles>")
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    drels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/_rels/document.xml.rels", drels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)


def build_all():
    paths = {}
    for name, s in SAMPLES.items():
        p = os.path.join(OUT, name + ".docx")
        build_docx(p, s["paras"])
        paths[name] = p
    return paths


# ---------------------------------------------------------------------------------------------- checks
def _expected_input_texts(sample):
    """Visible (final-view) text of each non-table paragraph / table cell in order."""
    out = []
    for style, content in sample["paras"]:
        rows = content if style == "TABLE" else [[content]]
        for row in rows:
            for c in row:
                t = re.sub(r"\{del:[^}]*\}", "", c)
                t = re.sub(r"\{(?:i|sup|sub|ins):([^}]*)\}", r"\1", t)
                out.append(t)
    return out


def check(name, sample, texts, fmt_lookup=None):
    """Return (failures, notes). texts = final text of each paragraph in order."""
    full = "\n".join(texts)
    fails = []
    for e in sample["expect"]:
        if e not in full:
            fails.append(f"missing expected: {e!r}")
    for a in sample["absent"]:
        if a in full:
            fails.append(f"still present: {a!r}")
    inputs = _expected_input_texts(sample)
    flat_index = 0
    idx_map = []
    for style, content in sample["paras"]:
        n = sum(len(r) for r in content) if style == "TABLE" else 1
        idx_map.append((flat_index, n))
        flat_index += n
    for pi in sample["keep"]:
        start, _ = idx_map[pi]
        if start < len(texts) and texts[start] != inputs[start]:
            fails.append(f"changed but should not have: {inputs[start]!r} -> {texts[start]!r}")
    if fmt_lookup:
        for pi, sub, prop, want in sample["formats"]:
            start, _ = idx_map[pi]
            got = fmt_lookup(start, texts[start], sub, prop)
            if got != want:
                fails.append(f"format {prop} of {sub!r} in para {pi}: got {got}, want {want}")
    return fails


def run_offline():
    from core import Ctx  # noqa: F401
    from docx_snapshot import OfflineDoc
    from engine import load_profile, load_rules
    from simulate import run_all
    paths = build_all()
    rules = load_rules()
    total = 0
    for name, sample in SAMPLES.items():
        doc = OfflineDoc(paths[name])
        prof = load_profile(os.path.join(HERE, "profiles", sample["profile"]))
        if sample.get("subject"):
            prof["subject"] = sample["subject"]
        applied, queries = run_all(doc, prof, rules)
        texts = [p.text for p in doc.snap.paras]

        def fmt(i, text, sub, prop):
            k = text.find(sub)
            if k < 0:
                return None
            return all(doc.font(i, k + j, k + j + 1).get(prop) for j in range(len(sub)))
        fails = check(name, sample, texts, fmt)
        total += len(fails)
        print(f"\n== {name}: {sum(applied.values())} edits, {len(queries)} queries, {len(fails)} failures")
        for f in fails:
            print("   FAIL", f)
        if "-v" in sys.argv:
            for i, t in enumerate(texts):
                print(f"   [{i}] {t[:140]}")
            for q in queries:
                print("   Q", q[0], "|", (q[3] or "")[:90])
    print("\nTOTAL FAILURES:", total)
    return total


def run_live(only=None):
    import shutil
    import time
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    paths = build_all()
    from runner import Runner
    app = win32com.client.Dispatch("Word.Application") if False else None
    try:
        app = win32com.client.GetActiveObject("Word.Application")
    except Exception:
        app = win32com.client.Dispatch("Word.Application")
    app.Visible = True
    total = 0
    for name, sample in SAMPLES.items():
        if only and name != only:
            continue
        work = os.path.join(OUT, f"{name}_live.docx")
        shutil.copy2(paths[name], work)
        doc = app.Documents.Open(work)
        doc.Activate()
        time.sleep(2)
        r = Runner()
        r.set_profile(sample["profile"])
        if sample.get("subject"):
            r.profile["subject"] = sample["subject"]
        ids = [x.id for x in r.rules if x.default_on and x.applicable(r.profile)[0]]
        t0 = time.time()
        r.submit({"type": "attach", "doc": doc.FullName})
        r.submit({"type": "run", "rules": ids, "options": {"accept_all": True, "skip_queries": False}, "author": "Margo"})
        time.sleep(0.5)
        while True:
            s = r.state()
            if not s.get("busy") and time.time() - t0 > 2:
                break
            time.sleep(0.5)
            if time.time() - t0 > 600:
                print("TIMEOUT")
                break
        err = s.get("error")
        # final visible text: accept all revisions on a scratch copy of the text via range with final view
        doc.ActiveWindow.View.RevisionsFilter.Markup = 0
        doc.ActiveWindow.View.RevisionsFilter.View = 0
        paras, texts = [], []
        for p in doc.Paragraphs:
            t = p.Range.Text
            if t == "\r\x07":          # end-of-row marker
                continue
            paras.append(p)
            texts.append(t.rstrip("\r\x07").replace("\x07", "").rstrip("\r"))
        # tables: Word returns each cell paragraph separately -- same order as the generator
        def fmt(i, text, sub, prop):
            if sub not in text:
                return None
            sr = paras[i].Range              # Find skips tracked-deleted text, so offsets stay right
            f = sr.Find
            f.ClearFormatting()
            f.MatchCase = True
            if not f.Execute(FindText=sub, Forward=True, Wrap=0):
                return None
            return {"subscript": sr.Font.Subscript, "superscript": sr.Font.Superscript, "italic": sr.Font.Italic}[prop] == -1
        fails = check(name, sample, texts, fmt)
        nrev = ncom = -1
        try:
            ncom = doc.Comments.Count
        except Exception:
            pass
        print(f"\n== LIVE {name}: {time.time() - t0:.0f}s, {nrev} revisions, {ncom} comments, error={err}, {len(fails)} failures")
        for f in fails:
            print("   FAIL", f)
        total += len(fails)
        doc.Save()
        doc.Close(SaveChanges=True)
    print("\nTOTAL LIVE FAILURES:", total)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "offline"
    if cmd == "build":
        for n, p in build_all().items():
            print(n, p)
    elif cmd == "offline":
        sys.exit(1 if run_offline() else 0)
    elif cmd == "live":
        run_live(sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else None)

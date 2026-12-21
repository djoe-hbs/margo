"""Validation report: reading tracked changes, judging them, writing the workbook. All text here is invented."""
import os
import sys
import zipfile
from collections import Counter

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import HERE, Lexicons, load_profile, load_rules  # noqa: E402
from revisions import authors, from_revisions, from_two_files, load_parts, parts_from_flat  # noqa: E402
from validate import Rulebook, Validator  # noqa: E402
from word_bridge import find_paragraph, norm_text  # noqa: E402

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
RULES, LEX, BOOK = load_rules(), Lexicons(os.path.join(HERE, "lexicons")), Rulebook()
PROFILE = load_profile(os.path.join(HERE, "profiles", sorted(
    f for f in os.listdir(os.path.join(HERE, "profiles")) if f.endswith(".yaml"))[0]))
PROFILE.update(language="en", spelling="US")


def run(t, fmt="", tag="t"):
    t = t.replace("&", "&amp;").replace("<", "&lt;")
    return f'<w:r><w:rPr>{fmt}</w:rPr><w:{tag} xml:space="preserve">{t}</w:{tag}></w:r>'


def ins(t, who="Ed"):
    return f'<w:ins w:id="1" w:author="{who}">{run(t)}</w:ins>'


def dele(t, who="Ed"):
    return f'<w:del w:id="2" w:author="{who}">{run(t, tag="delText")}</w:del>'


def para(*runs, style="Text"):
    body = "".join(r if r.startswith("<") else run(r) for r in runs)
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{body}</w:p>'


def docx(tmp_path, *paras, name="a.docx"):
    p = str(tmp_path / name)
    styles = "".join(f'<w:style w:type="paragraph" w:styleId="{s}"><w:name w:val="{n}"/></w:style>'
                     for s, n in (("Text", "Text"), ("H1", "1 hd"), ("Refs", "Refs"), ("Abstract", "Abstract")))
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", f'<w:document {W}><w:body>{"".join(paras)}</w:body></w:document>')
        z.writestr("word/styles.xml", f'<w:styles {W}>{styles}</w:styles>')
    return p


def check(tmp_path, *paras, who=("Ed",)):
    v = Validator(from_revisions(load_parts(docx(tmp_path, *paras)), who), PROFILE, RULES, LEX, BOOK)
    out = v.run()
    assert not v.errors
    return out


def status(found, item):
    return [f.status for f in found if f.item == item]


# ---------------------------------------------------------------- reading
def test_both_sides_and_authors(tmp_path):
    parts = load_parts(docx(tmp_path, para("The ", dele("cat"), ins("dog"), " sat", ins(" down", "Other"), ".")))
    assert authors(parts) == [("Ed", 2), ("Other", 1)]
    d = from_revisions(parts, ["Ed"])
    # somebody else's change counts as already there
    assert (d.snaps[0].paras[0].text, d.snaps[1].paras[0].text) == ("The cat sat down.", "The dog sat down.")


def test_two_files_give_the_same_text(tmp_path):
    a = load_parts(docx(tmp_path, para("The colour is red."), para("Second."), name="a.docx"))
    b = load_parts(docx(tmp_path, para("The color is red."), para("New one."), para("Second."), name="b.docx"))
    d = from_two_files(a, b)
    assert [p.text for p in d.snaps[0].paras if p.text] == ["The colour is red.", "Second."]
    assert [p.text for p in d.snaps[1].paras if p.text] == ["The color is red.", "New one.", "Second."]


def test_flat_xml_like_word_returns_it(tmp_path):
    with zipfile.ZipFile(docx(tmp_path, para("Hello ", ins("there"), "."))) as z:
        doc = z.read("word/document.xml").decode()
    ns = "http://schemas.microsoft.com/office/2006/xmlPackage"
    flat = f'<pkg:package xmlns:pkg="{ns}"><pkg:part pkg:name="/word/document.xml"><pkg:xmlData>{doc}</pkg:xmlData></pkg:part></pkg:package>'
    assert from_revisions(parts_from_flat(flat), ["Ed"]).snaps[1].paras[0].text == "Hello there."


# ---------------------------------------------------------------- judging
def test_correct_edit(tmp_path):
    assert status(check(tmp_path, para("The ", dele("colour"), ins("color"), " of the sample was stable.")), "Spelling") == ["Fixed"]


def test_missed_error_shows_the_fix(tmp_path):
    f = [f for f in check(tmp_path, para("The colour of the sample was stable.")) if f.item == "Spelling"]
    assert [x.status for x in f] == ["Missed"]
    assert "colour" in f[0].text("before") and "color " in f[0].text("after")


@pytest.mark.parametrize("bad", ["colorr", "colorq", "color,,"])
def test_damaged_edit_is_never_correct(tmp_path, bad):
    found = check(tmp_path, para("The ", dele("colour"), ins(bad), " of the sample was stable."))
    assert found and "Fixed" not in [f.status for f in found]


def test_damage_next_to_a_good_edit_is_reported(tmp_path):
    found = check(tmp_path, para("The ", dele("colour of the sampel"), ins("color of the samplee"), " was stable."))
    assert "Query Pending" in [f.status for f in found]


def test_edit_without_a_rule_goes_to_review(tmp_path):
    found = check(tmp_path, para("The sample was ", dele("big"), ins("large"), "."))
    assert [f.status for f in found] == ["Query Pending"] and found[0].reason


def test_clean_text_gives_no_findings(tmp_path):
    assert check(tmp_path, para("The color of the sample was stable for 5\u2009hours.")) == []


def test_bold_callout_listed_once(tmp_path):
    b = "<w:b/>"
    f = check(tmp_path, para("The cell is shown in ", run("Fig. 2.4", b), " and works well."))
    assert len([x for x in f if x.item == "Bold"]) == 1


def test_bold_volume_in_reference(tmp_path):
    f = check(tmp_path, para("1 A. Baker, ", run("J. Test. Sci.", "<w:i/>"), ", 2020, ", run("12", "<w:b/>"), ", 3\u20139.", style="Refs"))
    assert status(f, "Journal name in reference") == ["Missed"]


def test_hours_are_one_finding(tmp_path):          # "5 h" was also offered as "five h"
    assert [f.item for f in check(tmp_path, para("The cell was stable for 5\u2009h."))] == ["Time in text"]


# ---------------------------------------------------------------- rules fixed while the report was built
@pytest.mark.parametrize("text", [
    "Baker et al. [7] reported a stable cell.", "It was opened on 2 October 2007 in Paris.",
    "The rate was high (5\u2009mmol\u2009h\u22121 at most)."])
def test_rules_leave_good_text_alone(tmp_path, text):
    assert not [f for f in check(tmp_path, para(text)) if f.status in ("Missed", "Wrong Change")]


# ---------------------------------------------------------------- abbreviations: full form once
def abbr_hits(tmp_path, *paras):
    from core import Ctx
    from engine import scan_rule
    rule = next(r for r in RULES if r.id == "ABBR-once")
    d = from_revisions(load_parts(docx(tmp_path, *paras)), [])
    return [(h.para + 1, h.old, h.new) for h in scan_rule(rule, Ctx(d.snaps[1], PROFILE, LEX))]


@pytest.mark.parametrize("texts, want", [
    (["Chemical oxygen demand (COD) was high.", "Later, the COD fell."], []),
    (["Chemical oxygen demand (COD) was high.", "Later, the chemical oxygen demand (COD) fell."],
     [(2, "chemical oxygen demand (COD)", "COD")]),
    (["Chemical oxygen demand (COD) was high.", "Later, the chemical oxygen demand fell."],
     [(2, "chemical oxygen demand", "COD")]),
    (["The COD was high.", "Chemical oxygen demand (COD) fell."],
     [(1, "COD", "chemical oxygen demand (COD)"), (2, "Chemical oxygen demand (COD)", "COD")]),
    (["Chemical oxygen demands (CODs) differ.", "All chemical oxygen demands were low."],
     [(2, "chemical oxygen demands", "CODs")]),
    (["Chemical oxygen demand (COD) was high.", "A higher chemical oxygen demand COD helps."],
     [(2, "chemical oxygen demand COD", "COD")]),
    (["Rapid thermal annealing is old.", "Later, rapid thermal annealing (RTA) is cheap.", "RTA works."],
     [(1, "Rapid thermal annealing", "Rapid thermal annealing (RTA)"), (2, "rapid thermal annealing (RTA)", "RTA")]),
    (["Rapid thermal annealing is old.", "Rapid thermal annealing works."], []),
    (["Electro-oxidation (EO) is used.", "Then electro-oxidation (EO) removes it."], [(2, "electro-oxidation (EO)", "EO")]),
    (["The Reduction of Oxygen Reaction (ROR) is slow.", "The reduction of oxygen reaction was measured."],
     [(2, "reduction of oxygen reaction", "ROR")]),
])
def test_abbreviation_full_form_once(tmp_path, texts, want):
    assert abbr_hits(tmp_path, *[para(t) for t in texts]) == want


def test_abbreviation_parts_counted_apart(tmp_path):
    abstract = para("Chemical oxygen demand (COD) is reviewed.", style="Abstract")
    assert abbr_hits(tmp_path, abstract, para("A high COD limits discharge."),
                     para("Chemical oxygen demand (COD) is measured."), para("2.1 Chemical Oxygen Demand", style="H1")) == [
        (2, "COD", "chemical oxygen demand (COD)"), (3, "Chemical oxygen demand (COD)", "COD")]


def test_abbreviation_missed_in_report(tmp_path):
    f = check(tmp_path, para("Chemical oxygen demand (COD) was high."), para("Later, the chemical oxygen demand fell."),
              para("Chemical oxygen demand values vary."))
    assert [(x.para, x.status) for x in f if x.item == "Abbreviation"] == [(2, "Missed"), (3, "Query Pending")]


# ---------------------------------------------------------------- Show in Word
def test_find_paragraph_by_content():
    after = ["Intro", "Li", "Li", "Colorwasstable"]
    every = ["Intro", "Li", "Li", "Colourcolorwasstable"]
    before = ["Intro", "Li", "Li", "Colourwasstable"]
    v = (after, every, before)
    word = ["Intro", "", "Li", "", "Li", "", "Colourcolorwasstable"]
    assert [find_paragraph(word, n, v) for n in range(4)] == [0, 2, 4, 6]
    assert find_paragraph(["Other"], 3, v) is None
    assert norm_text("\U0001d456 = 2.\r\x07") == "i2"


# ---------------------------------------------------------------- workbook
def test_report_workbook(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    pytest.importorskip("PIL")
    from report_xlsx import free_name, write_report
    found = check(tmp_path, para("The ", dele("colour"), ins("color"), " was stable."), para("The colour was stable."),
                  para("See ", run("Fig. 2.4", "<w:b/>"), " =1+1 for the cell."))
    path = write_report(free_name(str(tmp_path), "r"), found, BOOK.tabs, {"document": "x.docx"})
    with pytest.raises(FileExistsError):
        write_report(path, found, BOOK.tabs, {"document": "x.docx"})
    assert free_name(str(tmp_path), "r") != path
    wb = openpyxl.load_workbook(path, rich_text=True)
    rows = Counter()
    for t in BOOK.tabs:
        if t["tab"] in wb.sheetnames:
            ws = wb[t["tab"]]
            assert [c.value for c in ws[2]][:7] == ["Item", "What to do", "Before", "After", "Track changes", "Status", "Paragraph"]
            for r in ws.iter_rows(min_row=3):
                if r[5].value:
                    rows[r[5].value] += 1
    assert rows == Counter(f.status for f in found)
    with zipfile.ZipFile(path) as z:                      # Excel refuses a formatted run that holds only spaces
        for n in z.namelist():
            if n.startswith("xl/worksheets/sheet"):
                assert "<t xml:space=\"preserve\"> </t></r>" not in z.read(n).decode("utf-8")

"""Unit tests on the ACT guideline examples (no Word needed):  python -m pytest tests -q"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import pytest  # noqa: E402

from core import Ctx, Para, Snapshot, apply_hits_to_text  # noqa: E402
from engine import Lexicons, load_profile, load_rules, scan_rule  # noqa: E402

RULES = {r.id: r for r in load_rules()}
PROFILE = load_profile(os.path.join(HERE, "profiles", "26-2499_Saji.yaml"))
LEX = Lexicons(os.path.join(HERE, "lexicons"))


def run(rule_id, text, role="text", style="Text", profile=None, fmt=None):
    snap = Snapshot([Para(idx=0, text=text, style=style, role=role)])
    font = (lambda p, s, e: fmt) if fmt is not None else None
    ctx = Ctx(snap, profile or PROFILE, LEX, font=font)
    hits = [h for h in scan_rule(RULES[rule_id], ctx) if h.is_edit]
    return apply_hits_to_text(text, hits)


@pytest.mark.parametrize("rid,src,exp", [
    ("0.4", "We optimise the aluminium behaviour.", "We optimize the aluminum behavior."),
    ("3.2", "a non-linear model", "a nonlinear model"),
    ("3.2", "semi-infinite plate", "semi-infinite plate"),
    ("3.13", "Michaelis-Menten kinetics", "Michaelis–Menten kinetics"),
    ("3.12", "at the electrode-electrolyte interface", "at the electrode–electrolyte interface"),
    ("2.17-range", "between 20-30 samples", "between 20–30 samples"),
    ("2.32", "on 02.06.2026", "on 2 June 2026"),
    ("2.32", "on June 2nd, 2026", "on 2 June 2026"),
    ("SI-space", "at 32mA for", "at 32 mA for"),
    ("SI-degC", "heated to 80◦C", "heated to 80 °C"),
    ("SI-times", "an 8x8 grid", "an 8 × 8 grid"),
    ("TIME-text", "for 240 min at", "for 240 minutes at"),
    ("14.4.1-dot", "KAl(SO4)2 12H2O was used", "KAl(SO4)2·12H2O was used"),
    ("14.4.1-ox", "iron (II) chloride", "iron(II) chloride"),
    ("14.4.7a", "a 1.5-M HCl solution", "a 1.5 M HCl solution"),
    ("14.4.9b", "the △H of reaction", "the ΔH of reaction"),
    ("1.27-latin", "metals (e.g. Ni) and Wang and et al. showed", "metals (e.g., Ni) and Wang et al. showed"),
    ("8-callout", "as shown in Fig. 2.4,", "as shown in Figure 2.4,"),
    ("14.2-callout", "using Equation 2.3", "using Eq. (2.3)"),
    ("15.2.9f", "see http://www.wiley.com for", "see www.wiley.com for"),
])
def test_examples(rid, src, exp):
    assert run(rid, src) == exp


def test_heading_case():
    assert run("7-case", "2.1 INTRODUCTION TO THE METHODS", role="heading", style="1 hd") == \
        "2.1 Introduction to the Methods"


def test_reference_and_last_author():
    src = "5 O. Şahiner, O. T. Can and M. Solak, Can. J. Chem. Eng., 2026, 104, 4435–4452."
    assert run("15-and", src, role="reference", style="Refs") == \
        "5 O. Şahiner, O. T. Can, M. Solak, Can. J. Chem. Eng., 2026, 104, 4435–4452."


def test_doi():
    src = "1 A. B. Smith, Green Chem., 2020, 22, 1–9. DOI: 10.1039/abc123"
    assert "https://doi.org/10.1039/abc123" in run("15-doi", src, role="reference", style="Refs")


def test_citation_brackets():
    assert run("CIT-format", "as reported (1, 2).") == "as reported [1,2]."


@pytest.mark.parametrize("text, sup, exp", [
    ("used for metal recovery.9 Two methods", "9", "used for metal recovery [9]. Two methods"),
    ("in dilute solutions are,41 for example", "41", "in dilute solutions are [41], for example"),
    ("as shown by the model.10,20,21,22,23 The", "10,20,21,22,23", "as shown by the model [10,20–23]. The"),
    ("the first study3 showed", "3", "the first study [3] showed"),
])
def test_superscript_citation_before_the_period(text, sup, exp):
    s = text.index(sup)
    snap = Snapshot([Para(idx=0, text=text, style="Text", role="text")])
    ctx = Ctx(snap, PROFILE, LEX, formatted=lambda prop: [(0, s, s + len(sup), {})] if prop == "superscript" else [])
    hits = [h for h in scan_rule(RULES["CIT-format"], ctx) if h.is_edit]
    assert apply_hits_to_text(text, hits) == exp


def test_prefix_closed_in_title_case_heading():
    assert run("3.2", "3.4 Drying Methods (Non-Thermal)", role="heading", style="1 hd") == \
        "3.4 Drying Methods (Nonthermal)"
    assert run("3.2", "2.1 Anti-Inflammatory Agents", role="heading", style="1 hd") == "2.1 Anti-Inflammatory Agents"


@pytest.mark.parametrize("src, exp", [
    ("Removal was 64%-100% in all runs.", "Removal was 64–100% in all runs."),
    ("Removal was 64% - 100% in all runs.", "Removal was 64–100% in all runs."),
    ("Removal was 64%—100% in all runs.", "Removal was 64–100% in all runs."),
    ("Removal was 64.5%–99.5% in all runs.", "Removal was 64.5–99.5% in all runs."),
    ("Yields of 10%-20% and 30%-40% were found.", "Yields of 10–20% and 30–40% were found."),
    ("The temperature was 20\u2009°C-45\u2009°C here.", "The temperature was 20–45\u2009°C here."),
    ("The change was −5%-10% here.", "The change was −5%-10% here."),
    ("Removal rose from 64% to 100% here.", "Removal rose from 64% to 100% here."),
])
def test_percent_range_unit_once(src, exp):
    assert run("SS-range-unit", src) == exp


@pytest.mark.parametrize("src, exp", [
    ("Removal was 64 percent after 2 hours.", "Removal was 64% after 2 hours."),
    ("Removal was 75 per cent after 2 hours.", "Removal was 75% after 2 hours."),
    ("A 10-percent rise and 12.5\u00a0percent fall.", "A 10% rise and 12.5% fall."),
    ("Removal fell by 30 Percent overall.", "Removal fell by 30% overall."),
    ("The 30 % share and the percentage, the 90th percentile.", "The 30% share and the percentage, the 90th percentile."),
    ("The percent removal was high.", "The percent removal was high."),
    ("Ten percent of the samples failed.", "Ten percent of the samples failed."),
])
def test_percent_symbol_after_a_number(src, exp):
    assert run("SI-percent", src) == exp


def test_percent_words_in_a_range_give_the_symbol_once():
    text = run("SI-percent", "Removal was 64 percent-100 percent in all runs.")
    assert run("SS-range-unit", text) == "Removal was 64–100% in all runs."


@pytest.mark.parametrize("rid, src, exp", [
    ("SI-mol", "a yield of 4 moles of product per mole of feed", "a yield of 4 mol of product per mole of feed"),
    ("SI-mol", "with 2.5 mmoles of acid", "with 2.5 mmol of acid"),
    ("SS-slash", "Steel / glass", "Steel/glass"),
    ("SS-slash", "see https://example.org/a / b", "see https://example.org/a / b"),
    ("SS-headnum", "12.1. Introduction", "12.1 Introduction"),
])
def test_small_style_sheet_rules(rid, src, exp):
    role = "heading" if rid == "SS-headnum" else "text"
    assert run(rid, src, role=role, style="1 hd" if role == "heading" else "Text") == exp


def test_run_in_list_item_lower_case():
    text = "Steps are (i) washing, (ii) grinding, and (iii) Drying. Later (i) Washing starts."
    assert run("SS-listcase", text) == \
        "Steps are (i) washing, (ii) grinding, and (iii) drying. Later (i) Washing starts."


def test_superscript_hyphen_is_a_minus():
    text = "O2 + 4H+ + 4e- → 2H2O"
    k = text.index("e-") + 1
    snap = Snapshot([Para(idx=0, text=text, style="Text", role="text")])
    ctx = Ctx(snap, PROFILE, LEX, formatted=lambda prop: [(0, k, k + 1, {})] if prop == "superscript" else [])
    hits = [h for h in scan_rule(RULES["SI-minus"], ctx) if h.is_edit]
    assert apply_hits_to_text(text, hits) == "O2 + 4H+ + 4e− → 2H2O"


def table_snap(cells):
    return Snapshot([Para(idx=0, text="The water source and the operating conditions matter; Germany leads.",
                          style="Text", role="text")] +
                    [Para(idx=i + 1, text=t, style="T body", role="table_cell", in_table=True, table=(1, r, 1))
                     for i, (r, t) in enumerate(cells)])


def test_table_heading_keeps_capital_in_parentheses():
    snap = table_snap([(1, "Spray Drying (Conventional Method)"), (2, "Low Cost (Typical Plants)")])
    ctx = Ctx(snap, PROFILE, LEX)
    out = {h.para: [] for rid in ("SS-headcase", "SS-cellcase") for h in scan_rule(RULES[rid], ctx)}
    for rid in ("SS-headcase", "SS-cellcase"):
        for h in scan_rule(RULES[rid], ctx):
            out[h.para].append(h)
    got = {i: apply_hits_to_text(snap.paras[i].text, hs) for i, hs in out.items()}
    assert got == {1: "Spray drying (Conventional method)", 2: "Low cost (typical plants)"}


def test_table_text_sentence_case():
    snap = table_snap([(1, "Plant-Based H2 Storage"), (2, "Water Source"), (3, "Resistance to Corrosion"),
                       (4, "Plants in Germany"), (5, "Oxidised species ⇌ Reduced species")])
    ctx = Ctx(snap, PROFILE, LEX)
    got = {}
    for rid in ("SS-headcase", "SS-cellcase"):
        for h in scan_rule(RULES[rid], ctx):
            got.setdefault(h.para, []).append(h)
    out = {i: apply_hits_to_text(snap.paras[i].text, hs) for i, hs in got.items()}
    assert out == {1: "Plant-based H2 storage", 2: "Water source", 3: "Resistance to corrosion"}


# ---------------------------------------------------------------- endnotes that are the references
def endnote_ctx(text, offsets, notes_text, sup=()):
    from core import Note
    snap = Snapshot([Para(idx=0, text=text, style="Text", role="text"),
                     Para(idx=1, text="The last paragraph.", style="Text", role="text")],
                    notes=[Note("endnote", 0, o, n + 1, notes_text[n]) for n, o in enumerate(offsets)])
    return Ctx(snap, PROFILE, LEX, formatted=lambda prop: list(sup) if prop == "superscript" else [])


REFS = ["[] A. Baker, B. Clark, J. Test. Sci., 12, 2020, 3–9.", "B. Day, Test Rev., 4, 2019, 1–2.",
        "C. Evans, D. Ford, Test Lett., 7, 2021, 55.", "References[] E. Green, Test J., 2, 2018, 10."]


def test_endnote_marks_become_citations():
    text = "Hydrogen is clean.\x02 It is light.\x02,\x02,\x02 Yields vary.3,\x02 End."
    offs = [k for k, c in enumerate(text) if c == "\x02"]
    s3 = text.index("3,")
    ctx = endnote_ctx(text, offs, REFS + ["F. Hale, Test J., 3, 2017, 9."], sup=[(0, s3, s3 + 2, {})])
    hits = scan_rule(RULES["CIT-endnote"], ctx)
    assert apply_hits_to_text(text, hits) == "Hydrogen is clean [1]. It is light [2–4]. Yields vary [3,5]. End."


def test_endnotes_that_are_not_references_are_left_alone():
    text = "Hydrogen is clean.\x02 It is light.\x02"
    ctx = endnote_ctx(text, [17, 32], ["See Chapter 3 for details.", "This was measured twice."])
    assert scan_rule(RULES["CIT-endnote"], ctx) == [] and scan_rule(RULES["REF-endnotes"], ctx) == []


def test_reference_list_from_endnotes():
    text = "Hydrogen is clean.\x02 It is light.\x02 Yields vary.\x02 End.\x02"
    ctx = endnote_ctx(text, [k for k, c in enumerate(text) if c == "\x02"], REFS)
    (h,) = scan_rule(RULES["REF-endnotes"], ctx)
    assert h.para == 1 and h.is_edit and h.append == [
        ("Ref title", "References"), ("Refs", "1 A. Baker, B. Clark, J. Test. Sci., 12, 2020, 3–9."),
        ("Refs", "2 B. Day, Test Rev., 4, 2019, 1–2."), ("Refs", "3 C. Evans, D. Ford, Test Lett., 7, 2021, 55."),
        ("Refs", "4 E. Green, Test J., 2, 2018, 10.")]


def test_endnote_text_from_word_is_cleaned():
    from rules.refs import clean_note
    assert clean_note("eferences\r\r[\x02] F. Smith, A. Jones, Test J., 1, 2020, 2.") == "F. Smith, A. Jones, Test J., 1, 2020, 2."
    assert clean_note("\x02] R. Hale, Test J., 1, 2020, 2.") == "R. Hale, Test J., 1, 2020, 2."


def test_docx_reader_finds_endnotes(tmp_path):
    import zipfile
    from docx_snapshot import read_docx
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    ref = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:endnoteReference w:id="{}"/></w:r>'
    doc = (f'<w:document {W}><w:body><w:p><w:r><w:t>Clean.</w:t></w:r>{ref.format(1)}<w:r><w:t xml:space="preserve"> Light.'
           f'</w:t></w:r>{ref.format(2)}</w:p></w:body></w:document>')
    notes = (f'<w:endnotes {W}><w:endnote w:id="0"><w:p><w:r><w:t>sep</w:t></w:r></w:p></w:endnote>'
             f'<w:endnote w:id="1"><w:p><w:r><w:endnoteRef/></w:r><w:r><w:t>A. Baker, Test J., 2020.</w:t></w:r></w:p></w:endnote>'
             f'<w:endnote w:id="2"><w:p><w:r><w:t>B. Day, Test J., 2021.</w:t></w:r></w:p></w:endnote></w:endnotes>')
    f = tmp_path / "n.docx"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("word/document.xml", doc)
        z.writestr("word/endnotes.xml", notes)
    snap, _ = read_docx(str(f))
    assert snap.paras[0].text == "Clean.\x02 Light.\x02"
    assert [(n.kind, n.para, n.offset, n.number, n.text) for n in snap.notes] == [
        ("endnote", 0, 6, 1, "A. Baker, Test J., 2020."), ("endnote", 0, 14, 2, "B. Day, Test J., 2021.")]


def test_german_rules_inactive_for_english_title():
    ok, _ = RULES["1.24a"].applicable(PROFILE)
    assert not ok


@pytest.mark.parametrize("src, exp", [
    ("The plant treats 2,010,000 litres a year.", "The plant treats 2.01 million litres a year."),
    ("The world population is 8,000,000,000 people.", "The world population is 8 billion people."),
    ("Eight billion people live on Earth.", "8 billion people live on Earth."),
    ("About twenty-five million were stored.", "About 25 million were stored."),
    ("Some two hundred and fifty million cells; two and a half billion euros.",
     "Some 250 million cells; 2.5 billion euros."),
    ("It rose from 2,000,000-3,000,000 units.", "It rose from 2–3 million units."),
    ("It held 2\u2009010\u2009000 cells.", "It held 2.01 million cells."),
    ("It held 2 345 678 cells, an exact count.", "It held 2 345 678 cells, an exact count."),
    ("Patent US 7123456 and grant No. 12,000,000.", "Patent US 7123456 and grant No. 12,000,000."),
    ("One in a million; a million thanks; millions of cells.", "One in a million; a million thanks; millions of cells."),
])
def test_large_numbers_with_million_or_billion(src, exp):
    assert run("SS-million", src) == exp


@pytest.mark.parametrize("rule_id", ["2.14", "2.15-spell"])
def test_numbers_with_million_or_billion_stay_numerals(rule_id):
    text = "8 billion people live here. The 2.01 million cells and 3 million tonnes stayed."
    assert run(rule_id, text) == text

"""Tests for the fixes from the reviewer feedback on c02 (26_2499_Feedback.docx), no Word needed."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import pytest  # noqa: E402

from core import FLAG, Ctx, Para, Snapshot, apply_hits_to_text, back_matter  # noqa: E402
from engine import Lexicons, load_profile, load_rules, scan_rule  # noqa: E402

RULES = {r.id: r for r in load_rules()}
PROFILE = load_profile(os.path.join(HERE, "profiles", "26-2499_Saji.yaml"))
LEX = Lexicons(os.path.join(HERE, "lexicons"))


def scan(rule_id, paras, equations=None):
    snap = Snapshot(paras)
    ctx = Ctx(snap, PROFILE, LEX, equations=(lambda: equations) if equations is not None else None)
    return list(scan_rule(RULES[rule_id], ctx))


def fix(rule_id, text, role="text"):
    hits = [h for h in scan(rule_id, [Para(0, text, role=role)]) if h.is_edit]
    return apply_hits_to_text(text, hits), hits


# ---------------------------------------------------------------- F1 author
def test_default_author_is_ce():
    from version import DEFAULT_AUTHOR
    from word_bridge import initials
    assert DEFAULT_AUTHOR == "CE"
    assert PROFILE.get("author") == "CE"
    assert initials("CE") == "CE" and initials("Gunasekaran V") == "GV"


# ---------------------------------------------------------------- F2 chemical equation spacing
@pytest.mark.parametrize("src,exp", [
    ("Li+(aq)+e− ⇌ Li(s)", "Li+(aq) + e− ⇌ Li(s)"),
    ("½O2 (g) + H2 O(l) + 2e−⇌ 2OH−(aq)", "½O2(g) + H2O(l) + 2e− ⇌ 2OH−(aq)"),
    ("Ca++ (aq)→Ca(s)", "Ca++(aq) → Ca(s)"),
])
def test_chem_equation_spacing(src, exp):
    out, _ = fix("14.4-eqsp", src, role="equation")
    assert out == exp


def test_chem_equation_spacing_leaves_prose():
    s = "The electrode was rinsed with water + ethanol before use and dried in air for an hour."
    assert fix("14.4-eqsp", s)[0] == s


# ---------------------------------------------------------------- F8 inclusive language: change + query
@pytest.mark.parametrize("src,exp", [
    ("the master of all signals", "the basis of all signals"),
    ("a master electrode was used", "a primary electrode was used"),
    ("added to a whitelist", "added to an allowlist"),
    ("the master equation holds", "the master equation holds"),
    ("a Master of Science degree", "a Master of Science degree"),
    ("the master's thesis", "the master's thesis"),
])
def test_inclusive(src, exp):
    out, hits = fix("0.7", src)
    assert out == exp
    for h in hits:
        assert h.mode == FLAG and h.query and h.query.startswith("AU:") and "inclusive" in h.query


# ---------------------------------------------------------------- F10/F11 no abbreviation queries in back matter
def test_abbrev_query_skips_acknowledgments():
    paras = [Para(0, "Introduction", role="heading", level=1),
             Para(1, "We used XPS here."),
             Para(2, "Acknowledgments", role="heading", level=1),
             Para(3, "Funded by the NSFC and the DST of India.")]
    assert back_matter(Snapshot(paras)) == {3}
    hits = scan("ABBR", paras)
    assert all(h.para != 3 for h in hits)


# ---------------------------------------------------------------- F15 et al. against the reference list
REFS = [Para(10, "References", role="ref_title"),
        Para(11, "28 Wang, N. and Zhou, Q. (2020). Title. J. Chem. 1: 1–2.", role="reference"),
        Para(12, "31 Paunovic, M. and Schlesinger, M. (2006). Fundamentals. Wiley.", role="reference"),
        Para(13, "42 Robinson, J. (2019). Title. J. Chem. 3: 4.", role="reference"),
        Para(14, "43 Liu, A., Liu, B., Liu, C., and Liu, D. (2018). Title. J. 5: 6.", role="reference")]


@pytest.mark.parametrize("src,exp", [
    ("As Wang and et al. reported [28], it works.", "As Wang and Zhou reported [28], it works."),
    ("Robinson et al. [42] showed this.", "Robinson [42] showed this."),
    ("Paunovic et al. [31] showed this.", "Paunovic and Schlesinger [31] showed this."),
    ("Liu et al. [43] showed this.", "Liu et al. [43] showed this."),
])
def test_et_al_author_count(src, exp):
    paras = [Para(0, src)] + REFS
    hits = [h for h in scan("CIT-etal", paras) if h.is_edit and h.para == 0]
    assert apply_hits_to_text(src, hits) == exp


def test_author_surnames_formats():
    from rules.refs import author_surnames
    assert author_surnames("1 N. Wang and Q. Zhou, J. Chem. 1 (2020) 1.") == ["Wang", "Zhou"]
    assert author_surnames("6 J. Robinson, J. Chem. Soc. 3 (2019) 4.") == ["Robinson"]
    assert author_surnames("8 A. Liu, B. Zhang, C. Chen, Title, Electrochim. Acta 1 (2019) 2.") == ["Liu", "Zhang", "Chen"]
    assert author_surnames("2 Smith, J. and Doe, A. (2020). Title.") == ["Smith", "Doe"]
    assert author_surnames("3 Liu, A., Zhang, B., Chen, C., and Wu, D. (2018). T.") == ["Liu", "Zhang", "Chen", "Wu"]
    assert author_surnames("4 Robinson, J. (2019). Title. J. Chem. 3: 4.") == ["Robinson"]


# ---------------------------------------------------------------- F9–F12 Gemini: unwanted queries filtered
@pytest.mark.parametrize("q,unwanted", [
    ("AU: Please add a reference for this statement.", True),
    ("AU: Please provide the expansion of NSFC.", True),
    ("AU: The date has been changed to 2 June 2026. Please check.", True),
    ("AU: Please check the spelling of Wadonga.", True),
    ("AU: Should “M” be “Mn” here?", False),
])
def test_unwanted_query_filter(q, unwanted):
    from rules.ai_assist import UNWANTED_QUERY
    assert bool(UNWANTED_QUERY.search(q)) == unwanted


def test_ai_checks_present():
    assert "AI-PARALLEL" in RULES and RULES["AI-PARALLEL"].default_on is False
    from rules import ai_assist
    assert ai_assist.CHECKS["AI-INCL"]["kind"] == "edit_query"


# ---------------------------------------------------------------- B2 busy Word
def test_busy_retry():
    import pywintypes
    from word_bridge import retry_busy
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise pywintypes.com_error(-2147418111, "Call was rejected by callee.", None, None)
        return "ok"
    assert retry_busy(flaky, delay=0.01) == "ok" and len(calls) == 3


# ---------------------------------------------------------------- F3–F7 equations (OMML)
def _leaf(disp, role="base", row=0, start=0):
    return {"role": role, "row": row, "start": start, "end": start + len(disp), "disp": disp}


def _eq(*leaves):
    for k, lf in enumerate(leaves):
        lf["start"], lf["end"] = 10 * k, 10 * k + len(lf["disp"])
    return [{"n": 1, "para": 0, "s": 0, "e": 5, "start": 0, "end": 99, "leaves": list(leaves)}]


def _it(s):
    """Math italic form of a plain ASCII word."""
    out = []
    for c in s:
        if c == "h":
            out.append("ℎ")
        elif "a" <= c <= "z":
            out.append(chr(0x1D44E + ord(c) - 97))
        elif "A" <= c <= "Z":
            out.append(chr(0x1D434 + ord(c) - 65))
        else:
            out.append(c)
    return "".join(out)


def eq_hits(rule_id, eqs):
    return scan(rule_id, [Para(0, "x" * 6, role="equation")], equations=eqs)


def test_eq_roman_words_and_formula_subscripts():
    hits = eq_hits("14.1-EQ", _eq(_leaf(_it("rate") + "="), _leaf(_it("i")), _leaf(_it("M")),
                                  _leaf(_it("MnO") + "2", role="sub"), _leaf(_it("a"), role="sub"),
                                  _leaf(_it("n"), role="sub")))
    got = {h.eq["label"]: h.eq for h in hits}
    assert set(got) == {"rate=", "MnO2", "a"}          # i, M (variables) and n (running index) stay italic
    assert got["rate="]["italic"][:4] == [False] * 4
    assert got["MnO2"]["italic"][:3] == [False] * 3


def test_eq_multiplication_dot():
    hits = eq_hits("14.1-EQ", _eq(_leaf(_it("I") + "." + _it("d")), _leaf("2.5")))
    assert [h.eq["new_label"] for h in hits] == ["I·d"]


def test_eq_greek():
    hits = eq_hits("14.1-EQ", _eq(_leaf("\U0001D702"), _leaf("\U0001D6E5")))   # italic η ok, italic Δ -> roman
    assert [h.eq["label"] for h in hits] == ["Δ"]


def test_eq_reaction_roman_and_balance_query():
    leaves = [_leaf(_it("M")), _leaf(_it("n")), _leaf(_it("n") + "+", role="sup"), _leaf("+" + _it("n")),
              _leaf(_it("e")), _leaf("−", role="sup"), _leaf("→" + _it("M"))]
    hits = eq_hits("14.1-EQ", _eq(*leaves))
    labels = {h.eq["label"]: h.eq["italic"] for h in hits}
    assert labels["M"] == [False] and labels["n"] == [False] and labels["e"] == [False]   # Mn and e roman
    assert "+n" not in labels                                                             # ne−: n stays italic
    q = eq_hits("14.4-EQBAL", _eq(*leaves))
    assert len(q) == 1 and "“M”" in q[0].query and "“Mn”" in q[0].query


def test_eq_balanced_reaction_no_query():
    leaves = [_leaf("Fe→Fe"), _leaf("3+", role="sup"), _leaf("+3e"), _leaf("−", role="sup")]
    assert eq_hits("14.4-EQBAL", _eq(*leaves)) == []


def test_eq_rules_do_nothing_offline():
    assert scan("14.1-EQ", [Para(0, "rate = i/nFA", role="equation")]) == []


# ---------------------------------------------------------------- Word options put back after a killed run
def test_recover_word_options(tmp_path, monkeypatch):
    import word_bridge as wb
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    class Opts:
        UseLocalUserInfo = True
        SmartCutPaste = False

    class App:
        Options = Opts()
        UserName, UserInitials = "Margo", "M"
    app = App()
    assert wb.recover_word_options(app) is None                       # nothing to do
    wb._save_restore_file({"local": False, "smart": True, "user": "Jane Doe", "initials": "JD"})
    wb._save_restore_file({"local": True, "smart": False, "user": "CE", "initials": "CE"})   # stale file kept
    assert wb.recover_word_options(app)["user"] == "Jane Doe"
    assert (app.Options.UseLocalUserInfo, app.Options.SmartCutPaste, app.UserName, app.UserInitials) == \
        (False, True, "Jane Doe", "JD")
    assert not os.path.exists(wb._restore_path())


# ---------------------------------------------------------------- digits in formulas are never spelled out
@pytest.mark.parametrize("src", [
    "where M\u2009MnO2 is the mass of the oxide",
    "where \U0001D440\U0001D440\U0001D45B\U0001D4422 is the mass",          # equation text (math italic)
    "where M\rMnO2\r is the mass",
    "the \ud835\udc422 value",                                           # lone surrogates from Word
])
def test_spell_out_skips_formulas(src):
    hits = [h for h in scan("2.15-spell", [Para(0, src)]) if h.is_edit]
    assert hits == []


def test_spell_out_still_works():
    assert fix("2.15-spell", "We tested 3 samples.")[0] == "We tested three samples."


# ---------------------------------------------------------------- brackets: part labels "(a)" are balanced
@pytest.mark.parametrize("src,n", [
    ("Sketch of (a) and (b) the stirred reactors in a row; (c) the tubular reactor.", 0),
    ("Steps: a) mix, b) heat and c) cool (see (i) and (ii)).", 0),
    ("Results for 1) Ni and 2) Co [10, (11)].", 0),
    ("The value (see Figure 2.1 was high.", 1),
    ("The value see Figure 2.1) was high.", 1),
    ("Data [ref 3 were used.", 1),
])
def test_brackets(src, n):
    hits = scan("14.2.8", [Para(0, src)])
    assert len(hits) == n, [h.query for h in hits]


# ---------------------------------------------------------------- context-aware number conversion
@pytest.mark.parametrize("src,exp", [
    # chemical formulas and equations: never spelled out
    ("Water (H₂O) and CO₂ were formed.", "Water (H₂O) and CO₂ were formed."),
    ("The reaction 2H₂ + O₂ → 2H₂O is exothermic.", "The reaction 2H₂ + O₂ → 2H₂O is exothermic."),
    ("The reaction 2 H2 + O2 → 2 H2O is exothermic.", "The reaction 2 H2 + O2 → 2 H2O is exothermic."),
    ("It forms 2 H2O molecules and 3 CO₂ molecules.", "It forms 2 H2O molecules and 3 CO₂ molecules."),
    ("We mixed 2 NaCl with 3 Fe(OH)3.", "We mixed 2 NaCl with 3 Fe(OH)3."),
    # ordinary counts: spelled out (capitalised at the start of a sentence)
    ("2 types of reactions were studied.", "Two types of reactions were studied."),
    ("There are 2 types of reactions.", "There are two types of reactions."),
    ("In 2 runs, 3 samples were tested.", "In two runs, three samples were tested."),
    # measurements: numerals stay
    ("We added 5 grams of sodium chloride.", "We added 5 grams of sodium chloride."),
    ("We added 5 g of sodium chloride.", "We added 5 g of sodium chloride."),
    ("The cell was run for 3 hours at 5 volts.", "The cell was run for 3 hours at 5 volts."),
    ("Add 2 mL of 3 M HCl and stir for 5 minutes.", "Add 2 mL of 3 M HCl and stir for 5 minutes."),
    ("It lost 4 percent of its mass in 6 weeks at 4 °C.", "It lost 4 percent of its mass in 6 weeks at 4 °C."),
    ("A 3-fold rise, 2 times higher, 5 wt% Ni.", "A 3-fold rise, 2 times higher, 5 wt% Ni."),
])
def test_spell_out_context(src, exp):
    assert fix("2.15-spell", src)[0] == exp


def test_sentence_start_measurement_is_queried_not_spelled():
    out, _ = fix("2.14", "5 grams of sodium chloride were dissolved.")
    assert out == "5 grams of sodium chloride were dissolved."
    hits = scan("2.14", [Para(0, "5 grams of sodium chloride were dissolved.")])
    assert hits and hits[0].query and "reword" in hits[0].query
    assert fix("2.14", "2 types of reactions were studied.")[0] == "Two types of reactions were studied."
    hits = scan("2.14", [Para(0, "2 H2O molecules form.")])
    assert not any(h.is_edit for h in hits) and hits[0].query


@pytest.mark.parametrize("src", [
    "The pH (adjusted with HClO4) to 3 yielded 90% COD removal.",
    "a length to width ratio of less than 2 so that the cells",
    "with n = 2 and a factor of 3 at least",
    "the pH raised from its starting value of 1.5 (i.e. after the addition of NaOH) to 4 gave a 70% yield",
])
def test_spell_out_skips_values(src):
    assert fix("2.15-spell", src)[0] == src


def test_sentence_start_ignores_abbreviations():
    s = "This was shown earlier [55]. Fig. 2.6 shows a schematic diagram."
    assert scan("2.14", [Para(0, s)]) == []
    assert fix("2.15-spell", "As in Fig. 3 above.")[0] == "As in Fig. 3 above."

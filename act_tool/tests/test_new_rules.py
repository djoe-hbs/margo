"""14.5.12 derived scientific words and 14-EQBREAK line breaks in equations (invented text, no Word)."""
import pytest
from test_feedback_fixes import LEX, PROFILE, RULES

from core import Ctx, Para, Snapshot, apply_hits_to_text
from engine import scan_rule
from rules.equations import next_break


def derived(text, italic=(), role="text", more=()):
    ps = [Para(0, text, role=role)] + [Para(n, t) for n, t in enumerate(more, 1)]
    spans = [(0, text.index(w), text.index(w) + len(w), {}) for w in italic]
    ctx = Ctx(Snapshot(ps), PROFILE, LEX, formatted=lambda prop: spans if prop == "italic" else [])
    hits = [h for h in scan_rule(RULES["14.5.12"], ctx) if h.para == 0]
    return apply_hits_to_text(text, hits), [text[h.fmt[0][0]:h.fmt[0][1]] for h in hits if h.fmt]


@pytest.mark.parametrize("src, exp", [
    ("Many Feline diseases are known.", "Many feline diseases are known."),
    ("The Libellulids and the Ostracods were counted.", "The libellulids and the ostracods were counted."),
    ("A Streptococcal infection was treated.", "A streptococcal infection was treated."),
    ("Most Cacti store water.", "Most cacti store water."),
    ("In Feline studies this is common.", "In feline studies this is common."),
    ("Cacti store water. Ostracods do not.", "Cacti store water. Ostracods do not."),          # sentence start
    ("(a) Feline cells", "(a) Feline cells"),
    ("The Feline Research Trust paid.", "The Feline Research Trust paid."),                     # names
    ("The American Feline society", "The American Feline society"),
    ("The genus Streptococcus and the family Cactaceae", "The genus Streptococcus and the family Cactaceae"),
    ("The order Primates and the class Ostracoda", "The order Primates and the class Ostracoda"),
    ("See https://a.example/Feline now", "See https://a.example/Feline now"),
    ("The non-Feline group", "The non-Feline group"),
])
def test_derived_words_are_lower_case(src, exp):
    assert derived(src)[0] == exp


def test_derived_words_are_roman():
    assert derived("A Streptococcal infection was seen.", ["Streptococcal"]) == ("A streptococcal infection was seen.", ["Streptococcal"])
    assert derived("A streptococcal infection was seen.", ["streptococcal infection"])[1] == ["streptococcal infection"]
    assert derived("Read The feline mind in winter today.", ["The feline mind in winter"])[1] == []        # a title
    assert derived("The Streptococcus pyogenes strain", ["Streptococcus pyogenes"]) == ("The Streptococcus pyogenes strain", [])
    assert derived("The Feline Diet", ["Feline"], role="heading") == ("The Feline Diet", ["Feline"])       # capital stays


def test_families_named_in_the_text():
    assert derived("Two Gomphids were found.")[0] == "Two Gomphids were found."
    assert derived("Two Gomphids were found.", more=["The family Gomphidae is large."])[0] == "Two gomphids were found."


def pts(*spec):
    """(x, line, flags) – o: operation symbol, b: follows a bracket, u: follows another symbol, s: starts its line"""
    return [{"pos": n, "x": x, "y": 14 * line, "op": "+" if "o" in f else "", "bracket": "b" in f, "unary": "u" in f, "starts": "s" in f}
            for n, (x, line, f) in enumerate(spec)]


@pytest.mark.parametrize("spec, want", [
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "ob"), (400, 0, "")], None),                          # one line
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "ob"), (72, 1, "obs"), (200, 1, "")], None),          # good break
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "ob"), (150, 1, "ob"), (400, 1, "")], 2),             # broke inside a bracket
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "ob"), (350, 0, "o"), (72, 1, "os"), (400, 1, "")], 2),   # better place after the bracket
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "o"), (72, 1, "os"), (400, 1, "")], None),            # no bracket: Word's own place is fine
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "o"), (150, 1, "o"), (400, 1, "")], 2),
    ([(70, 0, "s"), (90, 0, "o"), (300, 0, "ou"), (150, 1, "o"), (400, 1, "")], None),           # a sign, not an operation
    ([(70, 0, "s"), (90, 0, "ob"), (72, 1, ""), (400, 1, "")], None),                            # only a tiny first line possible
    ([(70, 0, "s"), (300, 0, "ob"), (72, 1, "obs"), (300, 1, "ob"), (150, 2, "ob"), (400, 2, "")], 3),
])
def test_next_break(spec, want):
    got = next_break(pts(*spec))
    assert (got and got["pos"]) == want


def test_equation_hits():
    eq = {"para": 0, "start": 5, "end": 9, "s": 0, "e": 4, "disp": "x", "label": "a+b", "new_label": "a ↵ +b", "breaks": True, "inline": False}
    ctx = Ctx(Snapshot([Para(0, "a+b", role="equation")]), PROFILE, LEX, long_equations=lambda: [eq])
    assert [h.eq["new_label"] for h in scan_rule(RULES["14-EQBREAK"], ctx)] == ["a ↵ +b"]
    assert scan_rule(RULES["14-EQBREAK"], Ctx(Snapshot([]), PROFILE, LEX)) == []


# ---------------------------------------------------------------- 9.12 unit conversions in tables
def table(rows, caption="", notes=(), sup=()):
    """-> (cells, caption, notes) after the rule, new notes, queries. sup: [(cell or note text, the raised part)]"""
    ps = [Para(0, caption, role="table_caption")]
    for r, row in enumerate(rows, 1):
        ps += [Para(0, c, role="table_cell", in_table=True, table=(1, r, k)) for k, c in enumerate(row, 1)]
        ps.append(Para(0, "", role="table_cell", in_table=True, table=(1, 0, 0)))          # Word's end-of-row mark
    n0 = len(ps)
    ps += [Para(0, t, role="table_note", style="T fn") for t in notes] + [Para(0, "The next paragraph.")]
    for n, p in enumerate(ps):
        p.idx = n
    spans = [(p.idx, p.text.rindex(x), p.text.rindex(x) + len(x), {}) for t, x in sup for p in ps if p.text == t]
    ctx = Ctx(Snapshot(ps), PROFILE, LEX, formatted=lambda prop: spans if prop == "superscript" else [])
    hits = scan_rule(RULES["9.12"], ctx)
    for h in hits:                                         # only the marks are raised
        assert all(h.new[a:a + n].isalnum() or "," in h.new[a:a + n] for a, n, _ in h.new_fmt)
    out = [apply_hits_to_text(p.text, [h for h in hits if h.para == p.idx and h.new is not None]) for p in ps]
    added = [x[1] for h in hits for x in h.append]
    assert all(h.before == (not notes) for h in hits if h.append)
    return [t for t, p in zip(out[1:n0], ps[1:n0]) if p.table[1]], out[0], out[n0:-1], added, [h.query for h in hits if h.query]


NOTE = "a To convert J to cal, divide by 4.184."


@pytest.mark.parametrize("head, exp, note", [
    ("Energy (J; 1 cal = 4.184 J)", "Energy (Ja)", NOTE),
    ("Energy (J) (1 cal = 4.184 J)", "Energy (Ja)", NOTE),
    ("Energy (J), 1 cal = 4.184 J", "Energy (Ja)", NOTE),
    ("Energy (cal), 1 cal = 4.184 J", "Energy (cala)", "a To convert cal to J, multiply by 4.184."),
    ("Energy (J). To convert J to cal, divide by 4.184.", "Energy (Ja).", NOTE),
    ("Pressure (atm; 1 atm = 101.3 kPa)", "Pressure (atma)", "a To convert atm to kPa, multiply by 101.3."),
    ("Heat (kJ mol−1) (1 kcal = 4.184 kJ)", "Heat (kJ mol−1)a", "a To convert kJ to kcal, divide by 4.184."),
])
def test_conversion_in_a_heading(head, exp, note):
    cells, _, _, added, q = table([["Sample", head], ["Oak", "25"]])
    assert (cells, added, q) == (["Sample", exp, "Oak", "25"], [note], [])


def test_conversion_in_body_and_caption():
    cells, cap, _, added, _ = table([["Sample", "Energy"], ["Oak", "25 J (1 cal = 4.184 J)"]])
    assert (cells[3], added) == ("25 Ja", [NOTE])
    cells, cap, _, added, _ = table([["Sample", "Energy (J)"], ["Oak", "25"]], "Energy of wood. 1 cal = 4.184 J.")
    assert (cells[1], cap, added) == ("Energy (Ja)", "Energy of wood.", [NOTE])
    cells, cap, _, added, _ = table([["Sample", "Energy (J)"], ["Oak", "25"]], "Energy of wood (1 cal = 4.184 J).")
    assert (cells[1], cap, added) == ("Energy (Ja)", "Energy of wood.", [NOTE])


def test_two_columns_share_a_footnote_and_two_conversions_get_two():
    cells, _, _, added, _ = table([["Heat (J; 1 cal = 4.184 J)", "Work (J; 1 cal = 4.184 J)", "Pressure (kPa; 1 atm = 101.3 kPa)"], ["1", "2", "3"]])
    assert (cells[:3], added) == (["Heat (Ja)", "Work (Ja)", "Pressure (kPab)"], [NOTE, "b To convert kPa to atm, divide by 101.3."])


def test_footnote_without_a_link():
    rows = [["Sample", "Energy (J)"], ["Oak", "25"]]
    for t, exp in (("To convert J to cal, divide by 4.184.", NOTE), ("1 cal = 4.184 J.", "a 1 cal = 4.184 J."), (NOTE, NOTE)):
        cells, _, notes, added, q = table(rows, notes=[t], sup=())
        assert (cells[1], notes, added, q) == ("Energy (Ja)", [exp], [], [])


def test_next_letter_and_already_right():
    rows = [["Sample", "Yielda", "Energy (J; 1 cal = 4.184 J)"], ["Oak", "3", "25"]]
    cells, _, _, added, _ = table(rows, notes=["a Mean of two runs."], sup=[("Yielda", "a")])
    assert (cells[2], added) == ("Energy (Jb)", ["b" + NOTE[1:]])
    got = table([["Sample", "Energy (Ja)"], ["Oak", "25"]], notes=[NOTE], sup=[("Energy (Ja)", "a")])
    assert got == (["Sample", "Energy (Ja)", "Oak", "25"], "", [NOTE], [], [])


def test_query_when_the_unit_is_not_in_the_table():
    cells, _, notes, added, q = table([["Sample", "Energy"], ["Oak", "25"]], notes=["To convert J to cal, divide by 4.184."])
    assert (cells[1], notes, added, len(q)) == ("Energy", ["To convert J to cal, divide by 4.184."], [], 1)


@pytest.mark.parametrize("cell", ["Energy (J)", "x = 4 J", "1 V = high", "Ratio 1 g", "25 J (6 cal)", "1 = yes, 2 = no", "pH 1", "n = 1 A = 3"])
def test_tables_without_a_conversion(cell):
    cells, _, _, added, q = table([["Sample", cell], ["Oak", "25"]])
    assert (cells[1], added, q) == (cell, [], [])


def test_a_picture_in_the_line_is_not_a_slash():
    p = Para(0, "A picture / of steel / glass.", locked=[(10, 11)])           # the first "/" is how Word reports a picture
    hits = scan_rule(RULES["SS-slash"], Ctx(Snapshot([p]), PROFILE, LEX))
    assert apply_hits_to_text(p.text, hits) == "A picture / of steel/glass."


def test_two_tables_stay_apart():
    ps = []
    for n in (1, 2):
        ps += [Para(0, c, role="table_cell", in_table=True, table=(n, *rc)) for c, rc in
               (("Heat (J; 1 cal = 4.184 J)", (1, 1)), ("", (0, 0)), ("2", (2, 1)), ("", (0, 0)))] + [Para(0, "Text.")]
    for k, p in enumerate(ps):
        p.idx = k
    hits = scan_rule(RULES["9.12"], Ctx(Snapshot(ps), PROFILE, LEX))
    assert [(h.para, h.append[0][1]) for h in hits if h.append] == [(4, NOTE), (9, NOTE)]


def callout(text, locked=()):
    p = Para(0, text, locked=list(locked))
    return apply_hits_to_text(text, scan_rule(RULES["14.2-callout"], Ctx(Snapshot([p]), PROFILE, LEX)))


@pytest.mark.parametrize("src, exp", [
    ("From Eq. 2.1 we get", "From Eq. (2.1) we get"),
    ("From Eq. 2.1.", "From Eq. (2.1)."),
    ("shown (Eqn 2.12) here", "shown (Eq. 2.12) here"),
    ("shown (Equation 2.1) here", "shown (Eq. 2.1) here"),
    ("the result (see Eq. 2.1 for details)", "the result (see Eq. (2.1) for details)"),
    ("Equation 2.1 shows this.", "Equation (2.1) shows this."),
    ("from equations 2.1 and 2.2", "from Eqs. (2.1) and (2.2)"),
    ("from Eqs. 2.1, 2.2, and 2.3 here", "from Eqs. (2.1), (2.2), and (2.3) here"),
    ("from Eqs. 2.10\u20132.12 here", "from Eqs. (2.10)\u2013(2.12) here"),
    ("from Eq. (2.1) and 2.2 here", "from Eqs. (2.1) and (2.2) here"),
    ("from Eq. 5 and Eq. A.1 here", "from Eq. (5) and Eq. (A.1) here"),
    ("from Eq. 2.1a and Eq. 2-1 here", "from Eq. (2.1a) and Eq. (2-1) here"),
    ("from Eq. 2.1 and 5.2 g of salt", "from Eq. (2.1) and 5.2 g of salt"),
])
def test_equation_number_in_brackets(src, exp):
    assert callout(src) == exp
    assert callout(exp) == exp


@pytest.mark.parametrize("text", [
    "shown (Eq. 2.1) here", "shown (Eq. 2.12) here", "from Eq. (2.1) here", "shown (Eqs. 2.1 and 2.2) here", "from Eqs. (2.1, 2.2) here",
    "one equation 2.5 times larger", "two equations 5 mm apart", "the equation 2x + 3 = 7", "with 1.5 eq. 2-butanone", "kg CO2-eq. 5.2",
])
def test_equation_callout_left_alone(text):
    assert callout(text) == text


def test_equation_callout_that_is_a_cross_reference_field():
    assert callout("From Eq. 2.1 we get", [(9, 12)]) == "From Eq. (2.1) we get"          # brackets around the field
    assert callout("From Eq. 2.1 we get", [(5, 12)]) == "From Eq. 2.1 we get"            # all of it is the field

"""ACT 'German language' rules (enabled when profile language = de)."""
import re

from core import AUTO, CONFIRM, EN, NBSP, THIN
from engine import BODY_ROLES, finditer, handler, mk, paras

ROLES = BODY_ROLES + ["heading"]


@handler("de_quotes")
def de_quotes(ctx, rule):
    """1.10a: „…“ with ‚…‘ nested."""
    hits = []
    for p in paras(ctx, rule, roles=ROLES):
        t = p.text
        opened = False
        for i, ch in enumerate(t):
            if ch in '"\u201c\u201d\u201e':
                prev = t[i - 1] if i else " "
                is_open = prev.isspace() or prev in "([{\u2013\u2014/" or i == 0
                new = "\u201e" if is_open else "\u201c"
                if ch != new:
                    hits.append(mk(rule, p, i, i + 1, new, note="ACT 1.10a: German quotation marks „…“"))
    return hits


DE_ABBR = ["e.V.", "u.U.", "z.B.", "d.h.", "u.a.", "s.u.", "o.g.", "i.d.R.", "u.v.m.", "ü.NN."]


@handler("de_abbrev_thin")
def de_abbrev_thin(ctx, rule):
    hits = []
    for ab in DE_ABBR:
        parts = [x for x in ab.split(".") if x]
        rx = re.compile(r"(?<!\w)" + r"\.\s?".join(map(re.escape, parts)) + r"\.")
        target = ("." + THIN).join(parts) + "."
        for p, m in finditer(ctx, rule, rx, roles=ROLES):
            if m.group(0) != target:
                hits.append(mk(rule, p, m.start(), m.end(), target, note="ACT 1.24a: thin space in abbreviations"))
    return hits


@handler("de_decades")
def de_decades(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b(\d{4})['\u2019]?er[\s\-]?Jahre(n?)\b", roles=ROLES):
        new = f"{m.group(1)}er-Jahre{m.group(2)}"
        if new != m.group(0):
            hits.append(mk(rule, p, m.start(), m.end(), new, note="ACT 2.1a: 1980er-Jahre"))
    for p, m in finditer(ctx, rule, r"\b([A-ZÄÖÜ][\wäöüß]+)['\u2019](sche[nmrs]?|sches)\b", roles=ROLES):
        hits.append(mk(rule, p, m.end(1), m.start(2), "", note="ACT 2.1b: no apostrophe (Gaußsches Gesetz)"))
    return hits


@handler("de_percent")
def de_percent(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=\d)[ \u00a0]?%", roles=ROLES + ["table_cell"]):
        if m.group(0) != THIN + "%":
            hits.append(mk(rule, p, m.start(), m.end(), THIN + "%", note="ACT 2.27a: thin space before %"))
    return hits


@handler("de_decimal_comma")
def de_decimal_comma(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![\w.])(\d+)\.(\d+)(?![\w.]|\.\d)", roles=["text", "abstract", "list", "table_cell"]):
        before = p.text[max(0, m.start() - 12):m.start()]
        if re.search(r"(Abb\.|Abbildung|Tab\.|Tabelle|Gl\.|Gleichung|Kapitel|Abschnitt|Kap\.|Fig\.|Figure|Table|Eq\.|Equation|Sect\.|Section|Chapter|Ch\.)\s*\(?$", before):
            continue
        hits.append(mk(rule, p, m.end(1), m.start(2), ",", mode=CONFIRM, note="ACT 2.24a: decimal comma"))
    return hits


@handler("de_ranges_bis")
def de_ranges_bis(ctx, rule):
    from rules.numbers import unit_alt
    alt = unit_alt(ctx, single=True)
    hits = []
    rx = re.compile(r"(\d+(?:,\d+)?)\s?[\-\u2013]\s?(\d+(?:,\d+)?)(\s?(?:" + alt + r")\b)")
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list"]):
        hits.append(mk(rule, p, m.end(1), m.start(2), " bis ", mode=CONFIRM, note="ACT 2.17a: “bis” for ranges in text"))
    return hits


@handler("de_labels")
def de_labels(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["fig_label", "fig_caption"]):
        m = re.match(r"^\s*(Abbildung|Figure|Fig\.?)(?=\s*\d)", p.text)
        if m and m.group(1) != "Abb.":
            hits.append(mk(rule, p, m.start(1), m.end(1), "Abb.", note="ACT 8.3a: Abb. in captions"))
    for p in paras(ctx, rule, roles=["table_label", "table_caption"]):
        m = re.match(r"^\s*(Tabelle|Table)(?=\s*\d)", p.text)
        if m:
            hits.append(mk(rule, p, m.start(1), m.end(1), "Tab.", note="ACT 9.3a: Tab. in captions"))
    return hits


@handler("de_xrefs")
def de_xrefs(ctx, rule):
    """8.11a / 9.19a / 14.2.10: abbreviate in running text except at the start of a sentence."""
    hits = []
    pairs = [("Abbildung", "Abb."), ("Tabelle", "Tab."), ("Gleichung", "Gl.")]
    for full, short in pairs:
        for p, m in finditer(ctx, rule, r"\b" + full + r"(?=\s*\(?\d)", roles=["text", "abstract", "list"]):
            if m.start() == 0 or re.search(r"[.!?]\s*$", p.text[:m.start()]):
                continue
            hits.append(mk(rule, p, m.start(), m.end(), short, note=f"ACT: {short} in running text"))
        for p, m in finditer(ctx, rule, re.escape(short) + r"(?=\s*\(?\d)", roles=["text", "abstract", "list"]):
            if m.start() == 0 or re.search(r"[.!?]\s*$", p.text[:m.start()]):
                hits.append(mk(rule, p, m.start(), m.end(), full, note=f"ACT: {full} at the start of a sentence"))
    return hits


@handler("de_dashes")
def de_dashes(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=\w)\s*\u2014\s*(?=\w)|(?<=\w) [\-\u2013] (?=\w)", roles=["text", "abstract", "list"]):
        hits.append(mk(rule, p, m.start(), m.end(), NBSP + EN + NBSP, mode=CONFIRM,
                       note="ACT 3.14a: parenthetic en rule with fixed spaces"))
    for p, m in finditer(ctx, rule, r"\b([A-Z][a-z]+)\u2013([A-Z][a-z]+)-(?=[A-ZÄÖÜ])", roles=ROLES):
        hits.append(mk(rule, p, m.end(1), m.start(2), "-", note="ACT 3.13a: hyphen in German name compounds"))
    return hits


@handler("de_terms")
def de_terms(ctx, rule):
    hits = []
    for wrong, right in ctx.lex.table("de_terms.tsv"):
        for p, m in finditer(ctx, rule, r"\b" + re.escape(wrong) + r"\b", roles=ROLES + ["table_cell"]):
            hits.append(mk(rule, p, m.start(), m.end(), right, note="ACT 14.8: German terminology"))
    return hits


@handler("de_parts_roman")
def de_parts_roman(ctx, rule):
    rom = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X"}
    hits = []
    for p, m in finditer(ctx, rule, r"^\s*Teil\s+(\d{1,2})\b", roles=["heading", "chapter_number", "chapter_title"]):
        n = int(m.group(1))
        if n in rom:
            hits.append(mk(rule, p, m.start(1), m.end(1), rom[n], note="ACT 5.1a: parts in Roman numerals"))
    return hits


@handler("din_spacing")
def din_spacing(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\bDIN( |\u2009)(?=[A-Z\d])", roles=ROLES + ["reference", "table_cell"]):
        hits.append(mk(rule, p, m.start(1), m.end(1), NBSP, note="ACT 15.2.13a: fixed space after DIN"))
    for p, m in finditer(ctx, rule, r"\bDIN(?:\s|\u00a0)(?:[A-Z]+(?:\s|\u00a0))*(\d{1,2}[ \u2009.]\d{3})\b", roles=ROLES + ["reference"]):
        hits.append(mk(rule, p, m.start(1), m.end(1), re.sub(r"[ \u2009.]", "", m.group(1)),
                       note="ACT 15.2.13a: no separator in DIN numbers"))
    return hits


@handler("de_postal_codes")
def de_postal_codes(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b(\d{2})[ .](\d{3})(?=\s[A-ZÄÖÜ][a-zäöüß]+)", roles=["affiliation", "text", "corresp"]):
        hits.append(mk(rule, p, m.end(1), m.start(2), "", mode=CONFIRM, note="ACT 2.33: postal code without separator"))
    return hits

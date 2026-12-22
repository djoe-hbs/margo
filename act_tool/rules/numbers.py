"""ACT 2.x numbers and scientific units (plus NIST/SI unit style from ACT Appendix 1 and the style sheet)."""
import re

from core import AUTO, CONFIRM, EN, FLAG, MINUS, THIN
from engine import BODY_ROLES, finditer, handler, mk, paras

SINGLE_UNITS = ["A", "V", "W", "J", "K", "M", "g", "L", "C", "F", "S", "N", "T", "Pa", "Hz", "m"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
MON_ABBR = {m[:3].lower(): m for m in MONTHS}
NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
             "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
FOLD = {2: "twofold", 3: "threefold", 4: "fourfold", 5: "fivefold", 6: "sixfold", 7: "sevenfold", 8: "eightfold",
        9: "ninefold", 10: "tenfold"}


def num_to_words(n: int) -> str:
    if n < 20:
        return NUM_WORDS[n]
    if n < 100:
        t, u = divmod(n, 10)
        return TENS[t] + ("-" + NUM_WORDS[u] if u else "")
    if n == 100:
        return "one hundred"
    return str(n)


def units(ctx):
    if "units" not in ctx.cache:
        multi = [u for u in ctx.lex.list("units.txt") if u not in ("°C",)]
        ctx.cache["units"] = sorted(set(multi), key=len, reverse=True)
    return ctx.cache["units"]


def unit_alt(ctx, single=False):
    us = units(ctx) + (SINGLE_UNITS if single else [])
    return "|".join(re.escape(u) for u in sorted(set(us), key=len, reverse=True))


TEXT_ROLES = ["text", "abstract", "list", "fig_caption", "table_caption", "table_note", "heading", "keywords"]
ALL_NUM_ROLES = TEXT_ROLES + ["table_cell"]


# ---------------------------------------------------------------- ranges: hyphen -> en rule
@handler("ranges_en_dash")
def ranges_en_dash(ctx, rule):
    rx = re.compile(r"(?<![\w.,/\-–−])(\d+(?:\.\d+)?)(\s?)[-‐‑](\s?)(\d+(?:\.\d+)?)"
                    r"(?![\w\-–]|\.\d|-\d)")
    hits = []
    roles = ALL_NUM_ROLES + ["reference"]
    for p, m in finditer(ctx, rule, rx, roles=roles):
        if p.role == "reference" and re.search(r"\b(ISBN|ISSN|patent|DIN|ISO|EN|ASTM)\b", p.text[max(0, m.start() - 15):m.start()], re.I):
            continue
        a, b = m.group(1), m.group(4)
        # chemical locants like 2-3? years like 2020-2021 are ranges too
        s = m.start(2) if m.group(2) else m.end(1)
        e = m.end(3) if m.group(3) else m.start(4)
        hits.append(mk(rule, p, s, e, EN, note="number range: en rule, closed up"))
    # spaced en rule in a number range: "20 – 30" -> "20–30"
    for p, m in finditer(ctx, rule, r"(?<=\d)\s+–\s+(?=\d)", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), EN, note="number range closed up"))
    return hits


# ---------------------------------------------------------------- number–unit spacing
@handler("unit_spacing")
def unit_spacing(ctx, rule):
    hits = []
    multi = "|".join(re.escape(u) for u in units(ctx))
    # 32mA -> 32 mA (thin space)
    rx = re.compile(r"(?<![\w.,])(\d+(?:\.\d+)?)(" + multi + r")(?![A-Za-z\d])")
    for p, m in finditer(ctx, rule, rx, roles=ALL_NUM_ROLES):
        hits.append(mk(rule, p, m.end(1), m.end(1), THIN, note="thin space between number and unit"))
    # normal / no-break space -> thin space
    rx2 = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)([   ])(" + multi + r")(?![A-Za-z\d])")
    for p, m in finditer(ctx, rule, rx2, roles=ALL_NUM_ROLES):
        hits.append(mk(rule, p, m.start(2), m.end(2), THIN, note="thin space between number and unit"))
    # compound units: "mA cm−2", "kWh kg−1", "J mol−1 K−1" -> thin space between unit symbols
    allu = "|".join(re.escape(u) for u in units(ctx) + SINGLE_UNITS + ["s", "h", "mol", "cm", "m", "g", "L", "K"])
    rx4 = re.compile(r"(?<=[\d\u2009 ])(" + allu + r")([\u2212\-\u2013]?\d)?( )(?=(?:" + allu + r")(?:[\u2212\-\u2013]?\d)?(?![A-Za-z]))")
    for p, m in finditer(ctx, rule, rx4, roles=ALL_NUM_ROLES):
        before = p.text[:m.start()]
        if not re.search(r"\d[\s\u2009]?$", before) and not re.search(r"(?:" + allu + r")[\u2212\-\u2013]?\d?[\u2009 ]$", before):
            continue
        hits.append(mk(rule, p, m.start(3), m.end(3), THIN, note="thin space between unit symbols"))
    # glued compound units after a number: "32mAcm−2" -> "32 mA cm−2", "35kWhkg−1" -> "35 kWh kg−1"
    ulist = sorted(set(units(ctx) + SINGLE_UNITS + ["s", "h", "mol", "cm", "m", "g", "L", "K", "kWh", "Wh"]),
                   key=len, reverse=True)
    tok = "(?:" + "|".join(re.escape(u) for u in ulist) + r")(?:[\u2212\-\u2013]?\d)?"
    rx5 = re.compile(r"(?<=\d)([ \u2009]?)((?:" + tok + r"){2,})(?![A-Za-z])")
    tok_rx = re.compile(tok)
    for p, m in finditer(ctx, rule, rx5, roles=ALL_NUM_ROLES):
        run = m.group(2)
        parts = tok_rx.findall(run)
        if "".join(parts) != run or not any(re.search(r"\d$", x) for x in parts):
            continue
        new = THIN + THIN.join(parts)
        hits.append(mk(rule, p, m.start(1), m.end(2), new, note="thin spaces in compound unit"))
    # inches: 1/4 in. -> 1/4 in.
    for p, m in finditer(ctx, rule, r"(?<=\d)[ ]?(?=in\.(?:\s|$))", roles=ALL_NUM_ROLES):
        if m.group(0) != THIN:
            hits.append(mk(rule, p, m.start(), m.end(), THIN, note="thin space before unit “in.”"))
    # single-letter units: confirm
    single = "|".join(re.escape(u) for u in SINGLE_UNITS)
    rx3 = re.compile(r"(?<![\w.,])(\d+(?:\.\d+)?)([   ]?)(" + single + r")(?![\w′'’+\-−])")
    for p, m in finditer(ctx, rule, rx3, roles=ALL_NUM_ROLES):
        if m.group(2) == THIN:
            continue
        nxt = p.text[m.end():m.end() + 2]
        if m.group(3) == "m" and not m.group(2):
            continue
        if not m.group(2) and m.group(3) in ("C", "S", "N", "T", "F") :
            continue  # 2C, 3D-like tokens
        if re.match(r"\s?[a-z]", nxt) and m.group(3) in ("A", "M"):
            pass
        hits.append(mk(rule, p, m.end(1), m.end(1) + len(m.group(2)), THIN, mode=CONFIRM,
                       note=f"thin space before unit “{m.group(3)}”"))
    return hits


@handler("degree_celsius")
def degree_celsius(ctx, rule):
    hits = []
    rx = re.compile(r"(\d)(\s*)([°◦º˚]|(?<=\d)o|(?<=\d\s)o)(\s*)C\b")
    for p, m in finditer(ctx, rule, rx, roles=ALL_NUM_ROLES):
        mode = AUTO if m.group(3) in "°◦º˚" else CONFIRM
        new = m.group(1) + THIN + "°C"
        if m.group(0) != new:
            hits.append(mk(rule, p, m.start(), m.end(), new, mode=mode, note="°C with thin space"))
    for p, m in finditer(ctx, rule, r"(?<!\d)(?<!\d\s)[◦º˚](?=C\b)", roles=ALL_NUM_ROLES):
        hits.append(mk(rule, p, m.start(), m.end(), "°", note="degree sign"))
    return hits


@handler("percent")
def percent(ctx, rule):
    """64 percent / 75 per cent -> 64% / 75%; 30 % -> 30% (closed up unless the profile spaces it)."""
    spaced = ctx.profile.get("numbers", {}).get("percent_space", False)
    sym = "\u00a0%" if spaced else "%"
    hits = []
    # the word after a number: "64 percent", "75 per cent", "64-percent", "5 Percent" (title-case heading)
    rx = r"(?<=\d)(?:[\s\u00a0\u2009\u202f]*|-)(?i:per[\s\u00a0-]?cent)\b"
    for p, m in finditer(ctx, rule, rx, roles=ALL_NUM_ROLES):
        hits.append(mk(rule, p, m.start(), m.end(), sym, note="% symbol after a number (style sheet)"))
    if not spaced:
        for p, m in finditer(ctx, rule, r"(?<=\d)[    ]+%", roles=ALL_NUM_ROLES):
            hits.append(mk(rule, p, m.start(), m.end(), "%", note="% closed up (style sheet)"))
    return hits


# ---------------------------------------------------------------- minus sign
@handler("minus_sign")
def minus_sign(ctx, rule):
    hits = []
    alt = unit_alt(ctx, single=True) + "|s|h|d|mol|cm|m|g|L|K"
    # unit exponents: min-1, cm-2, mol–1
    rx = re.compile(r"(?<=[A-Za-zµμΩ])(" + r"[-–]" + r")(?=\d)")
    for p, m in finditer(ctx, rule, rx, roles=ALL_NUM_ROLES):
        f = ctx.font(p.idx, m.start(), m.end() + 1)
        before = re.search(r"([A-Za-zµμΩ]+)$", p.text[:m.start()])
        tok = before.group(1) if before else ""
        if f.get("superscript"):
            hits.append(mk(rule, p, m.start(), m.end(), MINUS, note="minus sign in exponent"))
        elif re.fullmatch(alt, tok) and re.match(r"\d\b", p.text[m.end():m.end() + 2] + " "):
            hits.append(mk(rule, p, m.start(), m.end(), MINUS, mode=CONFIRM,
                           new_fmt=[(0, 1, {"superscript": True})],
                           note="negative exponent: minus sign (and superscript)"))
    # a hyphen set in superscript is a minus: charges (8e⁻, OH⁻) and exponents
    seen = {(h.para, h.start) for h in hits}
    for pi, s, e, _ in ctx.formatted("superscript"):
        p = ctx.snap.paras[pi]
        if p.role not in ALL_NUM_ROLES:
            continue
        for k in range(s, e):
            if p.text[k] in "-–" and (pi, k) not in seen:
                hits.append(mk(rule, p, k, k + 1, MINUS, note="minus sign in a superscript (charge or exponent)"))
    # negative numbers in table cells
    for p, m in finditer(ctx, rule, r"(?:(?<=^)|(?<=[\s(=]))-(?=\d)", roles=["table_cell"]):
        hits.append(mk(rule, p, m.start(), m.end(), MINUS, note="minus sign"))
    for p, m in finditer(ctx, rule, r"(?<=[\s(=])-(?=\d+(?:\.\d+)?\b)", roles=TEXT_ROLES):
        hits.append(mk(rule, p, m.start(), m.end(), MINUS, mode=CONFIRM, note="minus sign for a negative number"))
    return hits


@handler("mol_symbol")
def mol_symbol(ctx, rule):
    """'4 moles of product' -> '4 mol of product': the unit symbol after a number."""
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![\w.,])(\d+(?:\.\d+)?)([\s\u00a0\u2009]?)(m|µ|μ|n)?(moles?)\b", roles=ALL_NUM_ROLES):
        hits.append(mk(rule, p, m.start(4), m.end(4), "mol", note="unit symbol after a number: mol"))
    return hits


@handler("unit_slash")
def unit_slash(ctx, rule):
    alt = unit_alt(ctx, single=True)
    rx = re.compile(r"(?<![\w/])(" + alt + r")\s?/\s?(" + alt + r")(\d?)(?![\w/])")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=ALL_NUM_ROLES):
        # must follow a number (value + unit) to be safe
        if not re.search(r"\d[\s  ]?$", p.text[:m.start()]):
            continue
        exp = m.group(3) or "1"
        sup = MINUS + exp
        new = m.group(1) + THIN + m.group(2) + sup
        hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM,
                       new_fmt=[(len(new) - len(sup), len(sup), {"superscript": True})],
                       note="unit solidus → negative exponent"))
    return hits


@handler("multiplication")
def multiplication(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![\w.])(\d+(?:\.\d+)?)\s?[x×*]\s?(\d+(?:\.\d+)?)(?![\w.])", roles=ALL_NUM_ROLES):
        new = m.group(1) + THIN + "×" + THIN + m.group(2)
        if new != m.group(0):
            hits.append(mk(rule, p, m.start(), m.end(), new, note="multiplication sign with thin spaces"))
    return hits


# ---------------------------------------------------------------- time units
@handler("time_units_text")
def time_units_text(ctx, rule):
    if ctx.profile.get("numbers", {}).get("times_in_text", "spelled") != "spelled":
        return []
    words = {"min": "minutes", "mins": "minutes", "h": "hours", "hr": "hours", "hrs": "hours",
             "s": "seconds", "sec": "seconds", "secs": "seconds", "d": "days"}
    rx = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)([\s  ]?)(mins?|hrs?|h|secs?|s|d)(?=[\s.,;:)]|$)")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list"]):
        u = m.group(3)
        if u in ("h", "s", "d") and not m.group(2):
            continue
        prev = p.text[:m.start()].rstrip()
        if prev.endswith(("×", "x", "·")):
            continue
        w = words[u]
        if m.group(1) in ("1", "1.0"):
            w = w[:-1]
        mode = AUTO if u in ("min", "mins", "hr", "hrs", "h") else CONFIRM
        hits.append(mk(rule, p, m.start(2), m.end(3), " " + w, mode=mode,
                       note="units of time spelled out in running text (style sheet)"))
    return hits


@handler("time_units_tables")
def time_units_tables(ctx, rule):
    abbr = {"hours": "h", "hour": "h", "hrs": "h", "hr": "h", "minutes": "min", "minute": "min", "mins": "min",
            "seconds": "s", "second": "s", "secs": "s", "sec": "s", "days": "d", "day": "d", "weeks": "wk",
            "week": "wk", "months": "mo", "month": "mo", "years": "yr", "year": "yr"}
    hits = []
    rx = re.compile(r"(?<=\d)([\s  ]?)(hours?|hrs?|minutes?|mins|seconds?|secs?|days?|weeks?|months?|years?)\b", re.I)
    for p, m in finditer(ctx, rule, rx, roles=["table_cell"]):
        hits.append(mk(rule, p, m.start(2), m.end(2), abbr[m.group(2).lower()], note="ACT 9.18 time units in tables"))
    rx2 = re.compile(r"\((hours?|hrs?|minutes?|mins|seconds?|secs?|days?|weeks?|months?|years?)\)", re.I)
    for p, m in finditer(ctx, rule, rx2, roles=["table_cell"]):
        hits.append(mk(rule, p, m.start(1), m.end(1), abbr[m.group(1).lower()], note="ACT 9.18 time units in tables"))
    return hits


# ---------------------------------------------------------------- thousands separators
@handler("thousands")
def thousands(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![\w.,\[])(\d{1,3}(?:,\d{3})+)(?![\d,]|\.\d)", roles=ALL_NUM_ROLES):
        if re.search(r"\[[^\]]*$", p.text[:m.start()]):
            continue
        digits = m.group(1).replace(",", "")
        new = digits if len(digits) <= 4 else _group(digits)
        hits.append(mk(rule, p, m.start(), m.end(), new, note="thousand separator: thin space; 4 digits closed"))
    for p, m in finditer(ctx, rule, r"(?<![\w.,\[\-–/])(\d{5,})(?![\d,]|\.\d|[\-–/])", roles=TEXT_ROLES + ["table_cell"]):
        if re.search(r"\[[^\]]*$", p.text[:m.start()]) or re.search(r"(No\.|Number|GAP|Project|ID|DST)\W*$", p.text[:m.start()]):
            continue
        hits.append(mk(rule, p, m.start(), m.end(), _group(m.group(1)), mode=CONFIRM,
                       note="5+ digit number: thin-space thousands separator"))
    return hits


def _group(digits):
    out = []
    while len(digits) > 3:
        out.insert(0, digits[-3:])
        digits = digits[:-3]
    out.insert(0, digits)
    return THIN.join(out)


@handler("fold")
def fold(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b(\d+(?:\.\d+)?)[\s\-‐]fold\b", roles=ALL_NUM_ROLES):
        n = m.group(1)
        if n.isdigit() and int(n) in FOLD:
            new = FOLD[int(n)]
        else:
            new = n + "-fold"
        if new != m.group(0):
            hits.append(mk(rule, p, m.start(), m.end(), new, note="-fold (style sheet)"))
    for p, m in finditer(ctx, rule, r"\b(two|three|four|five|six|seven|eight|nine|ten)[\s\-]fold\b", roles=ALL_NUM_ROLES, flags=re.I):
        hits.append(mk(rule, p, m.start(), m.end(), m.group(1) + "fold", note="-fold closed (style sheet)"))
    return hits


# ---------------------------------------------------------------- 2.14 number at start of sentence
LARGE_AFTER = re.compile(r"[\s\u00a0\u2009\u202f]+(?:million|billion|trillion)\b", re.I)


@handler("number_sentence_start")
def number_sentence_start(ctx, rule):
    hits = []
    alt = unit_alt(ctx, single=True)
    rx = re.compile(r"(?:(?<=^)|(?<=[.!?]\s))(\d+(?:[.,]\d+)?)(?=\s)")
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list", "fig_caption", "table_caption"]):
        n = m.group(1)
        if LARGE_AFTER.match(p.text, m.end()):
            continue                  # "8 billion people": numerals with million / billion (style sheet)
        if ABBR_BEFORE.search(p.text[:m.start()]):
            continue                  # "Fig. 2.6 shows": the full stop belongs to an abbreviation
        nxt = p.text[m.end():m.end() + 12]
        unit_follow = re.match(r"\s?(?:(?:" + alt + r")\b|%|°C|[×±=]|\d)", nxt) or \
            measurement_follows(p.text, m.end()) or DATE_AFTER.match(p.text, m.end())
        if chem_context(p.text, m.start(), m.end()):
            q = ("AU: Please reword this sentence so that it does not begin with a numeral (ACT 2.14); "
                 "the number belongs to a chemical formula, so it should stay a numeral.")
            hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
            continue
        if n.isdigit() and int(n) <= 100 and not unit_follow:
            w = num_to_words(int(n))
            hits.append(mk(rule, p, m.start(), m.end(), w[0].upper() + w[1:], mode=CONFIRM,
                           note="ACT 2.14: spell out a number that starts a sentence"))
        else:
            q = "AU: Please reword this sentence so that it does not begin with a numeral (ACT 2.14)."
            hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits


SKIP_BEFORE = re.compile(r"(Figures?|Figs?\.|Tables?|Eqs?\.|Equations?|Sections?|Chapters?|Refs?\.|References?|"
                         r"[Ss]teps?|No\.|pH|Schemes?|Parts?|Vol\.|Volume|Box|Appendix|version|Phase|Stage|Level|"
                         r"Grade|Type|Group|Case|Example|Exercise|Problem|Question|Day|Week|Page|p\.|pp\.|Article|"
                         r"Item|number|Ni|Co|Mn|Li|Cu|Zn|Fe|ratio|of\s+\d+\s+and|NCM|Stage)\s*$")


# measurements written with the unit as a word: numerals stay (ACT 2.15: numerals with units)
_PFX = r"(?:kilo|milli|micro|nano|pico|centi|deci|mega|giga)?"
MEASURE_RX = re.compile(
    r"[\s\u00a0\u2009\u202f]*(?:" + _PFX + r"(?:grams?|grammes?|lit(?:re|er)s?|met(?:re|er)s?|moles?|molar|volts?|"
    r"amperes?|amps?|watts?|joules?|calories?|ohms?|hertz|pascals?|seconds?|tonnes?|newtons?|coulombs?|"
    r"siemens|farads?|teslas?|electronvolts?)"
    r"|minutes?|hours?|days?|weeks?|months?|years?|degrees?|kelvins?|atmospheres?|bars?|percent|per\s+cent|"
    r"equivalents?|equiv\b|ppm|ppb|rpm|fold|times)\b|[\s\u00a0\u2009\u202f]*(?:wt|vol|mol|at)\.?\s?%", re.I)
_REACTION = re.compile(r"[→⇌⇄⟶↔⇋⟷⇆←⇀↽]|(?<=\s)=(?=\s)")
_SUBS = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "01234567890123456789+-")


def _is_formula_word(w):
    """H2O, CO₂, NaCl, Fe(OH)3, SO4²⁻, Ca2+ … (a chemical formula, not an English word)."""
    from rules.chemistry import COMMON, parse_formula
    w = w.translate(_SUBS).strip(".,;:!?)(")
    w = re.sub(r"\d*[+\-−]+$", "", w)          # charge
    if not w or not w[0].isupper():
        return False
    if w in COMMON:
        return True
    els = parse_formula(w)
    if not els:
        return False
    return bool(re.search(r"\d", w)) or len(els) >= 2 and any(len(e) == 2 for e in els) or len(set(els)) >= 2 and w.isupper() and len(w) <= 4


def chem_context(text, s, e):
    """True if the number at text[s:e] is a coefficient or count in a chemical formula or reaction:
    '2 H2O', '3 CO₂', '2 NaCl', or anywhere in a sentence that contains a reaction arrow."""
    nxt = re.match(r"[\s\u00a0\u2009\u202f]*(\S+)", text[e:e + 30])
    if nxt and _is_formula_word(nxt.group(1)):
        return True
    a = max(text.rfind(". ", 0, s), text.rfind("; ", 0, s), -1) + 1
    b = min([x for x in (text.find(". ", e), text.find("; ", e)) if x >= 0] or [len(text)])
    return bool(_REACTION.search(text[a:b]))


# a value, not a count: pH 3, "to 3" after pH, "less than 2", "ratio of 2", "= 2", "≈ 3"
_VALUE_BEFORE = re.compile(r"(?:\bpH\b[^.;]{0,60}|(?:less|more|greater|lower|higher|smaller|larger|fewer)\s+than|"
                           r"\b(?:ratio|factor|value|order|coefficient|exponent|index|power|slope|charge|valence|"
                           r"oxidation\s+state|number)\s+(?:of|is|was|=)|equal\s+to|[=≈≤≥<>~]|\bat\s+least|"
                           r"\bat\s+most|\bup\s+to|\bapprox(?:\.|imately)|\bca\.|\bn\s?=)\s*$", re.I)
ABBR_BEFORE = re.compile(r"\b(?:Figs?|Eqs?|Refs?|No|Nos|Vol|Vols|Ch|Chap|Sect?|Tab|approx|ca|cf|vs|al|e\.g|i\.e|"
                         r"etc|Dr|Prof|Mr|Ms|Mrs|St|Jr|Inc|Ltd|Co|Corp|p|pp)\.\s*$")


def value_before(text, s):
    a = max(text.rfind(". ", 0, s), text.rfind("; ", 0, s), -1) + 1
    if _VALUE_BEFORE.search(text[a:s]):
        return True
    # pH set "to 3" / "from 2 to 4" further back in the sentence (abbreviations like "i.e." don't end it)
    return bool(re.search(r"\bpH\b[^;!?]{0,110}\b(?:to|of|at|from|and|=)\s*$", text[max(0, s - 120):s]))


DATE_AFTER = re.compile(r"(?:st|nd|rd|th)?[\s\u00a0\u2009]+(?:" + "|".join(MONTHS + [m[:3] + r"\.?" for m in MONTHS]) +
                        r")(?![a-z])")


def measurement_follows(text, e):
    return bool(MEASURE_RX.match(text, e))


def _in_formula(text, k):
    """True if the digit at k is part of a formula or a symbol written with spaces or line breaks between its
    parts, as Word gives the text of an equation (M MnO2, x\r2): never a number to spell out."""
    prev = text[max(0, k - 3):k]
    if re.search(r"[\r\x0b]\s*$", prev):
        return True
    word = re.search(r"(\S+)\s?$", text[:k])
    if word and re.search(r"[A-Z][a-z]?$", word.group(1)) and k > 0 and not text[k - 1].isspace():
        return True
    return False


@handler("spell_out_numbers")
def spell_out_numbers(ctx, rule):
    below = int(ctx.profile.get("numbers", {}).get("spell_out_below", 10))
    if below <= 1:
        return []
    alt = unit_alt(ctx, single=True)
    rx = re.compile(r"(?<![\w.,\-–−/(\[+±×\ud800-\udfff\U0001D400-\U0001D7FF\u2061-\u2064])(\d)"
                    r"(?![\w.,%°\-–−/)\]:′'\ud800-\udfff\U0001D400-\U0001D7FF])")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list"]):
        n = int(m.group(1))
        if n == 0 or n >= below:
            continue
        before = p.text[:m.start()]
        if _in_formula(p.text, m.start()) or DATE_AFTER.match(p.text, m.end()):
            continue
        after = p.text[m.end():m.end() + 14]
        if SKIP_BEFORE.search(before):
            continue
        if re.match(r"[\s  ]*(?:(?:" + alt + r")\b|(?:h|d|s|wk|mo|yr)\b|%|°|times\b|×|x\b|to\s+\d|and\s+\d|or\s+\d|[–-]\s?\d)", after):
            continue
        if LARGE_AFTER.match(p.text, m.end()):
            continue                  # 8 billion (style sheet: numerals with million / billion)
        if measurement_follows(p.text, m.end()) or chem_context(p.text, m.start(), m.end()) or \
                value_before(p.text, m.start()):
            continue
        if re.search(r"\d\s*(?:to|and|or|–|-)\s*$", before):
            continue
        f = ctx.font(p.idx, m.start(), m.end())
        if f.get("subscript") or f.get("superscript"):
            continue
        w = num_to_words(n)
        if re.search(r"(?:^|[.!?][\s\u00a0]+)[\s\u00a0\"“‘(]*$", before) and not ABBR_BEFORE.search(before):
            w = w[0].upper() + w[1:]                 # starts a sentence (same result as rule 2.14)
        hits.append(mk(rule, p, m.start(), m.end(), w, mode=CONFIRM,
                       note=f"spell out numbers below {below} (style sheet)"))
    return hits


# ---------------------------------------------------------------- 2.32 dates
@handler("dates")
def dates(ctx, rule):
    hits = []
    mon_alt = "|".join(MONTHS + [m[:3] + r"\.?" for m in MONTHS if len(m) > 3])
    roles = ["text", "abstract", "list", "fig_caption", "table_caption", "corresp", "table_cell"]
    # Month dd(th), yyyy -> dd Month yyyy
    rx = re.compile(r"\b(" + mon_alt + r")\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")
    for p, m in finditer(ctx, rule, rx, roles=roles):
        mon = MON_ABBR[m.group(1)[:3].lower()]
        new = f"{int(m.group(2))} {mon} {m.group(3)}"
        if new != m.group(0):
            hits.append(mk(rule, p, m.start(), m.end(), new, note="ACT 2.32 date style"))
    # dd(th) Month(,) yyyy -> dd Month yyyy
    rx = re.compile(r"\b(\d{1,2})(st|nd|rd|th)?\s+(?:of\s+)?(" + mon_alt + r"),?\s+(\d{4})\b")
    for p, m in finditer(ctx, rule, rx, roles=roles):
        mon = MON_ABBR[m.group(3)[:3].lower()]
        new = f"{int(m.group(1))} {mon} {m.group(4)}"
        if new != m.group(0):
            hits.append(mk(rule, p, m.start(), m.end(), new, note="ACT 2.32 date style"))
    # numeric dates dd.mm.yyyy / dd/mm/yyyy
    rx = re.compile(r"(?<![\w./-])(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})(?![\w./-])")
    for p, m in finditer(ctx, rule, rx, roles=roles):
        d, mo, y = int(m.group(1)), int(m.group(3)), m.group(4)
        if len(y) == 2:
            y = "20" + y
        if 1 <= d <= 31 and 1 <= mo <= 12:
            mode = AUTO if d > 12 else CONFIRM
            new = f"{d} {MONTHS[mo - 1]} {y}"
            hits.append(mk(rule, p, m.start(), m.end(), new, mode=mode,
                           note="ACT 2.32: numeric date → day month year (assumes day first)"))
        elif 1 <= mo <= 31 and 1 <= d <= 12:
            new = f"{mo} {MONTHS[d - 1]} {y}"
            hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM,
                           note="ACT 2.32: numeric date (month first) → day month year"))
    # "Dated" -> "dated" mid-sentence
    for p, m in finditer(ctx, rule, r"(?<=[\w(),] )Dated(?= \d)", roles=roles):
        hits.append(mk(rule, p, m.start(), m.start() + 1, "d", note="lowercase “dated”"))
    return hits


# ---------------------------------------------------------------- 2.12 unit + verb agreement
@handler("unit_verb_agreement")
def unit_verb_agreement(ctx, rule):
    alt = unit_alt(ctx, single=True)
    rx = re.compile(r"\b\d+(?:\.\d+)?[\s  ]?(?:" + alt + r")\s+(are|were|have)\b")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list"]):
        v = m.group(1)
        new = {"are": "is", "were": "was", "have": "has"}[v]
        hits.append(mk(rule, p, m.start(1), m.end(1), new, mode=CONFIRM,
                       note="ACT 2.12: unit abbreviations take a singular verb"))
    return hits

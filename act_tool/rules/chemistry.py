"""ACT 14.4 chemistry: formulas, charges, hydrates, oxidation states, concentrations, state symbols,
locants, Δ, Me, inorganic compound names."""
import re

from core import AUTO, CONFIRM, FLAG, MINUS, THIN
from engine import BODY_ROLES, finditer, handler, mk, paras

ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr
Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re
Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl
Mc Lv Ts Og""".split())
COMMON = {"H2O", "CO2", "O2", "H2", "N2", "Cl2", "NH3", "CH4", "H2O2", "SO4", "NO3", "PO4", "CO3", "HCO3", "SO2",
          "NO2", "N2O", "O3", "H2SO4", "HNO3", "H3PO4", "HClO4", "NaOH", "Na2SO4", "K2SO4", "MnO2", "TiO2",
          "Fe2O3", "Fe3O4", "Al2O3", "SiO2", "Co3O4", "NiO", "Al(OH)3", "Fe(OH)3", "Fe(OH)2", "Mg(OH)2",
          "Ca(OH)2", "Cu(OH)2", "Ni(OH)2", "Co(OH)2", "Zn(OH)2", "ClO2", "Br2", "I2", "F2", "C2H5OH", "CH3OH",
          "C6H6", "CaCO3", "Na2CO3", "K2CO3", "Li2CO3", "LiCoO2", "LiFePO4", "LiMn2O4", "PbO2", "SnO2", "RuO2",
          "IrO2", "WO3", "MoS2", "Na2O", "CaO", "MgO", "ZnO", "CuO", "Cu2O", "Ag2O", "KAl(SO4)2", "FeCl3", "AlCl3",
          "CuSO4", "NiSO4", "CoSO4", "MnSO4", "ZnSO4", "FeSO4", "H2S", "NH4", "CN", "HClO", "ClO", "S2O8",
          "HSO5", "SO5", "NH4Cl", "Ti4O7", "MnO4", "Cr2O7", "CrO4", "OH", "Na2Al2O4"}
FORMULA_TOKEN = re.compile(r"(?<![A-Za-z\d\-])(\d*)((?:[A-Z][a-z]?\d*|\((?:[A-Z][a-z]?\d*)+\)\d*|\[(?:[A-Z][a-z]?\d*)+\]\d*)+)"
                           r"(?![a-z\d])")


def parse_formula(tok):
    """Return list of element symbols if tok is a valid formula string (without coefficient), else None."""
    els = []
    i = 0
    depth = 0
    while i < len(tok):
        c = tok[i]
        if c in "([":
            depth += 1
            i += 1
        elif c in ")]":
            depth -= 1
            if depth < 0:
                return None
            i += 1
        elif c.isdigit():
            i += 1
        elif c.isupper():
            sym = tok[i:i + 2] if i + 1 < len(tok) and tok[i + 1].islower() else c
            if sym not in ELEMENTS:
                if len(sym) == 2 and c in ELEMENTS:
                    return None  # e.g. "Ab"
                return None
            els.append(sym)
            i += len(sym)
        else:
            return None
    return els if depth == 0 and els else None


def is_formula(tok):
    return parse_formula(tok) is not None and re.search(r"\d", tok) is not None


ROLES = BODY_ROLES + ["heading", "keywords", "chapter_title"]


def _subscript_positions(tok):
    """Indexes (within tok) of digits that are atom counts (after an element symbol or closing bracket)."""
    pos = []
    for m in re.finditer(r"(?<=[A-Za-z\)\]])\d+", tok):
        pos.append((m.start(), m.end()))
    return pos


@handler("chem_formulas")
def chem_formulas(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, FORMULA_TOKEN, roles=ROLES):
        tok = m.group(2)
        els = parse_formula(tok)
        if not els or not re.search(r"\d", tok):
            continue
        before = p.text[max(0, m.start() - 12):m.start()]
        if re.search(r"(Figure|Fig\.|Table|Scheme|Section|Step|Ref\.|No\.)\s*$", before):
            continue
        if len(els) == 1 and tok not in COMMON:
            mode = CONFIRM      # S1, C3, P4 ... may be labels
        elif tok in COMMON or len(els) >= 2:
            mode = AUTO
        else:
            mode = CONFIRM
        base = m.start(2)
        after = p.text[m.end():m.end() + 3]
        # trailing digits that belong to an ionic charge (Fe3+, SO42−) are superscript, not subscript
        charge_digits = None
        if re.match(r"[+−\-–](?:[\s,.;:)\]]|$|\(aq\))", after + " "):
            dm = re.search(r"\d+$", tok)
            if dm:
                if len(els) == 1 and dm.start() == len(els[0]):
                    charge_digits = (dm.start(), dm.end())          # Fe3+  -> "3" is charge
                elif len(dm.group(0)) >= 2:
                    charge_digits = (dm.end() - 1, dm.end())        # SO42- -> last digit is charge
        fmt = []
        for s, e in _subscript_positions(tok):
            if charge_digits and s <= charge_digits[0] < e:
                if s < charge_digits[0]:
                    e2 = charge_digits[0]
                    if not ctx.font(p.idx, base + s, base + e2).get("subscript"):
                        fmt.append((base + s, base + e2, {"subscript": True}))
                continue
            f = ctx.font(p.idx, base + s, base + e)
            if f.get("subscript") or f.get("superscript"):
                continue
            fmt.append((base + s, base + e, {"subscript": True}))
        if fmt:
            hits.append(mk(rule, p, m.start(2), m.end(2), None, mode=mode, fmt=fmt,
                           note=f"ACT 14.4.1: atom counts as subscripts in {tok}"))
    return hits


@handler("chem_charges")
def chem_charges(ctx, rule):
    hits = []
    # Ca++ -> Ca2+
    for p, m in finditer(ctx, rule, r"(?<![A-Za-z])([A-Z][a-z]?)(\+\+|\-\-)(?![\w+])", roles=ROLES):
        if m.group(1) not in ELEMENTS:
            continue
        sign = "+" if m.group(2) == "++" else MINUS
        new = m.group(1) + "2" + sign
        hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM, new_fmt=[(len(m.group(1)), 2, {"superscript": True})],
                       note="ACT 14.4.1: Ca2+ not Ca++"))
    # charges not superscript: Fe3+ , Cl- , SO42- , e-
    rx = re.compile(r"(?<![A-Za-z\d])((?:[A-Z][a-z]?\d*|\((?:[A-Z][a-z]?\d*)+\)\d*)+|e)(\d?)([+\-−–])(?=[\s,.;:)\]]|$|\(aq\)| )")
    for p, m in finditer(ctx, rule, rx, roles=ROLES + ["table_cell"]):
        sp = m.group(1)
        if sp != "e" and not parse_formula(sp):
            continue
        if sp != "e" and len(sp) <= 2 and m.group(3) in "-–" and not m.group(2):
            # "Cl-" ok, but "A-" / "B-" in lists are not ions: require element and known anion context
            if sp not in ("Cl", "F", "Br", "I", "OH", "H", "Na", "K", "Li", "Ag", "Cu"):
                continue
        s = m.start(2) if m.group(2) else m.start(3)
        e = m.end(3)
        f = ctx.font(p.idx, s, e)
        sign = m.group(3)
        if f.get("superscript") and sign in "+−":
            continue
        new = m.group(2) + ("+" if sign == "+" else MINUS)
        mode = AUTO if sign == "+" and parse_formula(sp) or sp == "e" and sign != "+" else CONFIRM
        if f.get("superscript"):
            hits.append(mk(rule, p, m.start(3), m.end(3), MINUS, mode=mode, note="minus sign in ionic charge"))
        else:
            hits.append(mk(rule, p, s, e, new, mode=CONFIRM if sign != "+" else mode,
                           new_fmt=[(0, len(new), {"superscript": True})],
                           note="ACT 14.4.1: ionic charge as right superscript"))
    return hits


@handler("chem_hydrate_dot")
def chem_hydrate_dot(ctx, rule):
    hits = []
    rx = re.compile(r"((?:[A-Z][a-z]?\d*|\((?:[A-Z][a-z]?\d*)+\)\d*)+)(\s+|\.|\*|•|·\s+|\s+·\s*)(\d*\s?H2O|x\s?H2O)\b")
    for p, m in finditer(ctx, rule, rx, roles=ROLES + ["table_cell"]):
        if not parse_formula(m.group(1)) or m.group(2) == "·":
            continue
        hits.append(mk(rule, p, m.end(1), m.start(3), "·", note="ACT 14.4.1: centred dot for hydrates/adducts"))
    rx2 = re.compile(r"(?<![\w])((?:[A-Z][a-z]?\d*)+)\s((?:[A-Z][a-z]?\d*)+)(?=\s+(?:or|and)\b)")
    for p, m in finditer(ctx, rule, rx2, roles=ROLES):
        if is_formula(m.group(1)) and is_formula(m.group(2)) and len(parse_formula(m.group(1))) > 1 and len(parse_formula(m.group(2))) > 1:
            hits.append(mk(rule, p, m.end(1), m.start(2), "·", mode=CONFIRM,
                           note="ACT 14.4.1: centred dot for addition compounds"))
    return hits


@handler("chem_oxidation_state")
def chem_oxidation_state(ctx, rule):
    names = r"(?:iron|copper|manganese|cobalt|nickel|chromium|tin|lead|titanium|vanadium|cerium|silver|gold|mercury|platinum|palladium|ruthenium|osmium|molybdenum|tungsten|[A-Z][a-z]?)"
    rx = re.compile(r"\b(" + names + r")\s+(\((?:I{1,3}|IV|VI{0,3}|V|0)\))")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=ROLES + ["table_cell"]):
        if len(m.group(1)) <= 2 and m.group(1) not in ELEMENTS:
            continue
        hits.append(mk(rule, p, m.end(1), m.start(2), "", note="ACT 14.4.1: oxidation state closed up"))
    return hits


@handler("chem_concentration")
def chem_concentration(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)\s?-\s?(M|N|mM|µM|μM)\b(?=\s)", roles=ROLES + ["table_cell"]):
        hits.append(mk(rule, p, m.end(1), m.start(2), THIN, note="ACT 14.4.7a: no hyphen in concentrations"))
    for p, m in finditer(ctx, rule, r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)(M|N)(?=\s+[A-Z][a-z]?[A-Z\d(])", roles=ROLES + ["table_cell"]):
        hits.append(mk(rule, p, m.end(1), m.end(1), THIN, note="ACT 14.4.7a: thin space before M"))
    return hits


@handler("chem_state_symbols")
def chem_state_symbols(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\((aq|s|l|g)\)", roles=ROLES + ["table_cell"]):
        before = p.text[max(0, m.start() - 3):m.start()]
        if not re.search(r"[A-Za-z\d+−\-–)]\s?$", before):
            continue
        f = ctx.font(p.idx, m.start(), m.end())
        if f.get("subscript") or f.get("superscript"):
            hits.append(mk(rule, p, m.start(), m.end(), None,
                           fmt=[(m.start(), m.end(), {"subscript": False, "superscript": False})],
                           note="ACT 14.4.9a: state symbols on the line"))
    return hits


@handler("chem_delta")
def chem_delta(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"[∆△](?=\s?[A-Za-z])", roles=ROLES + ["table_cell", "equation"]):
        hits.append(mk(rule, p, m.start(), m.end(), "Δ", note="ACT 14.4.9b: capital Greek delta"))
    return hits


@handler("chem_methyl")
def chem_methyl(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\bMe(OH|CN|Cl|Br|I|NH2|COOH)\b", roles=ROLES + ["table_cell"]):
        new = "CH3" + m.group(1)
        hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM, new_fmt=[(2, 1, {"subscript": True})],
                       note="ACT 14.4.14: CH3 instead of Me"))
    return hits


CATIONS = r"(sodium|potassium|calcium|magnesium|ammonium|lithium|iron|ferric|ferrous|copper|cupric|zinc|silver|aluminum|aluminium|hydrogen|barium|nickel|cobalt|manganese|lead|chromium)"
ANIONS = r"(chloride|hydroxide|sulfate|sulphate|nitrate|carbonate|bicarbonate|phosphate|oxide|bromide|iodide|fluoride|acetate|perchlorate|permanganate|sulfide|cyanide|peroxide|chlorate|hypochlorite|dichromate|persulfate|oxalate|citrate|borohydride)"


@handler("chem_inorganic_names")
def chem_inorganic_names(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b" + CATIONS + r"-" + ANIONS + r"\b", roles=ROLES, flags=re.I):
        hits.append(mk(rule, p, m.end(1), m.start(2), " ", note="ACT 14.4.2: inorganic compound names not hyphenated"))
    return hits


LOCANT_AUTO = r"cis|trans|tert|sec|meso"
LOCANT_CONFIRM = r"N|O|S|o|m|p|n|syn|anti|endo|exo|gem|vic"
CHEM_TAIL = r"(?:[a-z]*(?:ene|ane|yne|ol|al|one|ine|ide|ate|ite|yl|ic acid|amine|amide|phenol|benzene|toluene|xylene|cresol|aniline|butyl|methyl|ethyl|propyl|acid|ether|ester))"


@handler("chem_locants")
def chem_locants(ctx, rule):
    hits = []
    rx = re.compile(r"(?<![\w\-])(" + LOCANT_AUTO + r")-(?=[\w(\[])")
    for p, m in finditer(ctx, rule, rx, roles=ROLES + ["table_cell"]):
        if ctx.font(p.idx, m.start(1), m.end(1)).get("italic"):
            continue
        hits.append(mk(rule, p, m.start(1), m.end(1), None, fmt=[(m.start(1), m.end(1), {"italic": True})],
                       note="ACT 14.4.4d: italic locant prefix"))
    rx = re.compile(r"(?<![\w\-])(" + LOCANT_CONFIRM + r")-(?=\d*[\w(]*" + CHEM_TAIL + r"\b)")
    for p, m in finditer(ctx, rule, rx, roles=ROLES + ["table_cell"]):
        tail = p.text[m.end():m.end() + 12].lower()
        if tail.startswith(("type", "doped", "channel", "junction", "n ", "i-n", "dimensional")):
            continue
        if ctx.font(p.idx, m.start(1), m.end(1)).get("italic"):
            continue
        hits.append(mk(rule, p, m.start(1), m.end(1), None, mode=CONFIRM, fmt=[(m.start(1), m.end(1), {"italic": True})],
                       note="ACT 14.4.4b/d: italic locant"))
    return hits


@handler("chem_primes")
def chem_primes(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=\d)['’](?=[,\-‐]|\d)", roles=ROLES + ["table_cell"]):
        hits.append(mk(rule, p, m.start(), m.end(), "′", note="prime symbol in chemical names (style sheet)"))
    return hits


@handler("chem_polymers")
def chem_polymers(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\bpoly[-\s](?=[a-z]{4,}\b)", roles=ROLES):
        hits.append(mk(rule, p, m.start() + 4, m.end(), "", note="ACT 14.4.6a: poly closed up"))
    for p, m in finditer(ctx, rule, r"\bpoly\s+(vinyl\s+\w+|methyl\s+methacrylate|ethylene\s+\w+|vinylidene\s+\w+|lactic\s+acid|acrylic\s+acid)\b", roles=ROLES):
        hits.append(mk(rule, p, m.start(), m.end(), f"poly({m.group(1)})", mode=CONFIRM,
                       note="ACT 14.4.6a: parentheses for complex polymer names"))
    return hits


# ---------------------------------------------------------------- spacing in reaction equations (14.4 / style)
_ARROWS = "⇌⇄→⟶↔⇋⟷⇆⟵←"
_STATE = r"\((?:aq|s|l|g)\)"


def _is_reaction(p):
    t = p.text
    if not any(a in t for a in _ARROWS):
        return False
    if p.role in ("table_cell", "equation"):
        return True
    # a short line that is only an equation (no running prose)
    return len(t) < 160 and len(re.findall(r"\b[a-z]{4,}\b", t)) <= 1


def _normalize_reaction(t):
    s = t
    # state symbol closed up to its species: "Cu2+ (aq)" -> "Cu2+(aq)", "½H2 (g)" -> "½H2(g)"
    s = re.sub(r"(?<=[A-Za-z\d+\-−\])])[ \u00a0\u2009]+(?=" + _STATE + ")", "", s)
    # no space inside a formula: "H2 O(l)" -> "H2O(l)"
    s = re.sub(r"(?:(?<=[A-Z]\d)|(?<=[A-Z][a-z]\d))[ \u00a0\u2009]+(?=[A-Z][a-z]?(?:\d|\(|[A-Z]|$))", "", s)
    # one space around reaction arrows
    s = re.sub(r"[ \u00a0\u2009]*([" + _ARROWS + r"])[ \u00a0\u2009]*", r" \1 ", s)
    # '+' between species (not a charge): after ')' / a space / another '+', before a species
    out = []
    n = len(s)
    for i, ch in enumerate(s):
        if ch == "+":
            prev = s[i - 1] if i else ""
            j = i + 1
            while j < n and s[j] in " \u00a0\u2009":
                j += 1
            nxt = s[j] if j < n else ""
            k = i - 1
            while k >= 0 and s[k] in " \u00a0\u2009":
                k -= 1
            prev_ns = s[k] if k >= 0 else ""
            operator = bool(nxt) and not re.match(_STATE, s[j:]) and (nxt.isalnum() or nxt in "½(") and (
                prev == ")" or prev in " \u00a0\u2009" or prev == "+" or prev_ns == ")")
            if operator:
                while out and out[-1] in " \u00a0\u2009":
                    out.pop()
                out.append(" + ")
                # skip following spaces
                continue
        if ch in " \u00a0\u2009" and out and out[-1].endswith(" + "):
            continue
        out.append(ch)
    s = "".join(out)
    s = re.sub(r" {2,}", " ", s).strip(" ")
    return s


@handler("chem_equation_spacing")
def chem_equation_spacing(ctx, rule):
    """Consistent spacing in reaction equations: 'Li+(aq)+e−⇌ Li(s)' -> 'Li+(aq) + e− ⇌ Li(s)'."""
    import difflib
    hits = []
    for p in paras(ctx, rule, roles=ROLES + ["table_cell", "equation", "text"]):
        if not _is_reaction(p):
            continue
        t = p.text
        lead = len(t) - len(t.lstrip())
        tail = len(t.rstrip())
        core = t[lead:tail]
        new = _normalize_reaction(core)
        if new == core:
            continue
        for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, core, new, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            old_seg, new_seg = core[a1:a2], new[b1:b2]
            if old_seg.strip() or new_seg.strip():
                continue                     # whitespace-only edits, never touch the chemistry itself
            hits.append(mk(rule, p, lead + a1, lead + a2, new_seg, note="spacing in a reaction equation"))
    return hits

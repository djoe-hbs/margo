"""Styling inside Word equations (OMML), ACT 14.1 / 14.4:

- single Latin letters (variables) and lowercase Greek letters are italic;
- words and abbreviations are roman (rate, max, ln, exp) – also as sub/superscripts (ACT 14.1.6a);
- most single-letter sub/superscripts are roman (14.1.6b), except running indices (i, j, k, m, n …);
- element symbols, molecules and ions are roman (14.4.1): everything in a reaction equation except
  stoichiometric variables (n, x, y, z), and chemical formulas used as subscripts (M with subscript MnO2);
- uppercase Greek and π are roman;
- a full stop used as a multiplication sign between variables becomes a centred dot (I.d -> I·d);
- reaction equations: an element on the right-hand side that is missing from the left raises an author query
  (Mn^n+ + ne− -> M  =>  "should M be Mn?").

The equations come from the Word bridge (ctx.equations()); offline snapshots have none, so these rules
do nothing there. Changes are applied as tracked replacements of the affected text run (runner/_apply_eq)."""
from __future__ import annotations

import re
import unicodedata

from core import FLAG, Hit
from engine import handler, mk
from rules.chemistry import ELEMENTS, parse_formula

ARROWS = "→⇌⇄⟶↔⇋⟷⇆⟵←⇀↽"
FUNCS = {"rate", "max", "min", "exp", "ln", "log", "lg", "sin", "cos", "tan", "cot", "sec", "csc", "sinh", "cosh",
         "tanh", "arcsin", "arccos", "arctan", "lim", "det", "mod", "const", "tr", "Re", "Im", "sgn", "erf", "erfc",
         "eff", "tot", "total", "avg", "ref", "obs", "calc", "theor", "th", "exp", "cell", "eq", "opt", "app", "act",
         "ox", "red", "rev", "irr", "diff", "conv", "in", "out", "sat", "liq", "sol", "aq", "ads", "des", "an", "cat",
         "where", "and", "for", "if", "otherwise", "pH", "pKa", "pOH"}
RUNNING_INDEX = set("ijkmnpqrtxyz")
REACTION_VARS = set("nxyzm")
STATE = {"aq", "s", "l", "g"}


def _plain(ch):
    if ch == "ℎ":
        return "h"
    cp = ord(ch)
    if 0x1D400 <= cp <= 0x1D7FF:
        return unicodedata.normalize("NFKC", ch)
    return ch


def _italic(ch):
    if ch == "ℎ":
        return True
    cp = ord(ch)
    return 0x1D400 <= cp <= 0x1D7FF and "ITALIC" in unicodedata.name(ch, "")


def _is_greek(ch):
    return "Ͱ" <= ch <= "Ͽ"


def _decode(disp):
    chars = list(disp)
    return "".join(_plain(c) for c in chars), [(_italic(c) if _plain(c).isalpha() else None) for c in chars]


def _is_reaction(eq, row):
    text = "".join(_decode(lf["disp"])[0] for lf in eq["leaves"] if lf["row"] == row)
    return any(a in text for a in ARROWS)


def _chemical_run(run):
    els = parse_formula(run)
    return els is not None


def _desired(plain, role, reaction):
    """Per character: True (italic), False (roman) or None (leave as it is)."""
    want = [None] * len(plain)
    for m in re.finditer(r"[A-Za-z]+|[Ͱ-Ͽ]", plain):
        s, e, run = m.start(), m.end(), m.group(0)
        if _is_greek(run):
            if run == "π" or run.isupper():
                want[s] = False
            elif run.islower() and run != "µ":
                want[s] = True
            continue
        if reaction:
            if run in STATE:
                want[s:e] = [False] * (e - s)
            elif run[0].isupper() and _chemical_run(run):
                want[s:e] = [False] * (e - s)
            elif run.islower():
                for k, c in enumerate(run):
                    if c == "e":
                        want[s + k] = False            # electron
                    elif c in REACTION_VARS:
                        want[s + k] = True             # stoichiometric variable
            continue
        if role in ("sub", "sup"):
            if len(run) >= 2:
                want[s:e] = [False] * (e - s)          # word / abbreviation / formula subscript: roman
            elif run.lower() not in RUNNING_INDEX and not run.isupper():
                want[s] = False                        # single-letter label (a = anode, c = cathode): roman
            continue
        # base text of a mathematical equation
        if len(run) == 1:
            continue                                   # variables keep their italic
        if run in FUNCS or (run.islower() and len(run) >= 4):
            want[s:e] = [False] * (e - s)
        elif run[0].isupper() and _chemical_run(run) and re.search(r"[A-Z][a-z]", run):
            want[s:e] = [False] * (e - s)              # MnO2, Fe: chemical formula in a formula
    return want


_DOT = re.compile(r"\.")


def _row_text(items):
    """Join the text runs of one equation line: a formula is often split over several runs (M + n^(n+),
    H + subscript 2), so a reaction is read as one string. Superscripts (charges) are set apart by a space.
    items: [(leaf_index, leaf)]. Returns (text, owners) where owners[i] = (leaf_index, char_index) or None."""
    chars, owners, prev = [], [], None
    for li, lf in items:
        plain = _decode(lf["disp"])[0]
        if chars and (lf["role"] == "sup" or prev == "sup"):
            chars.append(" ")
            owners.append(None)
        for k, ch in enumerate(plain):
            chars.append(ch)
            owners.append((li, k))
        prev = lf["role"]
    return "".join(chars), owners


def _reaction_wants(eq):
    """Per leaf index: desired italic list, for every leaf on a reaction line."""
    out = {}
    rows = {}
    for li, lf in enumerate(eq["leaves"]):
        rows.setdefault(lf["row"], []).append((li, lf))
    for row, items in rows.items():
        text, owners = _row_text(items)
        if not any(a in text for a in ARROWS):
            continue
        want = _desired(text, "base", True)
        for (li, lf) in items:
            out[li] = [None] * len(_decode(lf["disp"])[0])
        for w, o in zip(want, owners):
            if o is not None:
                out[o[0]][o[1]] = w
    return out


@handler("eq_style")
def eq_style(ctx, rule):
    hits = []
    for eq in ctx.equations():
        p = ctx.snap.paras[eq["para"]]
        leaves = eq["leaves"]
        reaction_wants = _reaction_wants(eq)
        for li, lf in enumerate(leaves):
            disp = lf["disp"]
            if not disp:
                continue
            plain, cur = _decode(disp)
            reaction = li in reaction_wants
            want = reaction_wants[li] if reaction else _desired(plain, lf["role"], False)
            new_plain = plain
            notes = []
            if not reaction:
                prev_c = _decode(leaves[li - 1]["disp"])[0][-1:] if li > 0 else ""
                next_c = _decode(leaves[li + 1]["disp"])[0][:1] if li + 1 < len(leaves) else ""
                chars = list(plain)
                for m in _DOT.finditer(plain):
                    k = m.start()
                    left = plain[k - 1] if k > 0 else prev_c
                    right = plain[k + 1] if k + 1 < len(plain) else next_c
                    if left.isalpha() and right.isalpha():
                        chars[k] = "·"
                if chars != list(plain):
                    new_plain = "".join(chars)
                    notes.append("multiplication dot (·) instead of a full stop")
            final = [w if w is not None else c for w, c in zip(want, cur)]
            changed_style = [i for i, (w, c) in enumerate(zip(want, cur)) if w is not None and c is not None and w != c]
            if not changed_style and new_plain == plain:
                continue
            if changed_style:
                roman = "".join(plain[i] for i in changed_style if not final[i])
                ital = "".join(plain[i] for i in changed_style if final[i])
                if roman:
                    notes.append(f"roman: {roman}")
                if ital:
                    notes.append(f"italic: {ital}")
            s, e = eq["s"], max(eq["e"], eq["s"])
            h = Hit(rule.id, p.idx, s, e, p.text[s:e], None, rule.mode,
                    note="Equation – " + "; ".join(notes) + f" (in “{plain}”)")
            h.eq = {"start": lf["start"], "end": lf["end"], "disp": disp, "plain": new_plain,
                    "italic": final, "label": plain, "new_label": new_plain}
            hits.append(h)
    return hits


# ------------------------------------------------------------------ line breaks in long displayed equations
OPERATORS = "=<>+\u2212\u00d7-\u2264\u2265\u2248\u2260\u00b1"


def next_break(points):
    """Where the first badly placed line break should go instead.

    points, in order: {"pos", "x", "y", "op": operation symbol outside brackets and fractions, "bracket": it follows a
    closing bracket, "unary": it follows another symbol, "starts": it is the first thing on its line}; the last point
    is the end of the equation. Returns the point to break before, or None if all is well or there is no good place."""
    left = min((q["x"] for q in points), default=0)
    width = max((q["x"] for q in points), default=0) - left
    line = 0
    for i in range(1, len(points)):
        a, b = points[i - 1], points[i]
        if b["x"] >= a["x"] and abs(b["y"] - a["y"]) <= 5:
            continue
        # a new line begins at or before b
        good = b["starts"] and b["op"]
        if not (good and b["bracket"]):
            here = [q for q in points[line:i] if q["op"] and not q["unary"] and not q["starts"]]
            best = [q for q in here if q["bracket"] and q["x"] - left >= .35 * width]
            if best:
                return best[-1]
            if not good:
                late = [q for q in here if q["x"] - left >= .35 * width]
                if late:
                    return late[-1]
        line = i
    return None


@handler("eq_breaks")
def eq_breaks(ctx, rule):
    hits = []
    for eq in ctx.long_equations():
        p = ctx.snap.paras[eq["para"]]
        h = mk(rule, p, eq["s"], max(eq["e"], eq["s"]), None,
               note="Equation \u2013 line break before an operation symbol (Word doesn't track this)")
        h.eq = eq
        hits.append(h)
    return hits


def _elements(text):
    """Element-like symbols in a reaction side: (known element symbols, unknown capitals)."""
    known, unknown = [], []
    for m in re.finditer(r"[A-Z][a-z]?", text):
        sym = m.group(0)
        if sym in ELEMENTS:
            known.append(sym)
        elif sym[0] in ELEMENTS and len(sym) == 2:
            known.append(sym[0])
        else:
            unknown.append(sym)
    return known, unknown


@handler("eq_balance")
def eq_balance(ctx, rule):
    hits = []
    for eq in ctx.equations():
        p = ctx.snap.paras[eq["para"]]
        rows = sorted({lf["row"] for lf in eq["leaves"]})
        for row in rows:
            # charges and oxidation numbers (superscripts) don't count
            text = _row_text([(li, lf) for li, lf in enumerate(eq["leaves"])
                              if lf["row"] == row and lf["role"] != "sup"])[0]
            m = re.search("[" + ARROWS + "]", text)
            if not m:
                continue
            left, right = text[:m.start()], text[m.end():]
            lk, _lu = _elements(left)
            rk, ru = _elements(right)
            problems = [s for s in ru] + [s for s in rk if s not in lk]
            if not problems or not lk:
                continue
            sym = problems[0]
            cand = [x for x in dict.fromkeys(lk) if x.startswith(sym[0]) and x != sym]
            hint = f" Should it be “{cand[0]}”?" if cand else ""
            q = (f"AU: “{sym}” on the right-hand side of this reaction does not appear on the left-hand side.{hint} "
                 f"Please check.")
            s, e = eq["s"], max(eq["e"], eq["s"] + 1)
            hits.append(mk(rule, p, s, min(e, len(p.text)), None, mode=FLAG, query=q,
                           note="reaction: element on the right not on the left"))
            break
    return hits

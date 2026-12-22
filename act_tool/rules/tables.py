"""ACT 9.12: a unit conversion in a table belongs in a table footnote that is linked to the unit."""
import re
from dataclasses import dataclass, field

from core import CONFIRM, FLAG, in_locked
from engine import handler, mk
from rules.numbers import SINGLE_UNITS, units

MORE_UNITS = ["cal", "kcal", "Cal", "Btu", "BTU", "erg", "lb", "lbs", "oz", "in", "in.", "ft", "yd", "mi", "mile", "psi", "atm", "Torr", "torr",
              "mmHg", "mm Hg", "dyn", "gal", "ha", "acre", "t", "h", "d", "yr", "cP", "Gy", "Sv", "Ci", "Bq", "Å", "dm", "hPa", "MJ", "GJ", "L", "l"]
SP = r"[\s\u00a0\u2009\u202f]"
NUM = rf"\d[\d.,]*(?:(?:{SP}\d{{3}})+(?!\d))?(?:\.\d+)?(?:{SP}?[×x]{SP}?10{SP}?[−–-]?\d+)?"
UP = "ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖ"
MARK = r"(?:\(?[a-z]\)?|[" + UP + r"]|\d|[*†‡§¶#])"


def _patterns(ctx):
    if "conv_rx" not in ctx.cache:
        us = sorted(set(units(ctx) + SINGLE_UNITS + MORE_UNITS), key=len, reverse=True)
        one = "(?:" + "|".join(map(re.escape, us)) + r")(?:\^?[−–-]?[1-3])?(?![A-Za-z])"
        unit = rf"{one}(?:(?:/|{SP}|·){one})*"
        ctx.cache["conv_rx"] = (
            re.compile(rf"\b[Tt]o{SP}+convert{SP}+(?:from{SP}+)?(?P<x>{unit}){SP}+(?:in)?to{SP}+(?P<y>{unit})"
                       rf"\s*,?\s+(?:multiply|divide)(?:{SP}+[^\d.;]{{1,30}}?)?{SP}+by{SP}+(?P<k>{NUM})"),
            re.compile(rf"(?<![\w.,−–-])1{SP}?(?P<x>{unit}){SP}?(?:=|≈|equals|is{SP}equal{SP}to){SP}?(?P<k>{NUM}){SP}?(?P<y>{unit})"))
    return ctx.cache["conv_rx"]


def conversions(ctx, text):
    """[(start, end, x, y, factor, 'to'|'eq')] for statements that convert one unit into another"""
    out = []
    for kind, rx in zip(("to", "eq"), _patterns(ctx)):
        for m in rx.finditer(text):
            if m["x"] != m["y"]:
                k = m["k"].rstrip(".,")
                end = m.end() if kind == "eq" else m.start("k") + len(k)
                out.append((m.start(), end, m["x"], m["y"], k, kind))
    return sorted(out)


@dataclass
class Table:
    cells: list = field(default_factory=list)
    first: int = 0                # position in the paragraph list
    last: int = 0
    captions: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _tables(ctx, ps):
    out = []
    for n, p in enumerate(ps):
        if not p.in_table or not p.table:
            continue
        if p.table[1] == 0 and not p.text.strip():          # Word's end-of-row mark
            if out and p.table[0] == out[-1].cells[-1].table[0]:
                out[-1].last = n
            continue
        # a cell with several paragraphs interrupts the run of cells: a real new table starts at row 1, column 1
        if out and (p.table[0] == out[-1].cells[-1].table[0] or tuple(p.table[1:]) > tuple(out[-1].cells[-1].table[1:]) and n - out[-1].last < 12):
            out[-1].cells.append(p)
            out[-1].last = n
        else:
            out.append(Table([p], n, n))
    for t in out:
        for q in reversed(ps[max(0, t.first - 3):t.first]):
            if q.role in ("table_caption", "table_label") or re.match(r"Table\s*\d", q.text):
                t.captions.append(q)
            elif q.text.strip():
                break
        for q in ps[t.last + 1:t.last + 12]:
            if q.in_table or not (q.role == "table_note" or q.role in ("text", "other", "list") and _is_note(ctx, q.text)):
                break
            t.notes.append(q)
    return out


def _is_note(ctx, text):
    s = _lead(ctx, text)
    return bool(s) or bool(re.match(rf"(?:Notes?|Sources?|Abbreviations?):|[{UP}*†‡§]", text))


def _lead(ctx, text):
    """The mark in front of a note that starts with a conversion: (mark or '', where the statement starts), or None"""
    c = conversions(ctx, text)
    if not c:
        return None
    m = re.fullmatch(rf"\s*(?:({MARK})[.)]?{SP}*)?(?:Notes?:\s*)?", text[:c[0][0]])
    return (m.group(1) or "", c[0][0]) if m else None


def _find_unit(text, unit, skip=()):
    """Where the mark goes for this unit in a heading or cell, or None"""
    rx = rf"(?<![A-Za-z\d.])(?<![A-Za-z][-−–]){re.escape(unit)}(?![A-Za-z\d])"
    found = [m for m in re.finditer(rx, text) if not any(s < m.end() and m.start() < e for s, e in skip)]
    # a single letter can be a variable or a word: it must look like a unit
    good = [m for m in found if re.search(rf"[(\[/,]{SP}*$|\bin{SP}$", text[:m.start()]) or not text[:m.start()].strip()
            and not text[m.end():].strip()] or [m for m in found if re.search(rf"\d{SP}*$", text[:m.start()])] \
        or [m for m in found if len(unit) > 2]
    # after a number: "25J" is caught here because the first pattern excludes digits before the unit
    if not good:
        good = [m for m in re.finditer(rf"(?<=\d){re.escape(unit)}(?![A-Za-z\d])", text) if not any(s < m.end() and m.start() < e for s, e in skip)]
    if not good:
        return None
    m = good[0]
    rest = re.match(r"[^()\[\],;]*[)\]]", text[m.end():])
    whole = re.match(r"\s*(?:$|[)\],;])", text[m.end():])
    # part of a longer unit (J mol−1), or an exponent before the mark (cm2): put it after the bracket
    return m.end() + rest.end() if rest and (not whole or unit[-1:].isdigit()) else m.end()


def _cut(text, s, e):
    """The stretch to delete so that nothing is left over from the statement"""
    while e < len(text) and text[e] in ". " and not text[e + 1:].strip(" ).]"):
        e += 1
    a, z = len(text[:s].rstrip()), e + len(text[e:]) - len(text[e:].lstrip())
    if a and z < len(text) and text[a - 1] + text[z] in ("()", "[]"):
        return len(text[:a - 1].rstrip()), z + 1
    if a and text[a - 1] in ";,:":
        return a - 1, e
    if text[a - 1:a] in ("(", "[") or not a:
        return s, z + len(re.match(r"[;,.]?\s*", text[z:]).group(0))
    m = re.match(r"\s*\.", text[e:])
    return a, e + (m.end() if m and text[a - 1] == "." else 0)


def _hit(rule, p, edits, note):
    """One change for all edits of a paragraph. edits: [(start, end, new, is_mark)]"""
    edits.sort(key=lambda x: (x[0], x[1]))
    s, e = edits[0][0], max(x[1] for x in edits)
    new, fmt, at = "", [], s
    for a, z, t, mark in edits:
        new += p.text[at:a]
        if mark:
            fmt.append((len(new), len(t), {"superscript": True}))
        new += t
        at = max(at, z)
    return mk(rule, p, s, e, new, mode=CONFIRM, new_fmt=fmt, note=note)


@handler("table_conversions")
def table_conversions(ctx, rule):
    ps = ctx.snap.paras
    hits = []
    for t in _tables(ctx, ps):
        if any(conversions(ctx, p.text) for p in t.cells + t.captions + t.notes):
            hits += _one_table(ctx, rule, ps, t)
    return hits


def _one_table(ctx, rule, ps, t):
    top = t.cells[0].table[1]
    head = [c for c in t.cells if c.table[1] == top]
    marks = {}                                              # raised single letters in the table: {letter: paragraphs}
    own = {p.idx: p for p in t.cells + t.captions}
    for i, s, e, _ in ctx.formatted("superscript"):
        x = own[i].text[s:e].strip() if i in own else ""
        for ch in x.split(",") if re.fullmatch(r"[a-z*†‡§](?:,[a-z*†‡§])*", x) else [x] if re.fullmatch(r"\d", x) else []:
            marks.setdefault(ch, set()).add(i)
    for p in own.values():
        for ch in p.text:
            if ch in UP:
                marks.setdefault("abcdefghijklmnop"[UP.index(ch)], set()).add(p.idx)

    def plain(m):
        m = m.strip("()")
        return "abcdefghijklmnop"[UP.index(m)] if m and m in UP else m
    used = {x for x in marks if x.isalpha()}
    numbers = []
    for q in t.notes:
        if (_lead(ctx, q.text) or ("x",))[0] == "":
            continue                                        # "1 cal = …": the 1 is not a mark
        m = re.match(rf"\s*({MARK})(?:[.)]|{SP}|(?=[A-Z\d]))", q.text)
        if m and (plain(m[1]).isdigit() or m[1] in UP or m[1][0] == "(" or plain(m[1]) in marks or _lead(ctx, q.text)):
            used.add(plain(m[1]))
            numbers.append(plain(m[1]).isdigit())

    def fresh():
        pool = "123456789" if numbers and all(numbers) else "abcdefghijklmnopqrstuvwxyz"
        m = next((c for c in pool if c not in used), "*")
        used.add(m)
        return m

    edits, new_notes, hits, known = {}, [], [], {}
    stmts = {p.idx: conversions(ctx, p.text) for p in own.values()}

    def link(units_, mark, src=None):
        """Put the mark after the first of these units that the table shows. Returns that unit, or None."""
        def where(p, u):
            return _find_unit(p.text, u, [(s, e) for s, e, *_ in stmts.get(p.idx, [])])
        for u in units_:
            places = [src] if src and src.in_table and where(src, u) is not None else [c for c in head if where(c, u) is not None]
            places = places or [c for c in t.cells if where(c, u) is not None][:1]
            for c in places:
                k = where(c, u)
                e = edits.setdefault(c.idx, [])
                if not any(x[3] and x[0] == k and x[2] == mark for x in e):
                    if any(x[3] and x[0] == k for x in e):
                        mark = "," + mark
                    e.append((k, k, mark, True))
            if places:
                return u
        return None

    def ask(p, s, e, unit):
        hits.append(mk(rule, p, s, e, None, mode=FLAG,
                       query=f"AU: This unit conversion belongs in a table footnote linked to the unit, but “{unit}” was not found in the "
                             "column headings or the table body. Which entry does it refer to?"))

    # notes first: a conversion that is already in a footnote only needs its link
    last = t.cells[-1]
    whole = [c for c in t.cells if c.table[1] == last.table[1] and _lead(ctx, c.text) and c.table[1] != top]
    for q in t.notes + whole:
        lead = _lead(ctx, q.text)
        if not lead:
            for s, e, x, y, k, kind in conversions(ctx, q.text):
                known.setdefault((frozenset((x, y)), k), None)
            continue
        mark, at = lead
        s, e, x, y, k, kind = conversions(ctx, q.text)[0]
        if q in whole:
            stmts[q.idx] = [(0, len(q.text))]
        m = plain(mark) or fresh()
        known[(frozenset((x, y)), k)] = m
        if m in marks and marks[m] - {q.idx}:
            continue
        if not link([x, y] if kind == "to" else [y, x], m):
            ask(q, s, e, x if kind == "to" else y)
        elif not mark:
            hits.append(_hit(rule, q, [(0, 0, m, True), (0, 0, " ", False)], "ACT 9.12: footnote mark for the unit conversion"))

    for p in own.values():
        for s, e, x, y, k, kind in [] if p in whole else stmts[p.idx]:
            key = (frozenset((x, y)), k)
            if key in known and known[key] is None:
                continue                                    # given in a general note as well: left to the editor
            old, m = key in known, known.get(key) or fresh()
            u = link([x, y] if kind == "to" else [y, x], m, p)
            if not u:
                ask(p, s, e, x if kind == "to" else y)
                continue
            known[key] = m
            a, z = _cut(p.text, s, e)
            edits.setdefault(p.idx, []).append((a, z, "", False))
            if not old:
                say = p.text[s:e] if kind == "to" else f"To convert {y} to {x}, divide by {k}" if u == y else f"To convert {x} to {y}, multiply by {k}"
                new_notes.append((m, "T" + say[1:].rstrip(".") + "."))

    after = t.notes[-1] if t.notes else ps[t.last + 1] if t.last + 1 < len(ps) else None
    if new_notes and after is None:
        return hits
    if any(in_locked(own[i], a, z) for i, ed in edits.items() for a, z, *_ in ed):      # all or nothing
        p = own[next(iter(edits))]
        return [mk(rule, p, 0, len(p.text), None, mode=FLAG,
                   query="AU: Please give the unit conversion in a table footnote that is linked to the unit.")]
    for i, ed in edits.items():
        cut = any(not x[3] for x in ed)
        hits.append(_hit(rule, own[i], ed, "ACT 9.12: unit conversion " + ("moved to a table footnote (if you reject this, reject the new footnote as well)"
                                                                         if cut else "– footnote mark after the unit")))
    if new_notes:
        style = next((q.style for q in t.notes[-1:] + [q for q in ps if q.role == "table_note"]
                      + [q for q in ps if q.role == "text" and not q.in_table]), "")
        end = len(after.text) if t.notes else 0
        h = mk(rule, after, end, end, None, mode=CONFIRM, note="ACT 9.12: table footnote with the unit conversion")
        h.append = [(style, f"{m} {txt}", (len(m), {"superscript": True})) for m, txt in new_notes]
        h.before = not t.notes
        hits.append(h)
    return hits

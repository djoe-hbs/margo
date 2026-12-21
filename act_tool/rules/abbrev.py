"""Abbreviations: the full form with the abbreviation at first use, the abbreviation alone after that.

    Chemical oxygen demand (COD) was high. ... the COD fell.

Each part of the chapter counts on its own: the abstract, and the main text. Captions, tables and headings may
repeat a full form, and are not changed; a definition there does not count for the main text. References and back
matter (acknowledgments, funding) are left alone.
"""
from __future__ import annotations

import re

from core import CONFIRM, back_matter
from engine import handler, mk

MINOR = {"of", "and", "the", "for", "in", "on", "to", "a", "an", "by", "with", "at", "from", "as", "or"}
SCOPES = {"text": "main text", "list": "main text", "abstract": "abstract"}
SENTENCE_START = re.compile(r"(?:^|[.!?]\s+|[.!?][”’)]\s+)$")


def _letters(abbr):
    """The letters the full form must spell: capitals and digits are kept, a lowercase letter inside the
    abbreviation (e.g. 'MnOx') makes it too unusual to guess."""
    return abbr.upper() if re.fullmatch(r"[A-Z0-9]+", abbr) else None


def _contrib(word, first):
    """Ways one word can add letters to the abbreviation: its initial, the initials of its hyphenated parts, or
    nothing for a minor word inside the phrase."""
    out = [word[0].upper()]
    parts = [x for x in re.split(r"[-–]", word) if x]
    if len(parts) > 1:
        out.append("".join(x[0].upper() for x in parts))
    if not first and word.lower() in MINOR:
        out.append("")
    return out


def full_form_before(text, end, abbr):
    """(start, full form) for the words ending at `end` whose initials spell `abbr`, shortest first; else None."""
    target = _letters(abbr)
    if not target or len(target) < 2:
        return None
    words = list(re.finditer(r"[A-Za-z][A-Za-z\-–']*", text[:end]))
    words = words[-(len(target) + 4):]
    if not words or text[words[-1].end():end].strip():
        return None
    for s in range(len(words) - 1, -1, -1):
        seq = words[s:]
        if any(text[a.end():b.start()].strip() for a, b in zip(seq, seq[1:])):
            continue                                   # punctuation between the words
        if _spells([w.group() for w in seq], target):
            if seq[0].group().lower() in MINOR:
                continue
            return seq[0].start(), text[seq[0].start():seq[-1].end()]
    return None


def _spells(words, target):
    def go(i, j):
        if i == len(words):
            return j == len(target)
        return any(target.startswith(c, j) and go(i + 1, j + len(c)) for c in _contrib(words[i], i == 0))
    return go(0, 0)


def _canonical(full, vocab, body):
    """The full form as it should read mid-sentence. 'Chemical Oxygen Demand' -> 'chemical oxygen demand' when the
    chapter writes those words in lower case; 'Chemical oxygen demand' at the start of a sentence -> 'chemical
    oxygen demand' unless the chapter capitalises that first word mid-sentence too (a name). Names keep capitals."""
    words = re.findall(r"[A-Za-z][A-Za-z']*", full)
    if any(w[0].isupper() for w in words[1:]):            # title case
        return full.lower() if all(w.lower() in vocab or w.lower() in MINOR for w in words) else full
    first = words[0]
    if first[0].isupper() and first[1:].islower() and not re.search(r"[a-z,;]\s" + re.escape(first) + r"\b", body):
        return first.lower() + full[len(first):]
    return full


@handler("abbrev_once")
def abbrev_once(ctx, rule):
    from rules.stylesheet import _vocab
    known = set(ctx.lex.list("known_abbrevs.txt"))
    skip = back_matter(ctx.snap)
    vocab = _vocab(ctx)
    body = "\n".join(p.text for p in ctx.snap.paras if p.role in SCOPES)
    # 1. every definition "full form (ABBR)" or "ABBR (full form)" in the chapter
    defs, full = [], {}
    for p in ctx.snap.paras:
        if p.idx in skip or not p.text:
            continue
        for m in re.finditer(r"\(([A-Z][A-Za-z0-9]{1,7}?)(s?)\)", p.text):
            got = full_form_before(p.text, m.start(), m.group(1)) if m.group(1) not in known else None
            if got:
                s, f = got
                if m.group(2) and f.endswith("s"):
                    f = f[:-1]                              # "demands (CODs)": the singular is the full form
                defs.append((p, s, m.end(), m.group(1), m.group(2), False))
                full.setdefault(m.group(1), _canonical(f, vocab, body))
        for m in re.finditer(r"(?<![\w\-/])([A-Z][A-Z0-9]{1,7}?)(s?) \(([a-z][^()]{3,80})\)", p.text):
            words = m.group(3).split()
            if m.group(1) not in known and _spells(words, _letters(m.group(1)) or "#"):
                defs.append((p, m.start(), m.end(), m.group(1), m.group(2), True))
                full.setdefault(m.group(1), m.group(3))
    if not full:
        return []
    def_spans = {}
    for p, s, e, a, _pl, _rev in defs:
        def_spans.setdefault(p.idx, []).append((s, e))

    def inside_def(p, s, e):
        return any(a <= s and e <= b for a, b in def_spans.get(p.idx, []))

    # 2. events in reading order, per scope
    hits = []
    for abbr, ff in full.items():
        ff_rx = re.compile(r"(?<![\w-])" + r"[\s ]+".join(map(re.escape, ff.split())) + r"(s?)(?![\w-])", re.I)
        tail_rx = re.compile(r"[\s ]+" + re.escape(abbr) + r"(s?)(?![\w\-/(])")
        events = {}                                     # scope -> [(para, start, end, kind, plural, full_end)]
        for p in ctx.snap.paras:
            scope = SCOPES.get(p.role)
            if scope is None or p.idx in skip or not p.text:
                continue
            ev, taken = [], []
            for d in defs:
                if d[0] is p and d[3] == abbr:
                    ev.append((p, d[1], d[2], "def", d[4], None))
            for m in ff_rx.finditer(p.text):
                if inside_def(p, m.start(), m.end()):
                    continue
                t = tail_rx.match(p.text, m.end())      # "chemical oxygen demand COD": no brackets
                if t:
                    ev.append((p, m.start(), t.end(), "both", m.group(1) or t.group(1), m.end()))
                    taken.append((m.start(), t.end()))
                else:
                    ev.append((p, m.start(), m.end(), "full", m.group(1), None))
            for m in re.finditer(r"(?<![\w\-/])" + re.escape(abbr) + r"(s?)(?![\w\-/])", p.text):
                if not inside_def(p, m.start(), m.end()) and not any(a <= m.start() < b for a, b in taken):
                    ev.append((p, m.start(), m.end(), "use", m.group(1), None))
            events.setdefault(scope, []).extend(sorted(ev, key=lambda x: (x[1], x[2])))
        for scope, ev in events.items():
            if all(x[3] == "full" for x in ev):
                continue                                # the abbreviation is never used here: nothing to do
            for n, (p, s, e, kind, plural, fe) in enumerate(ev):
                start = bool(SENTENCE_START.search(p.text[:s]))
                if n == 0:                              # the first mention carries the definition
                    if kind == "def":
                        continue
                    if kind == "use":
                        f = ff[0].upper() + ff[1:] if start else ff
                        new, why = f"{f}{plural} ({abbr}{plural})", "give the full form here"
                    elif kind == "full":
                        new, why = f"{p.text[s:e]} ({abbr}{plural})", "add the abbreviation to the full form here"
                    else:
                        new, why = f"{p.text[s:fe]} ({abbr}{plural})", "put the abbreviation in parentheses"
                    hits.append(mk(rule, p, s, e, new, mode=CONFIRM, note=f"first “{abbr}” in the {scope}: {why}"))
                    continue
                if kind in ("def", "both"):             # defined again
                    hits.append(mk(rule, p, s, e, abbr + plural, mode=CONFIRM,
                                   note=f"“{abbr}” is already defined earlier in the {scope}: use the abbreviation"))
                elif kind == "full":                    # full form written out again
                    h = mk(rule, p, s, e, abbr + plural, mode=CONFIRM,
                           note=f"“{abbr}” is defined earlier in the {scope}: use the abbreviation"
                                + (" (start of a sentence: keep the full form if you prefer)" if start else ""))
                    h.unsure = start                    # the validation report leaves this to a person
                    hits.append(h)
    return hits

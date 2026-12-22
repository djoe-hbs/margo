"""ACT 14.5 life sciences: italic binomials, genus abbreviation after first mention, roman sp./spp."""
import re

from core import AUTO, CONFIRM, THIN
from engine import BODY_ROLES, finditer, handler, mk

NOT_SPECIES = {"and", "or", "is", "was", "were", "are", "cells", "cell", "strain", "strains", "species", "sp", "spp",
               "culture", "cultures", "growth", "biofilm", "biofilms", "bacteria", "the", "in", "on", "with", "of"}


@handler("binomial_italic")
def binomial_italic(ctx, rule):
    genera = ctx.lex.list("genera.txt")
    if not genera:
        return []
    rx = re.compile(r"\b(" + "|".join(map(re.escape, genera)) + r")\s+([a-z]{3,})\b")
    hits = []
    seen = {}
    for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES + ["heading", "reference"]):
        if m.group(2) in NOT_SPECIES:
            continue
        seen.setdefault(m.group(1)[0] + ". " + m.group(2), True)
        if ctx.font(p.idx, m.start(), m.end()).get("italic") is not True:
            hits.append(mk(rule, p, m.start(), m.end(), None, fmt=[(m.start(), m.end(), {"italic": True})],
                           note="ACT 14.5.9: genus and species in italic"))
    rx2 = re.compile(r"\b([A-Z])\.[\s\u2009]?([a-z]{3,})\b")
    for p, m in finditer(ctx, rule, rx2, roles=BODY_ROLES + ["heading"]):
        key = m.group(1) + ". " + m.group(2)
        if key in seen and ctx.font(p.idx, m.start(), m.end()).get("italic") is not True:
            hits.append(mk(rule, p, m.start(), m.end(), None, fmt=[(m.start(), m.end(), {"italic": True})],
                           note="ACT 14.5.9: abbreviated binomial in italic"))
    for p, m in finditer(ctx, rule, r"\b(spp?\.|ssp\.|var\.|cv\.)", roles=BODY_ROLES):
        if ctx.font(p.idx, m.start(), m.end()).get("italic") is True:
            hits.append(mk(rule, p, m.start(), m.end(), None, fmt=[(m.start(), m.end(), {"italic": False})],
                           note="ACT 14.5.10: modifiers in roman"))
    return hits


def _derived_words(ctx):
    """lower-case derived word -> taxon: the list, plus regular forms of the families named in this document
    (Libellulidae -> libellulid, libellulids; Felinae -> feline; Cactaceae -> cactaceous)."""
    out = {}
    for word, taxon in ctx.lex.map("derived_taxa.tsv").items():
        w = word.replace("(s)", "")
        out[w] = taxon
        if w != word:
            out[w + "s"] = taxon
    for p in ctx.snap.paras:
        for m in re.finditer(r"\b([A-Z][a-z]{3,})(idae|inae|aceae)\b", p.text):
            stem, end = m[1].lower(), m[2]
            for form in {"idae": ("id", "ids"), "inae": ("ine", "ines"), "aceae": ("aceous",)}[end]:
                out.setdefault(stem + form, m[0])
    return out


_STARTS = re.compile(r"(?:^|[.!?:]['\u2019\u201d\")\]]*\s+|^\s*\W?\w{1,3}[.)]\s+|[\u2022\u2013\u2014]\s*)['\u2018\u201c\"(\[]*$")
_CAP_WORD = re.compile(r"[A-Z][\w'\u2019-]*")


@handler("derived_taxa")
def derived_taxa(ctx, rule):
    """ACT 14.5.12: words derived from a genus or higher taxon are roman and lower case."""
    words = _derived_words(ctx)
    if not words:
        return []
    rx = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r")(?![\w])", re.I)
    italic = {}
    for pi, s, e, _x in sorted(ctx.formatted("italic"), key=lambda f: f[:3]):
        have = italic.setdefault(pi, [])
        if have and s <= have[-1][1]:
            have[-1][1] = max(e, have[-1][1])
        else:
            have.append([s, e])
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES + ["heading"]):
        s, e, w = m.start(), m.end(), m[0]
        note = f"ACT 14.5.12: derived from {words[w.lower()]}"
        fmt = []
        for a, b in italic.get(p.idx, []):
            if not (a < e and s < b):
                continue
            span = p.text[a:b].strip()
            if a >= s and b <= e or span.lower() == w.lower():
                fmt = [(max(a, s), min(b, e), {"italic": False})]
            elif len(span.split()) <= 3 and span[len(span.split()[0]):] == span[len(span.split()[0]):].lower() \
                    and p.text[s:e].strip() == span[:e - s]:
                fmt = [(a, b, {"italic": False})]          # streptococcal infection: the whole phrase
            # longer italic text is a title or emphasis: left alone
        new = None
        if w[0].isupper() and w[1:].islower() and p.role != "heading" and not _STARTS.search(p.text[:s]):
            before = re.search(r"([\w'\u2019-]+)\s+$", p.text[:s])
            after = re.match(r"[\s-]+([\w'\u2019-]+)", p.text[e:])
            # next to another capitalized word it is part of a name (Feline Research Trust, American Canine Society)
            first = before and _STARTS.search(p.text[:before.start()])
            name = after and _CAP_WORD.fullmatch(after[1]) or before and _CAP_WORD.fullmatch(before[1]) and not first
            if not name:
                new = w[0].lower()
        if new:
            hits.append(mk(rule, p, s, s + 1, new, note=note))
        if fmt:
            a, b, _f = fmt[0]
            hits.append(mk(rule, p, a, b, None, fmt=fmt, note=note + "; roman"))
    return hits


@handler("genus_abbreviation")
def genus_abbreviation(ctx, rule):
    genera = ctx.lex.list("genera.txt")
    if not genera:
        return []
    rx = re.compile(r"\b(" + "|".join(map(re.escape, genera)) + r")\s+([a-z]{3,})\b")
    first = set()
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract"]):
        if m.group(2) in NOT_SPECIES:
            continue
        key = (m.group(1), m.group(2))
        if key not in first:
            first.add(key)
            continue
        if m.start() == 0 or re.search(r"[.!?]\s*$", p.text[:m.start()]):
            continue  # full name at start of paragraphs/sentences
        new = m.group(1)[0] + "." + THIN + m.group(2)
        hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM, new_fmt=[(0, len(new), {"italic": True})],
                       note="ACT 14.5.11: abbreviate genus after first mention"))
    return hits

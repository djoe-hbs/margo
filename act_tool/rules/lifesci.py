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

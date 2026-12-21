"""ACT 3.x hyphens, en rules, em rules."""
import re

from core import AUTO, CONFIRM, EM, EN, NBSP, preserve_case
from engine import BODY_ROLES, finditer, handler, mk

AUTO_PREFIXES = ["non", "co", "counter", "multi", "inter", "intra", "sub", "super", "micro", "macro", "nano",
                 "bio", "mono", "poly", "ultra", "infra", "extra", "hyper", "pseudo", "mid", "mini", "socio",
                 "proto", "cyber"]
CONFIRM_PREFIXES = ["anti", "semi", "pre", "post", "re", "un", "de", "over", "under", "photo", "hydro", "thermo",
                    "electro", "tri", "bi", "trans", "meta", "neo"]
VOWELS = "aeiou"
ROLES = BODY_ROLES + ["heading", "keywords", "chapter_title"]


@handler("prefix_close")
def prefix_close(ctx, rule):
    keep = {w.lower() for w in ctx.lex.list("prefix_keep_hyphen.txt")}
    wl = {w.lower() for w in (ctx.profile.get("wordlist") or [])}
    pre = sorted(AUTO_PREFIXES + CONFIRM_PREFIXES, key=len, reverse=True)
    rx = re.compile(r"(?<![\w\-–)\]])((?i:" + "|".join(pre) + r"))-([a-z][a-z]+)(?![\w]|-\w)")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=ROLES):
        prefix, rest = m.group(1), m.group(2)
        word = m.group(0)
        if word.lower() in keep or word.lower() in wl:
            continue
        last, first = prefix[-1].lower(), rest[0].lower()
        if last == first and last in VOWELS and not (prefix.lower() == "co" and first == "o"):
            continue  # semi-infinite, anti-inflammatory, re-entry
        if prefix.lower() in ("re", "un") and rest.lower() in ("cover", "form", "sign", "press", "creation", "ionized", "ionised"):
            continue
        if prefix.lower() == "meta" and rest.lower() in ("analysis", "analyses"):
            continue
        mode = AUTO if prefix.lower() in AUTO_PREFIXES else CONFIRM
        hits.append(mk(rule, p, m.end(1), m.end(1) + 1, "", mode=mode,
                       note=f"ACT 3.2: close up prefix “{prefix}-”"))
    # headings in title case: "Non-Thermal" -> "Nonthermal"
    rx = re.compile(r"(?<![\w\-–)\]])((?:" + "|".join(p.capitalize() for p in pre) + r"))-([A-Z][a-z]{2,})(?![\w]|-\w)")
    for p, m in finditer(ctx, rule, rx, roles=["heading", "chapter_title"]):
        word = m.group(0)
        if word.lower() in keep or word.lower() in wl or m.group(1)[-1].lower() == m.group(2)[0].lower():
            continue
        hits.append(mk(rule, p, m.end(1), m.end(1) + 2, m.group(2)[0].lower(), mode=CONFIRM,
                       note=f"ACT 3.2: close up prefix “{m.group(1)}-” (heading)"))
    return hits


def _pairs(ctx):
    if "pairs" not in ctx.cache:
        ctx.cache["pairs"] = [ln.split() for ln in ctx.lex.list("en_dash_pairs.txt") if len(ln.split()) == 2]
    return ctx.cache["pairs"]


@handler("en_dash_pairs")
def en_dash_pairs(ctx, rule):
    hits = []
    for a, b in _pairs(ctx):
        rx = re.compile(r"\b(" + re.escape(a) + r")\s?[-‐]\s?(" + re.escape(b) + r")\b", re.I)
        for p, m in finditer(ctx, rule, rx, roles=ROLES):
            hits.append(mk(rule, p, m.end(1), m.start(2), EN, note="ACT 3.12: en rule links distinct items"))
    # two defined abbreviations joined by a hyphen: EC-EO
    rx = re.compile(r"(?<![\w\-])([A-Z]{2,5})[-‐]\s?([A-Z]{2,5})(?![\w\-])")
    for p, m in finditer(ctx, rule, rx, roles=ROLES):
        hits.append(mk(rule, p, m.end(1), m.start(2), EN, mode=CONFIRM,
                       note="ACT 3.12: en rule between two abbreviations"))
    return hits


COUNTRIES = ("India|China|Japan|Korea|Singapore|Germany|France|Italy|Spain|USA|UK|Canada|Australia|Brazil|Russia|"
             "Iran|Israel|Egypt|Turkey|Mexico|Sweden|Norway|Denmark|Finland|Netherlands|Belgium|Switzerland|Austria|"
             "Poland|Portugal|Greece|Malaysia|Thailand|Vietnam|Indonesia|Pakistan|Bangladesh|Africa|Europe|Asia|"
             "America|Taiwan|Ireland|Scotland|England|Wales|Chile|Argentina|Nigeria|Kenya")


@handler("country_pairs")
def country_pairs(ctx, rule):
    hits = []
    rx = re.compile(r"\b(" + COUNTRIES + r")(\)?)-(\(?)(" + COUNTRIES + r")\b")
    for p, m in finditer(ctx, rule, rx, roles=ROLES + ["corresp", "affiliation"]):
        hits.append(mk(rule, p, m.end(2), m.start(3), EN, note="ACT 3.12: en rule between countries/places"))
    return hits


@handler("eponyms")
def eponyms(ctx, rule):
    hits = []
    keep = []
    for ln in ctx.lex.list("eponyms.txt"):
        names = [n.replace("_", " ") for n in ln.split()]
        if len(names) == 1:
            keep.append(names[0])
            continue
        rx = re.compile(r"\b" + r"\s?[-‐]\s?".join(map(re.escape, names)) + r"\b")
        for p, m in finditer(ctx, rule, rx, roles=ROLES):
            new = EN.join(names)
            hits.append(mk(rule, p, m.start(), m.end(), new, note="ACT 3.13: en rule between two persons' names"))
    keys = (r"equations?|kinetics|models?|theory|theories|mechanisms?|plots?|isotherms?|relations?|relationships?|"
            r"reactions?|law|effects?|process|methods?|approach|cycles?|analysis|layers?|distributions?|"
            r"approximations?|formalism|expressions?|limits?|criterion|constants?|potentials?|slopes?|"
            r"transitions?|coefficients?|functionals?|rearrangements?|couplings?|synthesis")
    rx = re.compile(r"\b([A-Z][a-zà-ž]{2,})[-‐]([A-Z][a-zà-ž]{2,})\s+(" + keys + r")\b")
    covered = {(h.para, h.start) for h in hits}
    for p, m in finditer(ctx, rule, rx, roles=ROLES):
        if f"{m.group(1)}-{m.group(2)}" in [k.replace(" ", "-") for k in keep]:
            continue
        if (p.idx, m.start()) in covered:
            continue
        hits.append(mk(rule, p, m.end(1), m.start(2), EN, mode=CONFIRM,
                       note="ACT 3.13: two persons' names linked by an en rule (check it is not one double-barrelled name)"))
    return hits


@handler("em_dash")
def em_dash(ctx, rule):
    hits = []
    roles = ["text", "abstract", "list", "fig_caption", "table_caption"]
    for p, m in finditer(ctx, rule, r"\s*--\s*", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), EM, note="em rule, closed (style sheet)"))
    for p, m in finditer(ctx, rule, r"(?<=\w)\s+—\s+(?=\w)|(?<=\w)\s+—(?=\w)|(?<=\w)—\s+(?=\w)", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), EM, note="em rule closed up (style sheet)"))
    for p, m in finditer(ctx, rule, r"(?<=[A-Za-z,])\s+[-–]\s+(?=[A-Za-z])", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), EM, mode=CONFIRM,
                       note="parenthetical dash → closed em rule (style sheet)"))
    return hits

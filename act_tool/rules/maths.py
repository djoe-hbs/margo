"""ACT 14.1 maths/physics formatting (italic variables, roman uppercase Greek, roman word subscripts)."""
import re

from core import AUTO, CONFIRM, FLAG
from engine import BODY_ROLES, finditer, handler, mk, paras

UPPER_GREEK = "\u0393\u0394\u0398\u039b\u039e\u03a0\u03a3\u03a6\u03a8\u03a9"


@handler("upper_greek_roman")
def upper_greek_roman(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, "[" + UPPER_GREEK + "]", roles=BODY_ROLES + ["heading"]):
        if ctx.font(p.idx, m.start(), m.end()).get("italic") is True:
            hits.append(mk(rule, p, m.start(), m.end(), None, fmt=[(m.start(), m.end(), {"italic": False})],
                           note="ACT 14.1.1: uppercase Greek in roman"))
    return hits


@handler("where_variables_italic")
def where_variables_italic(ctx, rule):
    """In 'where X is the ...' explanations, single-letter variables are italic (ACT 14.1.1)."""
    hits = []
    rx = re.compile(r"(?:(?<=^where )|(?<=^Where )|(?<=, )|(?<=; )|(?<=and )|(?<= where ))"
                    r"([A-Za-z])(?=(?:[\d_]?|[a-z]?)\s*(?:,\s*[A-Za-z][\d]?\s*)*(?:and\s+[A-Za-z][\d]?\s+)?(?:is|are|denotes|represents)\b)")
    ps = ctx.snap.paras
    for p in paras(ctx, rule, roles=["text", "equation"]):
        if not re.match(r"\s*(where|Where)\b", p.text) and " where " not in p.text:
            continue
        for m in rx.finditer(p.text):
            ch = m.group(1)
            if ch in ("a", "A", "I") and p.text[m.end():m.end() + 1] == " " and ch == "a":
                continue
            if ctx.font(p.idx, m.start(1), m.end(1)).get("italic") is True:
                continue
            hits.append(mk(rule, p, m.start(1), m.end(1), None, mode=CONFIRM,
                           fmt=[(m.start(1), m.end(1), {"italic": True})],
                           note="ACT 14.1.1: single-letter variable in italic"))
    return hits


@handler("word_subscripts_roman")
def word_subscripts_roman(ctx, rule):
    hits = []
    for pi, s, e, props in ctx.formatted("subscript"):
        p = ctx.snap.paras[pi]
        txt = p.text[s:e]
        if len(re.findall(r"[A-Za-z]", txt)) >= 2 and props.get("italic") is True:
            hits.append(mk(rule, p, s, e, None, mode=CONFIRM, fmt=[(s, e, {"italic": False})],
                           note="ACT 14.1.6a: word/abbreviation subscripts in roman"))
    return hits

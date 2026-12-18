"""Chapter opener (style sheet): author line, affiliations, corresponding author, keywords."""
import re

from core import AUTO, CONFIRM, FLAG
from engine import finditer, handler, mk, paras


@handler("author_line")
def author_line(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["author"]):
        for m in re.finditer(r",?\s+and\s+(?=[A-Z])", p.text):
            hits.append(mk(rule, p, m.start(), m.end(), ", ", note="no “and” before the last author (style sheet)"))
    return hits


def _letter_to_num(s):
    return re.sub(r"[a-z]", lambda m: str(ord(m.group(0)) - 96), s)


@handler("author_superscripts")
def author_superscripts(ctx, rule):
    if ctx.p("opener.author_superscripts", "numeric") != "numeric":
        return []
    hits = []
    for p in paras(ctx, rule, roles=["author"]):
        # Kundu*a,b -> Kundu1,2*  ; Satheesana,b -> Satheesan1,2
        for m in re.finditer(r"(\*?)([a-h](?:,[a-h])*)(\*?)(?=,|\s|$)", p.text):
            s, e = m.start(2), m.end(2)
            f = ctx.font(p.idx, s, e)
            if not f.get("superscript"):
                continue
            new = _letter_to_num(m.group(2))
            if m.group(1):
                # move the corresponding-author asterisk after the numbers
                hits.append(mk(rule, p, m.start(1), m.end(2), new + "*", new_fmt=[(0, len(new) + 1, {"superscript": True})],
                               note="affiliation markers as numbers; * after them"))
            else:
                hits.append(mk(rule, p, s, e, new, new_fmt=[(0, len(new), {"superscript": True})],
                               note="affiliation markers as numbers (style sheet)"))
    for p in paras(ctx, rule, roles=["affiliation"]):
        m = re.match(r"^(\s*)([a-h])(\s?)(?=[A-Z])", p.text)
        if m:
            new = _letter_to_num(m.group(2))
            hits.append(mk(rule, p, m.start(2), m.end(3), new, new_fmt=[(0, len(new), {"superscript": True})],
                           note="affiliation marker as number"))
    return hits


@handler("affiliations")
def affiliations(ctx, rule):
    hits = []
    states_for = [s.lower() for s in (ctx.p("opener.affiliation_states_for") or [])]
    for p in paras(ctx, rule, roles=["affiliation"]):
        t = p.text.rstrip()
        if not ctx.p("opener.affiliation_end_period", False) and t.endswith("."):
            hits.append(mk(rule, p, len(t) - 1, len(t), "", note="no end period in affiliations"))
        country = t.rstrip(".").split(",")[-1].strip().lower()
        # alphanumeric or split postal code after the city: "Sampletown 012-3456, Japan"
        pc = re.search(r"\s\d{3,5}[-–]\d{3,4}(?=,\s*[A-Z][\w ]+\.?$)", t)
        if pc:
            hits.append(mk(rule, p, pc.start(), pc.end(), "", mode=CONFIRM, note="delete postal code"))
        # postal code (and state outside US/Canada/Australia)
        m = re.search(r"(\s?[-–]\s?\d{4,6}|,\s*\d{4,6})((?:,\s*[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)?)(?=,\s*[A-Z][\w ]+\.?$)", t)
        if pc:
            pass
        elif m and country not in states_for:
            hits.append(mk(rule, p, m.start(), m.end(), "", mode=CONFIRM,
                           note="delete postal code (and state outside US/Canada/Australia)"))
        elif m:
            hits.append(mk(rule, p, m.start(1), m.end(1), "", mode=CONFIRM, note="delete postal code"))
        m = re.search(r"\b\d{1,5}\s+[A-Z][a-z]+\s+(Street|St\.|Road|Rd\.|Avenue|Ave\.|Lane|Boulevard|Blvd\.)\s*,\s*", t)
        if m:
            hits.append(mk(rule, p, m.start(), m.end(), "", mode=CONFIRM, note="delete street details"))
    return hits


@handler("corresponding")
def corresponding(ctx, rule):
    label = ctx.p("opener.corresponding_label", "Corresponding author")
    hits = []
    for p in paras(ctx, rule, roles=["corresp", "affiliation", "author"]):
        m = re.match(r"^(\s*\*?\s*)(E-?mail|e-?mail|Email address(?:es)?|E-mail address(?:es)?)(\s*:)", p.text)
        if m:
            hits.append(mk(rule, p, m.start(2), m.end(2), label, note="“Corresponding author” label (style sheet)"))
    return hits


@handler("keywords")
def keywords(ctx, rule):
    sep = ctx.p("keywords.separator", "; ")
    cap = ctx.p("keywords.capitalize", True)
    endp = ctx.p("keywords.end_period", False)
    hits = []
    for p in paras(ctx, rule, roles=["keywords_title"]):
        m = re.search(r"\s*:\s*$", p.text)
        if m:
            hits.append(mk(rule, p, m.start(), m.end(), "", note="no colon after “Keywords”"))
    for p in paras(ctx, rule, roles=["keywords"]):
        t = p.text.rstrip()
        if sep.strip() == ";":
            for m in re.finditer(r"\s*,\s+", t):
                # don't split inside parentheses
                if t[:m.start()].count("(") > t[:m.start()].count(")"):
                    continue
                hits.append(mk(rule, p, m.start(), m.end(), sep, note="semicolon between keywords (style sheet)"))
        if cap:
            for m in re.finditer(r"(?:(?<=^)|(?<=[,;]\s))([a-z])(?=[a-z])", t):
                hits.append(mk(rule, p, m.start(1), m.end(1), m.group(1).upper(), note="keywords start with a capital"))
        if not endp and t.endswith("."):
            hits.append(mk(rule, p, len(t) - 1, len(t), "", note="no end period after keywords"))
    return hits

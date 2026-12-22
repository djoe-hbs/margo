"""Headings (7), figures (8), tables (9), lists (11), equations (14.2) and bracket checks."""
import re
from collections import defaultdict

from core import AUTO, CONFIRM, EN, FLAG, THIN, in_locked
from engine import BODY_ROLES, finditer, handler, mk, paras
from rules.numbers import SINGLE_UNITS, units

MINOR = {"a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "as", "at", "by", "in", "of", "off",
         "on", "per", "to", "up", "via", "vs", "vs.", "from", "into", "onto", "over", "with", "than", "upon",
         "down", "near", "past", "like", "out", "if", "is"}
ROMAN = re.compile(r"^(?=[MDCLXVI])M*(C[MD]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})$")
HEAD_ROLES = ["heading", "chapter_title"]


# ---------------------------------------------------------------- heading case
def _acronyms(ctx):
    if "acr" not in ctx.cache:
        acr = set(ctx.lex.list("known_abbrevs.txt"))
        for p in ctx.snap.paras:
            if p.role in ("text", "abstract", "fig_caption", "table_caption", "list"):
                acr.update(re.findall(r"\b([A-Z]{2,}[a-z]?s?)\b", p.text))
        ctx.cache["acr"] = acr
    return ctx.cache["acr"]


def title_case(text, ctx):
    """Return the title-cased heading text (number prefix untouched)."""
    m = re.match(r"^(\s*(?:\d+(?:\.\d+)*\.?|[A-Z]\.|Appendix\s+\w+)?\s*)", text)
    prefix, body = m.group(1), text[m.end():]
    letters = [c for c in body if c.isalpha()]
    all_caps = letters and sum(c.isupper() for c in letters) / len(letters) > 0.8
    acr = _acronyms(ctx)
    tokens = re.split(r"(\s+|-|–|—|/|:\s*)", body)
    out = []
    word_idx = [i for i, t in enumerate(tokens) if t and not re.fullmatch(r"\s+|-|–|—|/|:\s*", t)]
    first, last = (word_idx[0], word_idx[-1]) if word_idx else (-1, -1)
    prev_sep = ""
    for i, tok in enumerate(tokens):
        if not tok or re.fullmatch(r"\s+|-|–|—|/|:\s*", tok or ""):
            out.append(tok)
            if tok and tok.strip():
                prev_sep = tok.strip()
            continue
        core_m = re.match(r"^([(\[“\"']*)(.*?)([)\]”\"'.,;:]*)$", tok)
        lead, w, trail = core_m.groups()
        if all_caps:
            if w in acr or ROMAN.match(w) or re.search(r"\d", w) or len(w) <= 1 and w in ("A",) and False:
                new = w
            else:
                new = w.lower()
        else:
            new = w
        # words with internal caps or digits (pH, MnO2, iPhone) keep their form
        if re.search(r"[A-Z]", w[1:]) and not all_caps or re.search(r"\d", w):
            new = w
        elif prev_sep == "-" and i != first:
            new = new[:1].lower() + new[1:] if not (w[:1].isupper() and not all_caps and w.lower() not in MINOR and False) else new
            if not all_caps and w[:1].isupper() and _is_proper(w, ctx):
                new = w
        elif (i == first or i == last or prev_sep.startswith(":")) and new:
            new = new[:1].upper() + new[1:]
        elif new.lower() in MINOR and len(new) <= 4:
            new = new.lower()
        elif new:
            new = new[:1].upper() + new[1:]
        out.append(lead + new + trail)
        prev_sep = ""
    res = prefix + "".join(out)
    res = re.sub(r"[\s.]+$", "", res) if not res.rstrip().endswith("?") else res.rstrip()
    return res


def _is_proper(w, ctx):
    """A capitalized word that also appears capitalized mid-sentence in the body is probably a proper noun."""
    if "proper" not in ctx.cache:
        prop = set()
        for p in ctx.snap.paras:
            if p.role in ("text", "abstract"):
                prop.update(re.findall(r"(?<=[a-z,;] )([A-Z][a-z]+)\b", p.text))
        ctx.cache["proper"] = prop
    return w in ctx.cache["proper"]


@handler("heading_case")
def heading_case(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=HEAD_ROLES):
        old = p.text
        stripped = old.rstrip(" \t.")
        if not stripped.strip():
            continue
        new = title_case(stripped, ctx)
        # per-word hits (so Word shows small tracked changes)
        if new != stripped and len(new) == len(stripped):
            for m in re.finditer(r"\S+", stripped):
                a, b = m.start(), m.end()
                if stripped[a:b] != new[a:b]:
                    hits.append(mk(rule, p, a, b, new[a:b], note="heading title case (style sheet)"))
        elif new != stripped:
            hits.append(mk(rule, p, 0, len(stripped), new, note="heading title case (style sheet)"))
        if len(old) > len(stripped) and old[len(stripped):].strip(" \t"):
            hits.append(mk(rule, p, len(stripped), len(old.rstrip(" \t")), "", note="no end period in headings"))
    return hits


# ---------------------------------------------------------------- heading structure
def _numbered_headings(ctx):
    out = []
    for p in ctx.snap.paras:
        if p.role == "heading":
            m = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s+(.*)$", p.text)
            if m:
                out.append((p, m.group(1), m.group(2).strip()))
    return out


@handler("heading_structure")
def heading_structure(ctx, rule):
    hs = _numbered_headings(ctx)
    hits = []
    children = defaultdict(list)
    for p, num, title in hs:
        parent = num.rsplit(".", 1)[0] if "." in num else ""
        children[parent].append((p, num, title))
    nums = [n for _, n, _ in hs]
    for parent, kids in children.items():
        if parent and len(kids) == 1 and parent in nums:
            p, num, title = kids[0]
            q = (f"AU: Section {parent} has only one subsection ({num}). Please add another subsection "
                 f"or let us know if this heading can be removed.")
            hits.append(mk(rule, p, 0, len(p.text.rstrip()), None, mode=FLAG, query=q))
        # numbering sequence
        last = None
        for p, num, title in kids:
            n = int(num.rsplit(".", 1)[-1])
            if last is not None and n != last + 1:
                q = f"AU: Heading {num} does not follow {parent + '.' if parent else ''}{last} in sequence. Please check the numbering."
                hits.append(mk(rule, p, 0, len(num), None, mode=FLAG, query=q))
            last = n
        # parallel wording among siblings
        if len(kids) >= 3:
            starts = defaultdict(list)
            for p, num, title in kids:
                key = " ".join(title.split()[:2]).lower()
                starts[key].append((p, num, title))
            common = [k for k, v in starts.items() if len(v) >= 2 and k.split()[-1] in ("of", "on", "for", "in")]
            for key in common:
                for p, num, title in kids:
                    if " ".join(title.split()[:2]).lower() != key and title.lower().startswith(("adsorption", "the ", "influence", "role")) or \
                       (" ".join(title.split()[:2]).lower() != key and len(starts[key]) >= len(kids) - 1):
                        phr = " ".join(w.capitalize() for w in key.split()[:1]) + " " + key.split()[1]
                        q = (f"AU: Should this heading read “{phr} {title}” to match the other headings "
                             f"in this section ({', '.join(n for _, n, _ in starts[key])})?")
                        hits.append(mk(rule, p, 0, len(p.text.rstrip()), None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- figure/table labels & captions
@handler("figure_labels")
def figure_labels(ctx, rule):
    label = ctx.profile.get("figure_label", "Figure")
    hits = []
    for p in paras(ctx, rule, roles=["fig_label", "table_label"]):
        t = p.text
        m = re.match(r"^(\s*)(Figure|FIGURE|Fig\.?|FIG\.?|Fig|Table|TABLE|Tab\.?|Scheme)(\s*)(\d+(?:\.\d+)*)(\.?)(\s*)$", t)
        if not m:
            continue
        word = m.group(2)
        newword = {"fig": label, "figure": label, "table": "Table", "tab": "Table", "scheme": "Scheme"}[word.rstrip(".").lower()]
        if word != newword:
            hits.append(mk(rule, p, m.start(2), m.end(2), newword, note="figure/table label"))
        if m.group(3) != " ":
            hits.append(mk(rule, p, m.end(2), m.start(4), " ", note="space after label"))
        if m.group(5):
            hits.append(mk(rule, p, m.start(5), m.end(5), "", note="no period after figure/table number"))
    # labels at the start of captions ("Fig. 2.1. Caption")
    for p in paras(ctx, rule, roles=["fig_caption", "table_caption"]):
        m = re.match(r"^(\s*)(Fig\.?|FIG\.?|Figure|Tab\.?|Table)\s*(\d+(?:\.\d+)*)([.:])?\s", p.text)
        if m and m.group(2).rstrip(".").lower() in ("fig", "tab"):
            hits.append(mk(rule, p, m.start(2), m.end(2), label if m.group(2).lower().startswith("fig") else "Table",
                           note="figure/table label"))
    return hits


@handler("callout_period")
def callout_period(ctx, rule):
    """'setup. (Figure 2.5c) It' -> 'setup (Figure 2.5c). It'"""
    hits = []
    rx = re.compile(r"(?<=[a-z\d])\.\s*(\((?:see\s)?(?:Figures?|Fig\.|Tables?|Eqs?\.|Schemes?)\s[^)]{1,40}\))(?=\s+[A-Z]|\s*$)")
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list"]):
        hits.append(mk(rule, p, m.start(), m.end(), " " + m.group(1) + ".", mode=CONFIRM,
                       note="parenthetical callout belongs to the sentence"))
    return hits


@handler("caption_period")
def caption_period(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["fig_caption", "table_caption"]):
        t = p.text.rstrip()
        if t and t[-1] not in ".?!":
            hits.append(mk(rule, p, len(t), len(t), ".", note="caption ends with a period (style sheet)"))
    return hits


@handler("figure_callouts")
def figure_callouts(ctx, rule):
    label = ctx.profile.get("figure_label", "Figure")
    roles = ["text", "abstract", "list", "fig_caption", "table_caption", "table_cell", "table_note"]
    hits = []
    for p, m in finditer(ctx, rule, r"\b(Fig|FIG|fig)(s?)(\.?)\s*(?=\d)", roles=roles):
        new = label + ("s" if m.group(2) else "") + " "
        h = mk(rule, p, m.start(), m.end(), new, note="callout: Figure")
        hits.append(h)
        if ctx.font(p.idx, m.start(), m.start() + 1).get("bold") is True:      # the new word must not stay bold
            h.new_fmt = [(0, len(new), {"bold": False})]
        n = re.match(r"\d+(?:\.\d+)*(?:\([^)]{1,12}\)|[a-z](?![a-z]))?", p.text[m.end():])
        if n and ctx.font(p.idx, m.end(), m.end() + 1).get("bold") is True:
            e = m.end() + n.end()
            hits.append(mk(rule, p, m.end(), e, None, fmt=[(m.end(), e, {"bold": False})],
                           note="callouts in roman, not bold"))
    for p, m in finditer(ctx, rule, r"\b(Tab)(s?)\.\s*(?=\d)", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), "Table" + ("s" if m.group(2) else "") + " ", note="callout: Table"))
    # bold callouts -> roman
    for p, m in finditer(ctx, rule, r"\b(?:Figures?|Tables?|Eqs?\.)\s*\(?\d+(?:\.\d+)*\)?[a-z]?(?:[,–][a-z])*",
                         roles=roles + ["equation"]):
        cut = m.start() + re.match(r"\S+", m.group()).end()          # often only the word or only the number is bold
        if any(ctx.font(p.idx, a, b).get("bold") is True for a, b in ((m.start(), cut), (cut, m.end()))):
            hits.append(mk(rule, p, m.start(), m.end(), None, fmt=[(m.start(), m.end(), {"bold": False})],
                           note="callouts in roman, not bold"))
    return hits


LETTERS = "abcdefghijklmnopqrstuvwxyz"


@handler("figure_parts")
def figure_parts(ctx, rule):
    if ctx.profile.get("figure_parts", "letters") != "letters":
        return []
    hits = []
    roles = ["text", "abstract", "list", "fig_caption", "table_caption"]
    figs = _labels(ctx, "fig")
    # Figure 2.4(1 and 2) / Fig. 2.4(3) -> Figure 2.4a,b / 2.4c
    rx = re.compile(r"\b(Fig(?:ure)?s?\.?\s*\d+\.\d+)\s?\((\d)((?:\s*(?:and|,|&)\s*\d)*)\)")
    for p, m in finditer(ctx, rule, rx, roles=roles):
        nums = [int(x) for x in re.findall(r"\d", m.group(2) + m.group(3))]
        letters = ",".join(LETTERS[n - 1] for n in nums if 0 < n <= 26)
        hits.append(mk(rule, p, m.end(1), m.end(), letters, mode=CONFIRM,
                       note="figure part labels: numbers → letters (style sheet)"))
    # Figure 2.4(a) / Figure 2.4 (a) -> Figure 2.4a
    rx = re.compile(r"\b(Fig(?:ure)?s?\.?\s*\d+\.\d+)\s?\(([a-z](?:\s*(?:,|and|–|-)\s*[a-z])*)\)")
    for p, m in finditer(ctx, rule, rx, roles=roles):
        inner = re.sub(r"\s*(?:,|and)\s*", ",", m.group(2))
        inner = re.sub(r"\s*[–-]\s*", EN, inner)
        hits.append(mk(rule, p, m.end(1), m.end(), inner, note="figure part callout: Figure 1.4a,b (style sheet)"))
    # Figure 2.5.1 (three-level numbers in a double-numeration book) -> 2.5a
    if ctx.profile.get("numeration", "double") == "double":
        rx = re.compile(r"\b(Fig(?:ure)?s?\.?\s*)(\d+\.\d+)\.(\d)\b")
        for p, m in finditer(ctx, rule, rx, roles=roles):
            if m.group(2) in figs:
                hits.append(mk(rule, p, m.end(2), m.end(3), LETTERS[int(m.group(3)) - 1], mode=CONFIRM,
                               note="figure part as letter"))
    # captions: (1) ... (2) -> (a) ... (b)
    for p in paras(ctx, rule, roles=["fig_caption"]):
        for m in re.finditer(r"\((\d)((?:\s*(?:and|,|&)\s*\d)*)\)", p.text):
            nums = re.findall(r"\d", m.group(0))
            if len(re.findall(r"\(\d", p.text)) < 2 and len(nums) < 2:
                continue
            new = re.sub(r"\d", lambda d: LETTERS[int(d.group(0)) - 1], m.group(0))
            if len(nums) > 1:
                new = " and ".join(f"({LETTERS[int(n) - 1]})" for n in nums)
            hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM, note="caption part labels (a), (b)"))
    return hits


def _labels(ctx, kind):
    key = "labels_" + kind
    if key not in ctx.cache:
        nums = []
        roles = ("fig_label", "fig_caption") if kind == "fig" else ("table_label", "table_caption")
        word = r"(?:Figure|Fig\.?)" if kind == "fig" else r"(?:Table|Tab\.?)"
        for p in ctx.snap.paras:
            if p.role in roles:
                m = re.match(r"^\s*" + word + r"\s*(\d+\.\d+|\d+)", p.text, re.I)
                if m:
                    nums.append((m.group(1), p))
        ctx.cache[key] = {n: p for n, p in nums}
    return ctx.cache[key]


def _expand(nums_txt):
    """'2.4 and 2.5' / '2.4–2.6' / '2.4a,b' -> ['2.4', '2.5', ...]"""
    out = []
    parts = re.findall(r"(\d+)\.(\d+)(?:[a-z](?:[,–-][a-z])*)?(?:\s*[–-]\s*(?:(\d+)\.)?(\d+))?", nums_txt)
    for ch, a, ch2, b in parts:
        if b and (not ch2 or ch2 == ch) and int(b) > int(a) and int(b) - int(a) < 30:
            out.extend(f"{ch}.{i}" for i in range(int(a), int(b) + 1))
        else:
            out.append(f"{ch}.{a}")
    return out


@handler("figure_table_crosscheck")
def figure_table_crosscheck(ctx, rule):
    hits = []
    roles = ["text", "abstract", "list", "table_cell", "table_note"]
    for kind, word_rx, name in (("fig", r"(?:Figures?|Figs?\.?)", "Figure"), ("tab", r"(?:Tables?|Tabs?\.)", "Table")):
        labels = _labels(ctx, kind)
        cited_first = {}
        rx = re.compile(r"\b" + word_rx + r"\s*((?:\d+\.\d+[a-z]?(?:[,–-][a-z])*(?:\s*(?:,|and|&|–|-|to)\s*)?)+)")
        for p, m in finditer(ctx, rule, rx, roles=roles):
            for n in _expand(m.group(1)):
                if n not in cited_first:
                    cited_first[n] = (p, m.start(), m.end())
                if labels and n not in labels:
                    q = f"AU: There is no {name} {n} in this chapter. Please check this citation."
                    hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
        for n, lp in labels.items():
            if n not in cited_first:
                q = f"AU: {name} {n} is not cited in the text. Please add a citation at the appropriate place."
                hits.append(mk(rule, lp, 0, len(lp.text.rstrip()), None, mode=FLAG, query=q))
        # order of first citation
        def key(n):
            a, b = n.split(".")
            return (int(a), int(b))
        order = sorted(cited_first.items(), key=lambda kv: (kv[1][0].idx, kv[1][1]))
        hi = None
        for n, (p, s, e) in order:
            if n not in labels:
                continue
            if hi and key(n) < key(hi):
                q = f"AU: {name} {n} is cited for the first time after {name} {hi}. Please check the order of citation/numbering."
                hits.append(mk(rule, p, s, e, None, mode=FLAG, query=q))
            if hi is None or key(n) > key(hi):
                hi = n
    return hits


# ---------------------------------------------------------------- tables (ACT 9.8, 9.9)
def _starts_with_unit(t, ctx):
    """'mmol h−1', 'kg': a unit symbol keeps its lower case ("hard lower case", ACT 9.9a)."""
    from rules.numbers import units
    w = re.match(r"[A-Za-z]+", t)
    return bool(w) and w.group(0) in set(units(ctx)) | {"min", "mol", "cm", "mm", "km", "nm", "kg", "mg"}


@handler("table_headings")
def table_headings(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["table_cell"]):
        if not p.table or p.table[1] != 1:
            continue
        t = p.text.rstrip()
        if not t:
            continue
        if t.endswith(".") and not t.endswith(("etc.", "al.", "vs.")):
            hits.append(mk(rule, p, len(t) - 1, len(t), "", note="ACT 9.9: no period in column headings"))
        m = re.match(r"^([a-z])([a-z]+)\b", t)
        if m and not re.match(r"^(pH|e\b|mRNA|n-|p-|o-|m-|cis|trans|in situ)", t) and m.group(0) not in ("vs",) \
                and not _starts_with_unit(t, ctx):
            hits.append(mk(rule, p, 0, 1, m.group(1).upper(), note="ACT 9.9a: column heading starts with a capital"))
        # Title Case -> sentence case
        words = re.findall(r"[A-Za-z][a-z]+", t)
        caps = [w for w in t.split()[1:] if re.fullmatch(r"[A-Z][a-z]{2,}", w)]
        if len(caps) >= 2 and len(caps) >= len(t.split()[1:]) - 1:
            new = t.split()[0] + t[len(t.split()[0]):]
            new = re.sub(r"(?<=\s)([A-Z])([a-z]{2,})", lambda x: x.group(1).lower() + x.group(2), new)
            if new != t:
                hits.append(mk(rule, p, 0, len(t), new, mode=CONFIRM, note="ACT 9.9: column headings in sentence case"))
    return hits


@handler("table_units_repeated")
def table_units_repeated(ctx, rule):
    from rules.numbers import units
    cols = defaultdict(list)
    for p in ctx.snap.paras:
        if p.role == "table_cell" and p.table:
            cols[(p.table[0], p.table[2])].append(p)
    unit_alt = "|".join(re.escape(u) for u in units(ctx) + ["%", "°C", "V", "A", "g", "L", "h"])
    hits = []
    for (tno, col), cells in cols.items():
        body = [c for c in cells if c.table[1] > 1 and c.text.strip()]
        if len(body) < 3:
            continue
        found = [re.search(r"\d\s*(" + unit_alt + r")\s*$", c.text.strip()) for c in body]
        if all(found) and len({f.group(1) for f in found}) == 1:
            head = [c for c in cells if c.table[1] == 1]
            anchor = head[0] if head else body[0]
            u = found[0].group(1)
            q = (f"AU: The unit “{u}” is repeated in every cell of this column. Per style it can be given once in "
                 f"the column heading, e.g. “(… ({u})”. Please check.")
            hits.append(mk(rule, anchor, 0, len(anchor.text.rstrip()), None, mode=FLAG, query=q))
    return hits


@handler("table_cell_caps")
def table_cell_caps(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["table_cell"]):
        if not p.table or p.table[1] == 1:
            continue
        m = re.match(r"^([a-z])([a-z]{3,})\b", p.text)
        if m and not re.match(r"^(pH|mRNA|cis|trans|in situ|e\b)", p.text) and not _starts_with_unit(p.text, ctx):
            hits.append(mk(rule, p, 0, 1, m.group(1).upper(), mode=CONFIRM,
                           note="ACT 9.9a: first letter in each cell capital"))
    return hits


# ---------------------------------------------------------------- inline enumerated lists (ACT 11.5 / 14.1.20)
def _roman(n):
    vals = [(10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


@handler("inline_lists")
def inline_lists(ctx, rule):
    style = ctx.profile.get("inline_list", "roman")
    fmt = (lambda n: f"({_roman(n)})") if style == "roman" else (lambda n: f"({LETTERS[n - 1]})")
    hits = []
    seq = []         # list of (para, start, end, n)
    expected = 1

    def flush():
        if len(seq) >= 2:
            for p, s, e, n in seq:
                hits.append(mk(rule, p, s, e, fmt(n), note="inline list markers (i), (ii) (style sheet)"))

    rx = re.compile(r"(?:(?<=^)|(?<=[\s,;:]))\(?(\d{1,2})\)(?=\s+\w)")
    for p in ctx.snap.paras:
        if p.role in ("fig_label", "fig_caption", "fig_image", "table_label", "table_caption", "marker"):
            continue
        if p.role not in ("text", "abstract", "list"):
            flush()
            seq, expected = [], 1
            continue
        for m in rx.finditer(p.text):
            n = int(m.group(1))
            if m.group(0).startswith("(") and p.role != "list":
                # "(1)" may be an equation reference; only convert in a proper sequence
                pass
            if n == 1:
                flush()
                seq, expected = [(p, m.start(), m.end(), 1)], 2
            elif n == expected and seq:
                seq.append((p, m.start(), m.end(), n))
                expected += 1
    flush()
    return hits


# ---------------------------------------------------------------- displayed lists (ACT 11.1–11.3)
@handler("displayed_lists")
def displayed_lists(ctx, rule):
    hits = []
    groups, cur = [], []
    for p in ctx.snap.paras:
        if p.role == "list" or p.is_list and p.role in ("text", "list"):
            cur.append(p)
        else:
            if cur:
                groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    for g in groups:
        lead = ctx.snap.paras[g[0].idx - 1] if g[0].idx > 0 else None
        lead_t = lead.text.rstrip() if lead else ""
        if lead and lead.role in ("text", "abstract"):
            if lead_t and lead_t[-1] in ",;—" or (lead_t and lead_t[-1].isalpha()):
                pos = len(lead_t) - (1 if lead_t[-1] in ",;—" else 0)
                hits.append(mk(rule, lead, pos, len(lead_t), ":", mode=CONFIRM,
                               note="ACT 11.1: introduce a list with a colon"))
        extension = lead_t.endswith(":") and not re.search(r"(following|as follows|below)\W*:$", lead_t, re.I)
        texts = [x.text.rstrip() for x in g]
        short = all(len(t.split()) <= 5 for t in texts)
        for i, x in enumerate(g):
            t = texts[i]
            if not t:
                continue
            last = i == len(g) - 1
            endp = t[-1] if t[-1] in ".;,:" else ""
            if short:
                if last and extension:
                    if endp != ".":
                        hits.append(mk(rule, x, len(t) - len(endp), len(t), ".", mode=CONFIRM,
                                       note="ACT 11.3: list continuing a sentence ends with a period"))
                elif endp:
                    hits.append(mk(rule, x, len(t) - 1, len(t), "", mode=CONFIRM,
                                   note="ACT 11.2: short list items take no end punctuation"))
            else:
                if endp != "." and not (last and not extension and lead and lead.role == "table_cell"):
                    hits.append(mk(rule, x, len(t) - len(endp), len(t), ".", mode=CONFIRM,
                                   note="ACT 11.2: mixed/long list items end with a period"))
    return hits


# ---------------------------------------------------------------- equations
@handler("where_after_equation")
def where_after_equation(ctx, rule):
    hits = []
    ps = ctx.snap.paras
    for i, p in enumerate(ps):
        if p.role != "equation" or i + 1 >= len(ps):
            continue
        nxt = ps[i + 1]
        m = re.match(r"^(\s*)(Where|With|In which)\b", nxt.text)
        if m and nxt.role in ("text", "equation"):
            hits.append(mk(rule, nxt, m.start(2), m.start(2) + 1, m.group(2)[0].lower(),
                           note="lowercase “where” after a displayed equation"))
    return hits


@handler("equation_punctuation")
def equation_punctuation(ctx, rule):
    if ctx.profile.get("equation_punctuation", True):
        return []
    hits = []
    for p in paras(ctx, rule, roles=["equation"]):
        m = re.search(r"(?<![\d.])(?<!Eq)(?<!Eqs)(?<!Fig)(?<!al)(?<!No)([.,;])((?:\s|\t)+\(?\d+(?:\.\d+)?\)?\s*)$", p.text)
        if m:
            hits.append(mk(rule, p, m.start(1), m.end(1), "", note="ACT 14.2.5: no punctuation after equations"))
    return hits


# an equation number: 2.1, 2.12a, 2.1a,b, 5, 2.1.3, A.1, S3 (not the start of a longer number or word)
_EQ_NUM = r"(?:[A-Z]\.?)?\d+(?:\.\d+)*(?:[a-z](?:\s?[,\u2013-]\s?[a-z])*)?(?![A-Za-z0-9]|\.\d)"
_EQ_JOIN = r"\s*(?:,\s*(?:and|or|to)\b|,|&|\u2013|-|\b(?:and|or|to)\b)\s*"
# not "1.5 eq. 2-butanone" or "CO2-eq." (equivalents)
EQ_CALL_RX = re.compile(rf"(?<![\w-])(?<!\d\s)([Ee]q(?:uation|n)?s?)\b(\.?\s*)(?:({_EQ_NUM})|\((?=\s?{_EQ_NUM})[^()]*\))")
EQ_MORE_RX = re.compile(rf"({_EQ_JOIN})(?:({_EQ_NUM})|\(({_EQ_NUM})\))")
# a number that is a quantity or part of a formula: "2.5 times", "5 %", "2 + x"
EQ_QUANTITY_RX = re.compile(r"\s*(?:[%\u00b0=+\u2212\u00d7*/^<>]|-?(?:times|fold|percent|years?|hours?|days?|minutes?)\b)")


def _shape(num):
    return re.match(r"[A-Z]", num) is not None, num.count(".")


def _eq_callout(ctx, t, m):
    """One callout from its label to its last number: (end, numbers [(start, end, bracketed)], new text without the
    label), or None if the number is not an equation number."""
    if "quantity_units" not in ctx.cache:
        us = sorted(set(units(ctx) + SINGLE_UNITS + ["s", "h"]), key=len, reverse=True)
        ctx.cache["quantity_units"] = re.compile(r"\s?(?:" + "|".join(map(re.escape, us)) + r")(?![A-Za-z])")

    def quantity(end):
        return EQ_QUANTITY_RX.match(t, end) or ctx.cache["quantity_units"].match(t, end)
    if m.group(3) and m.group(1).startswith("equation") and quantity(m.end()):
        return None                                      # "one equation 2.5 times larger"
    if not m.group(3):                                   # already in brackets, perhaps several: (2.1), (2.1, 2.2)
        nums = [(m.end(2) + 1, m.end() - 1, True)]
    else:
        nums = [(m.start(3), m.end(3), False)]
    first = t[nums[0][0]:nums[0][1]].strip()
    plural, end = m.group(1).lower().endswith("s"), m.end()
    dash = None if plural or not m.group(3) else re.match(r"-\d+(?![\w.]*\d)", t[end:])
    if dash and first.isdigit():                         # numbered 2-1, 2-2
        end += dash.end()
        return end, [(m.start(3), end, False)]
    while re.fullmatch(_EQ_NUM, first):
        k = EQ_MORE_RX.match(t, end)
        if not k:
            break
        g = 2 if k.group(2) else 3
        num = k.group(g)
        if _shape(num) != _shape(first) or (g == 2 and quantity(k.end())):
            break
        if not plural:                                   # "Eq. 2.1 and 2.2", but not "Eq. 5 and 6 samples"
            if "." in first:
                if num.rsplit(".", 1)[0] != first.rsplit(".", 1)[0]:
                    break
            elif not re.match(r"\s*(?:[.,;:)]|$)", t[k.end():]):
                break
        nums.append((k.start(g), k.end(g), g == 3))
        end = k.end()
    return end, nums


@handler("equation_callouts")
def equation_callouts(ctx, rule):
    """The number of a cited equation is in brackets: "Eq. (2.1)", or "(Eq. 2.1)" when the callout itself is in
    brackets. It doesn't matter whether the number beside the equation (often in a picture) has brackets."""
    hits = []
    roles = ["text", "abstract", "list", "fig_caption", "table_caption", "table_cell", "table_note"]
    for p, m in finditer(ctx, rule, EQ_CALL_RX, roles=roles):
        t = p.text
        got = _eq_callout(ctx, t, m)
        if not got:
            continue
        end, nums = got
        word = m.group(1).lower().startswith("equation")
        before = t[:m.start()]
        starts = re.search(r"(?:^|[.?!][\u201d\u2019\")\]]*\s)\s*[\u201c\"]?$", before) is not None
        inside = [t[a:b] for a, b, _ in nums]
        many = len(nums) > 1 or (m.group(1).lower().endswith("s") and re.search(r"[,\u2013&-]|\band\b|\bto\b", inside[0]))
        if word and starts and m.group(1)[0] == "E":     # a sentence starts with the full word
            label, gap, mode = "Equation" + "s" * bool(many), " ", rule.mode
        else:
            label, gap, mode = "Eq" + "s" * bool(many) + ".", " ", CONFIRM if word else rule.mode
        # "(Eq. 2.1)", "(see Eqs. 2.1 and 2.2)": the brackets around the callout are enough
        bare = not any(br for *_, br in nums) and t[end:end + 1] == ")" and before.count("(") > before.count(")")
        edits = [(m.start(), m.end(2), label + gap)]
        for a, b, br in nums:
            if not (br or bare):
                edits += [(a, a, "("), (b, b, ")")]
        edits = [e for e in edits if t[e[0]:e[1]].replace("\u00a0", " ") != e[2]]
        if not edits:
            continue
        note = "equation callout: Eq. (2.1) or (Eq. 2.1)"
        if in_locked(p, m.start(), end):                 # a cross-reference field: put the brackets around it
            if not any(in_locked(p, a, b) for a, b, _ in edits):
                hits += [mk(rule, p, a, b, x, mode=mode, note=note) for a, b, x in edits]
            continue
        new, at = "", m.start()
        for a, b, x in edits:
            new, at = new + t[at:a] + x, b
        hits.append(mk(rule, p, m.start(), end, new + t[at:end], mode=mode, note=note))
    return hits


@handler("equation_crosscheck")
def equation_crosscheck(ctx, rule):
    eqs = {}
    for p in ctx.snap.paras:
        if p.role == "equation":
            m = re.search(r"\(?(\d+\.\d+)\)?\s*$", p.text)
            if m:
                eqs[m.group(1)] = p
    if not eqs:
        return []
    cited = set()
    for p in ctx.snap.paras:
        if p.role in ("text", "abstract", "list", "fig_caption", "table_caption", "equation"):
            for m in re.finditer(r"\b(?:Eqs?\.|Equations?)\s*((?:\(?\d+\.\d+\)?(?:\s*(?:,|and|&|–|-|to)\s*)?)+)", p.text):
                for a, b in re.findall(r"(\d+\.\d+)(?:\)?\s*[–-]\s*\(?(\d+\.\d+))?", m.group(1)):
                    cited.add(a)
                    if b:
                        ch, x = a.split(".")
                        _, y = b.split(".")
                        cited.update(f"{ch}.{i}" for i in range(int(x), int(y) + 1))
    hits = []
    for n, p in eqs.items():
        if n not in cited:
            q = (f"AU: Eq. ({n}) is not cited in the text. Equations need only be numbered if they are "
                 f"cross-referenced (ACT 14.2.10). Please cite it or let us know if the number can be removed.")
            hits.append(mk(rule, p, 0, len(p.text.rstrip()), None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- brackets (ACT 14.2.8)
# a list label closed by ")" alone: "a) … b) …", "1) …", "ii) …" (no opening bracket of its own)
ENUM_LABEL_RX = re.compile(r"(?:^|[\s,;:])(?:\d{1,2}|[a-zA-Z]|[ivx]{1,4})$")


@handler("brackets")
def brackets(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=BODY_ROLES + ["heading", "reference"]):
        t = p.text
        for o, c in (("(", ")"), ("[", "]"), ("{", "}")):
            stack = []
            for i, ch in enumerate(t):
                if ch == o:
                    stack.append(i)
                elif ch == c:
                    if stack:
                        stack.pop()
                    elif c == ")" and ENUM_LABEL_RX.search(t[max(0, i - 6):i]):
                        continue           # "a)" list label: fine on its own
                    else:
                        q = f"AU: There is a closing “{c}” without an opening “{o}” here. Please check."
                        hits.append(mk(rule, p, i, i + 1, None, mode=FLAG, query=q))
            for i in stack:
                m = re.match(r"\((aq|s|l|g)(?=\s|$)", p.text[i:])
                if m and p.role == "table_cell":
                    hits.append(mk(rule, p, i + m.end(), i + m.end(), ")", mode=CONFIRM,
                                   note="missing closing bracket on state symbol"))
                    continue
                q = f"AU: An opening “{o}” here has no closing “{c}”. Please check."
                hits.append(mk(rule, p, i, i + 1, None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- appendices / section order
@handler("section_order")
def section_order(ctx, rule):
    hits = []
    ps = ctx.snap.paras
    ref_idx = next((p.idx for p in ps if p.role == "ref_title"), None)
    if ref_idx is None:
        return []
    for p in ps:
        if p.role == "heading" and p.idx > ref_idx and re.match(r"^(acknowledg|ai |declaration|conflict|funding)", p.text.strip(), re.I):
            q = (f"AU: “{p.text.strip()}” appears after the References. Please check the order of the end-of-chapter "
                 f"sections.")
            hits.append(mk(rule, p, 0, len(p.text.rstrip()), None, mode=FLAG, query=q))
    return hits

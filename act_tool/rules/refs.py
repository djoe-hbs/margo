"""ACT 15 references + title Vancouver style + in-text citations."""
import re
import unicodedata
from collections import defaultdict

from core import AUTO, CONFIRM, EN, FLAG
from engine import finditer, handler, mk, paras

REF = ["reference"]
CIT_ROLES = ["text", "abstract", "list", "fig_caption", "table_caption", "table_cell", "table_note"]
NUM_RX = re.compile(r"^(\s*\[?)(\d{1,4})(\]?\.?)([\t ]+)")
PUBLISHER_RX = re.compile(r"Wiley|Springer|Elsevier|Press|Publish|Ltd|Inc\b|VCH|CRC|Academic|Universit|Taylor|"
                          r"Pergamon|McGraw|Pearson|Butterworth|Woodhead|Horwood|Royal Society|ACS|IOP|Wolters|"
                          r"Oxford|Cambridge|Routledge|Sage|Bentham|IntechOpen|De Gruyter|Thieme|Hanser|"
                          r"Electropure", re.I)


def ref_number(p):
    m = NUM_RX.match(p.text)
    return int(m.group(2)) if m else None


def refs_by_number(ctx):
    if "refs" not in ctx.cache:
        d = {}
        for p in ctx.snap.paras:
            if p.role == "reference":
                n = ref_number(p)
                if n is not None:
                    d[n] = p
        ctx.cache["refs"] = d
    return ctx.cache["refs"]


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def first_author_surname(text):
    t = NUM_RX.sub("", text, count=1).strip()
    m = re.match(r"((?:[A-Z][\wÀ-ſ]*\.?[\s\-]?)+?)\s*([A-ZÀ-ſ][\wÀ-ſ'’\-]+(?:\s(?:[a-z]{1,3}\s)?[A-Z][\w'’\-]+)?)\s*[,;]", t)
    # "W. Jin, ..." -> Jin ; "Mickova, I., ..." -> Mickova
    m1 = re.match(r"(?:[A-Z]\.[\s\-]?(?:[A-Z]\.\s?)*)+\s*([A-ZÀ-ſ][^\s,;]+(?:\s[A-Z][^\s,;]+)?)", t)
    if m1:
        return m1.group(1)
    m2 = re.match(r"([A-ZÀ-ſ][\wÀ-ſ'’\-]+),", t)
    if m2:
        return m2.group(1)
    return None


_JOURNAL_WORDS = {"Chem", "Phys", "Acta", "Soc", "Mater", "Sci", "Eng", "Res", "Lett", "Commun", "Rev", "Biol",
                  "Appl", "Environ", "Electrochem", "Electroanal", "Am", "Org", "Inorg", "Anal", "Catal", "Energy",
                  "Technol", "Ind", "Int", "Nat", "Proc", "Trans", "Bull", "Polym", "Mol", "Struct", "Phys"}
_INITS = r"(?:[A-Z][a-z]?\.(?:\s?-\s?[A-Z][a-z]?\.)?[\s\-]?)+"
_SURN = r"[A-ZÀ-ſ][\wÀ-ſ'’\-]+(?:\s(?:[a-z]{1,3}\s)?[A-Z][\wÀ-ſ'’\-]+)?"


def author_surnames(text):
    """Surnames of a reference's authors, in order, or None if the author list can't be read.
    'N. Wang and Q. Zhou, Int. J. …' -> ['Wang', 'Zhou']; 'Green, J. A.; White, B. …' -> ['Green', 'White']."""
    t = NUM_RX.sub("", text, count=1).strip()
    out, pos = [], 0
    rx = re.compile(r"(?:,\s*and\s+|,\s*|\s+and\s+|\s*&\s*)?(" + _INITS + r")\s*(" + _SURN + r")(?=\s*(?:,|\band\b|&|\(|\.\s|$))")
    while True:
        m = rx.match(t, pos)
        if not m or (out and not re.match(r"\s*(?:,|and\b|&)", t[pos:])):
            break
        sep_and = out and re.match(r"\s*,?\s*(?:and\b|&)", t[pos:])
        if out and not sep_and and t[m.end():m.end() + 1] == ".":
            break                      # ", J. Chem." is the journal, not another author
        if m.group(2) in _JOURNAL_WORDS:
            break
        out.append(m.group(2))
        pos = m.end()
    if out:
        if re.match(r"\s*,?\s*et\s+al\b", t[pos:]):
            out.append("et al.")
        return out
    # surname-first: "Green, J. A.; White, B."
    rx2 = re.compile(r"(?:;\s*|,?\s*and\s+|,?\s*&\s*|,\s*)?(" + _SURN + r"),\s*" + _INITS)
    pos = 0
    while True:
        m = rx2.match(t, pos)
        if not m or (out and not re.match(r"\s*(?:;|,|and\b|&)", t[pos:])):
            break
        out.append(m.group(1))
        pos = m.end()
    return out or None


# ---------------------------------------------------------------- number separator / end period
@handler("ref_number_separator")
def ref_number_separator(ctx, rule):
    sep = ctx.p("refs.number_separator", " ")
    hits = []
    for p in paras(ctx, rule, roles=REF):
        m = NUM_RX.match(p.text)
        if m and m.group(4) != sep:
            hits.append(mk(rule, p, m.start(4), m.end(4), sep, note="reference number separator (style sheet)"))
    return hits


@handler("ref_end_period")
def ref_end_period(ctx, rule):
    if not ctx.p("refs.end_period", True):
        return []
    hits = []
    for p in paras(ctx, rule, roles=REF):
        t = p.text.rstrip()
        if t and t[-1] not in ".?!" and NUM_RX.match(p.text):
            hits.append(mk(rule, p, len(t), len(t), ".", note="reference ends with a period"))
    return hits


# ---------------------------------------------------------------- authors
@handler("ref_and_last_author")
def ref_and_last_author(ctx, rule):
    if ctx.p("refs.and_before_last_author", False):
        return []
    hits = []
    rx = re.compile(r"(?<=[\w’'À-ſ.])(,?\s+(?:and|&)\s+)(?=(?:[A-Z][\wÀ-ſ]*\.[\s\-]?)+\s?[A-ZÀ-ſ])")
    for p, m in finditer(ctx, rule, rx, roles=REF):
        # only inside the author list: before the first year / journal title
        hits.append(mk(rule, p, m.start(1), m.end(1), ", ", note="Vancouver: no “and” before the last author"))
    return hits


@handler("ref_caps_surnames")
def ref_caps_surnames(ctx, rule):
    hits = []
    rx = re.compile(r"(?<=[A-Z]\.\s)([A-Z]{3,}(?:-[A-Z]{2,})?)(?=,\s*(?:[A-Z]\.|and\b)|\s+and\b)")
    known = set(ctx.lex.list("known_abbrevs.txt")) | {"ACS", "IEEE", "RSC", "AIP", "IOP", "SPIE", "MDPI", "VCH", "CRC"}
    for p, m in finditer(ctx, rule, rx, roles=REF):
        w = m.group(1)
        if w in known:
            continue
        new = "-".join(x.capitalize() for x in w.split("-"))
        hits.append(mk(rule, p, m.start(1), m.end(1), new, note="author surname not in capitals"))
    return hits


@handler("ref_surname_first")
def ref_surname_first(ctx, rule):
    hits = []
    rx = re.compile(r"^(\s*\[?\d+\]?\.?[\t ]+)([A-ZÀ-ſ][\wÀ-ſ'’\-]+),\s((?:[A-Z]\.[\s\-]?){1,3}?)(?![A-Z]\.)(?=[,;\s])")
    for p in paras(ctx, rule, roles=REF):
        m = rx.match(p.text)
        if m:
            initials = m.group(3).strip()
            new = f"{initials} {m.group(2)}"
            nxt = p.text[m.end(3):m.end(3) + 1]
            new = new + ("" if nxt in ",;" else ("," if nxt == " " else ", "))
            hits.append(mk(rule, p, m.start(2), m.end(3), new,
                           mode=CONFIRM, note="Vancouver: initials before surname"))
    return hits


@handler("ref_bare_surnames")
def ref_bare_surnames(ctx, rule):
    hits = []
    rx = re.compile(r"^\s*\[?\d+\]?\.?[\t ]+((?:[A-Z][a-zà-ſ'’\-]+,\s){2,}(?:and\s)?[A-Z][a-zà-ſ'’\-]+),")
    for p in paras(ctx, rule, roles=REF):
        m = rx.match(p.text)
        if m:
            q = "AU: Please provide the author initials for this reference (initials before surname, per the style sheet)."
            hits.append(mk(rule, p, m.start(1), m.end(1), None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- DOI / URL
@handler("ref_doi")
def ref_doi(ctx, rule):
    prefix = ctx.p("refs.doi_prefix", "https://doi.org/")
    hits = []
    rx = re.compile(r"\b(?:DOI|doi|Doi)\s*:?\s*(?=10\.)|https?://(?:dx\.)?doi\.org/|(?<![/\w])doi\.org/")
    for p, m in finditer(ctx, rule, rx, roles=REF + ["text"], protect=False):
        if m.group(0) != prefix:
            hits.append(mk(rule, p, m.start(), m.end(), prefix, note="DOI as https://doi.org/ (style sheet)"))
    return hits


@handler("url_domain")
def url_domain(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"https?://(www\.[\w.-]+\.[a-z]{2,})/?(?=[\s,;)]|\.?$|\.\s)", roles=REF + CIT_ROLES, protect=False):
        hits.append(mk(rule, p, m.start(), m.end(), m.group(1), note="ACT 15.2.9f: drop http:// for a domain-only URL"))
    return hits


@handler("ref_web_accessed")
def ref_web_accessed(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=REF):
        t = p.text
        if re.search(r"https?://|www\.", t) and not re.search(r"doi\.org", t) and not re.search(r"accessed", t, re.I):
            q = "AU: Please provide the date on which this web page was accessed (ACT 15.2.9)."
            hits.append(mk(rule, p, 0, len(t.rstrip()), None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- journal titles
def _journal_rx(ctx):
    if "jrx" not in ctx.cache:
        rows = ctx.lex.table("journal_abbrev.tsv")
        m = {}
        for full, ab in rows:
            key = re.sub(r"^the\s+", "", full.lower())
            m[key] = ab
        alts = sorted(m, key=len, reverse=True)
        rx = re.compile(r"(?<=, )(?:The\s+)?(" + "|".join(re.escape(a) for a in alts) + r")\.?(?=,|\s+\d)", re.I)
        ctx.cache["jrx"] = (m, rx)
    return ctx.cache["jrx"]


@handler("ref_journal_abbrev")
def ref_journal_abbrev(ctx, rule):
    if ctx.p("refs.journal_titles", "abbreviated") != "abbreviated":
        return []
    m_, rx = _journal_rx(ctx)
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=REF):
        ab = m_[m.group(1).lower()]
        if m.group(0) != ab:
            hits.append(mk(rule, p, m.start(), m.end(), ab, note="ACT 15.1.13: abbreviated journal titles"))
    return hits


@handler("ref_duplicate_journal")
def ref_duplicate_journal(ctx, rule):
    """"Adv. Mater., Adv. Mater., 2025" -> one journal title."""
    hits = []
    for p, m in finditer(ctx, rule, r", ((?:[A-Z][a-z]*\.\s?){1,6}), \1(?=,?\s*(?:19|20)\d\d)", roles=REF):
        hits.append(mk(rule, p, m.end(1), m.end(), "", note="duplicated journal title"))
    return hits


@handler("ref_punctuation")
def ref_punctuation(ctx, rule):
    hits = []
    # "Adv. Eng. Mater. 2024" -> "Adv. Eng. Mater., 2024"
    for p, m in finditer(ctx, rule, r"(?<=[a-z]\.)\s+(?=(?:19|20)\d\d,)", roles=REF):
        hits.append(mk(rule, p, m.start(), m.end(), ", ", note="comma after journal title"))
    # "2026; 13" -> "2026, 13"
    for p, m in finditer(ctx, rule, r"(?<=(?:19|20)\d\d);\s*(?=\d)", roles=REF):
        hits.append(mk(rule, p, m.start(), m.end(), ", ", note="comma between year and volume"))
    # "A. J. . Bard" stray periods
    for p, m in finditer(ctx, rule, r"(?<=[A-Z]\.)\s\.(?=\s)", roles=REF):
        hits.append(mk(rule, p, m.start(), m.end(), "", note="stray period in initials"))
    # junk such as (Z-Library)
    for p, m in finditer(ctx, rule, r"\s*\((?:Z-?Library|z-lib\.org|libgen[^)]*)\)", roles=REF, flags=re.I):
        hits.append(mk(rule, p, m.start(), m.end(), "", mode=CONFIRM, note="remove download-site tag"))
    return hits


# ---------------------------------------------------------------- completeness (15.2.8 etc.)
@handler("ref_unpublished")
def ref_unpublished(ctx, rule):
    hits = []
    rx = re.compile(r"\b(in press|submitted(?: for publication)?|forthcoming|in preparation|under review|preprint|"
                    r"unpublished(?: work)?)\b", re.I)
    for p, m in finditer(ctx, rule, rx, roles=REF):
        q = (f"AU: This reference is described as “{m.group(0)}”. Please update it with the published details, or "
             f"confirm that it has been accepted for publication (ACT 15.2.8).")
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    for p, m in finditer(ctx, rule, r"\(\s*[A-Z][a-z]*\.?\s[A-Z][a-z]+,\s*personal communication\)|personal communication", roles=REF, flags=re.I):
        q = "AU: Personal communications should be cited in the text only and not in the reference list (ACT 15.2.15)."
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits


@handler("ref_incomplete")
def ref_incomplete(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=REF):
        if not NUM_RX.match(p.text):
            continue
        t = NUM_RX.sub("", p.text, count=1).strip()
        if re.search(r"\b(in press|submitted|forthcoming|in preparation|preprint)\b", t, re.I):
            continue  # handled by ref_unpublished
        year = re.search(r"\b(19|20)\d\d\b", t)
        journal_like = re.search(r",\s*(?:\d{4}),\s*\d+(?:\(\d+\))?,\s*[\w–\-]+", t)
        has_pub = PUBLISHER_RX.search(t)
        missing = []
        if not year:
            missing.append("year")
        if not journal_like and not has_pub:
            if re.search(r",\s*\d+,\s*\d+[–-]\d+", t) or not year:
                missing.append("journal/book title")
            missing.append("publisher" if not re.search(r"[A-Z][a-z]*\.\s?[A-Z]", t) else "volume and pages")
        if re.search(r"\bvol\.\s*\d+\.?$", t.rstrip(".")) and not has_pub:
            missing.append("publisher")
        if re.match(r"^[^,]{0,6}[A-Z][^.]*?\(.*?(?:Ph\.?D|D\.\s?Sc)", t):
            missing = ["authors", "publisher", "place", "year"]
        if missing:
            uniq = []
            for x in missing:
                if x not in uniq:
                    uniq.append(x)
            q = f"AU: Please provide the complete details for this reference ({', '.join(uniq)})."
            hits.append(mk(rule, p, 0, len(p.text.rstrip()), None, mode=FLAG, query=q))
    return hits


@handler("ref_duplicates")
def ref_duplicates(ctx, rule):
    refs = refs_by_number(ctx)
    seen = {}
    dups = []
    for n in sorted(refs):
        body = NUM_RX.sub("", refs[n].text, count=1)
        key = re.sub(r"[^a-z0-9]", "", strip_accents(body.lower()))
        key = re.sub(r"(and|https?doiorg|doi)", "", key)
        if key in seen:
            dups.append((n, seen[key]))
        else:
            seen[key] = n
    if not dups:
        return []

    def lst(xs):
        xs = [str(x) for x in xs]
        return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + (", and " if len(xs) > 2 else " and ") + xs[-1]
    q = (f"AU: Ref{'s' if len(dups) > 1 else ''}. {lst([d for d, _ in dups])} "
         f"{'are' if len(dups) > 1 else 'is'} the same as ref{'s' if len(dups) > 1 else ''}. "
         f"{lst([o for _, o in dups])}. Please let us know if the duplicate{'s' if len(dups) > 1 else ''} can be "
         f"deleted and the list renumbered.")
    first = refs[min(o for _, o in dups)]
    hits = [mk(rule, first, 0, len(first.text.rstrip()), None, mode=FLAG, query=q)]
    return hits


# ---------------------------------------------------------------- in-text citations
CIT_ABBR_BEFORE = re.compile(r"\b(?:al|etc|vs|cf|Refs?|refs?|Nos?|approx|ca|e\.g|i\.e)\.$")
CIT_RX = re.compile(r"\[(\d+(?:\s*[,–\-]\s*\d+)*)\]")


def expand_cit(s):
    out = []
    for part in re.split(r"\s*,\s*", s):
        if re.search(r"[–\-]", part):
            a, b = re.split(r"\s*[–\-]\s*", part)
            if a.isdigit() and b.isdigit() and int(b) >= int(a):
                out.extend(range(int(a), int(b) + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


@handler("citation_format")
def citation_format(ctx, rule):
    hits = []
    # space before [n]
    for p, m in finditer(ctx, rule, r"(?:(?<=[A-Za-zÀ-ſ)”%])|(?<=etc\.)|(?<=al\.))\[(?=\d)", roles=CIT_ROLES):
        hits.append(mk(rule, p, m.start(), m.start(), " ", note="space before citation"))
    # [1, 2] -> [1,2] ; [3,4,5] -> [3–5]
    for p, m in finditer(ctx, rule, CIT_RX, roles=CIT_ROLES):
        nums = expand_cit(m.group(1))
        if not nums:
            continue
        new = "[" + compress(nums) + "]"
        if new != m.group(0) and sorted(set(nums)) == nums:
            hits.append(mk(rule, p, m.start(), m.end(), new, note="citation format [1,2]; [3–5]"))
    # parenthetical numeric citations "(1, 2)" -> "[1,2]" (JS: standardize to square brackets)
    nref = max(refs_by_number(ctx), default=0)
    rx_par = re.compile(r"(?<=[a-zÀ-ſ\]%)”])(\s?)\((\d{1,3}(?:\s*[,–\-]\s*\d{1,3})*)\)(?=[\s.,;:]|$)")
    for p, m in finditer(ctx, rule, rx_par, roles=CIT_ROLES):
        before = p.text[max(0, m.start() - 12):m.start()]
        if re.search(r"(?:Eqs?\.|Equations?|Figures?|Fig\.|Tables?|Schemes?|steps?|stages?|Section|Chapter|pH|and|or)\s?$",
                     before, re.I):
            continue
        nums = expand_cit(m.group(2))
        if not nums or (nref and max(nums) > nref):
            continue
        new = " [" + compress(nums) + "]"
        hits.append(mk(rule, p, m.start(), m.end(), new, mode=CONFIRM,
                       note="numeric citation in square brackets (JS: standardize)"))
    # citation after the full stop: "bulk.[16]" -> "bulk [16]."
    for p, m in finditer(ctx, rule, r"(?<=[a-zÀ-ſ)])\.\s?(\[\d[\d,–\- ]*\])(?=\s|$)", roles=CIT_ROLES):
        if CIT_ABBR_BEFORE.search(p.text[:m.start() + 1]):
            continue            # "Baker et al. [7] reported": the period belongs to the abbreviation
        hits.append(mk(rule, p, m.start(), m.end(), " " + m.group(1) + ".", mode=CONFIRM,
                       note="citation before the period"))
    # missing period after a citation at the end of a sentence: "[48] Unlike"
    for p, m in finditer(ctx, rule, r"(\[\d[\d,–\- ]*\])(\s+)(?=(?:The|This|These|In|However|Unlike|Temperature|Thus|Therefore|Such|For|It|A|An|Similarly|Moreover|Furthermore|Although|Among|Overall|Hence)\b)", roles=CIT_ROLES):
        hits.append(mk(rule, p, m.end(1), m.end(1), ".", mode=CONFIRM, note="period after citation at end of sentence"))
    # superscript citations -> [n]
    for pi, s, e, props in ctx.formatted("superscript"):
        p = ctx.snap.paras[pi]
        if p.role not in CIT_ROLES:
            continue
        txt = p.text[s:e]
        mm = re.fullmatch(r"\[?(\d+(?:\s*[,–\-]\s*\d+)*)\]?", txt)
        if not mm:
            continue
        before = p.text[max(0, s - 6):s]
        if re.search(r"(?:\b(?:cm|mm|m|km|nm|µm|s|mol|g|kg|L|K|Hz|W|A|V)|[A-Z][a-z]?\d*|\))$", before) and not re.search(r"[a-z]{3,}[.,]?$", before):
            continue  # unit exponent or ionic charge
        if not re.search(r"[a-zÀ-ſ)\].,]$", before):
            continue
        nums = expand_cit(mm.group(1))
        cit = "[" + (compress(nums) if nums and sorted(set(nums)) == nums else mm.group(1).replace(" ", "")) + "]"
        if before[-1:] in ".,;:" and not CIT_ABBR_BEFORE.search(p.text[:s]):
            s, new = s - 1, " " + cit + before[-1]      # "production.⁹" -> "production [9]."
        else:
            new = ("" if before.endswith(" ") else " ") + cit
        hits.append(mk(rule, p, s, e, new, mode=CONFIRM, new_fmt=[(0, len(new), {"superscript": False})],
                       note="superscript citation → square brackets on the line, before the period (JS: standardize)"))
    return hits


# ---------------------------------------------------------------- endnotes used as references (style sheet, ch. 12)
REF_LIKE = re.compile(r"(?:\b[A-Z]\.\s?){1,3}[A-Z][\w'’\-]+.*?\b(?:1[89]|20)\d\d\b")


def clean_note(t):
    """Endnote text as a reference entry: drop a stray "References" heading, empty "[]", a leading number."""
    t = t or ""
    k = t.find("\x02")
    if 0 <= k < 40:
        t = t[k + 1:]                                    # the note's own number mark and anything before it
    t = re.sub(r"\s+", " ", t.replace("\x02", "")).strip()
    t = re.sub(r"^(?:References?\b\s*:?)?\s*(?:\[\s*\]|\[\d+\]|\d{1,3}[.)]?(?=\s))?\s*", "", t)
    t = re.sub(r"^[\]).:,;]\s*", "", t)
    return t.strip()


def endnote_refs(ctx):
    """The endnotes, if they are references (most look like 'A. B. Name, ... 2020'); else []."""
    notes = [n for n in ctx.snap.notes if n.kind == "endnote"]
    if not notes:
        return []
    like = sum(bool(REF_LIKE.search(clean_note(n.text))) for n in notes)
    return notes if like >= 0.6 * len(notes) else []


def current_marks(ctx):
    """[(note, offset)] with each note's mark found in the paragraph's text as it is now: earlier rules in the same
    run may have changed the paragraph since the document was read. A paragraph whose marks no longer match is left
    out."""
    out = []
    by_para = defaultdict(list)
    for n in ctx.snap.notes:
        by_para[n.para].append(n)
    for pi, ns in by_para.items():
        pos = [k for k, c in enumerate(ctx.snap.paras[pi].text) if c == "\x02"]
        if len(pos) == len(ns):
            out.extend(zip(sorted(ns, key=lambda n: n.offset), pos))
    return out


@handler("endnote_citations")
def endnote_citations(ctx, rule):
    """Endnote marks that stand for references -> "[n]" on the line, before the full stop. Superscript reference
    numbers next to them join the same brackets: "methods.3,¹⁶,¹⁷" -> "methods [3,6,7]." """
    notes = endnote_refs(ctx)
    if not notes:
        return []
    sup = defaultdict(set)
    for pi, s, e, _ in ctx.formatted("superscript"):
        sup[pi].update(range(s, e))
    marks = defaultdict(dict)
    for n, off in current_marks(ctx):
        if n.kind == "endnote":
            marks[n.para][off] = n.number
    hits = []
    for pi, mk_at in marks.items():
        p = ctx.snap.paras[pi]
        if p.role not in CIT_ROLES:
            continue
        t = p.text

        def member(k):
            return 0 <= k < len(t) and (k in mk_at or (k in sup[pi] and t[k] in "0123456789,–-"))

        done = set()
        for off in sorted(mk_at):
            if off in done:
                continue
            s = off
            while s > 0 and (member(s - 1) or (t[s - 1] == "," and member(s - 2))):
                s -= 1
            e = off + 1
            while e < len(t) and (member(e) or (t[e] == "," and member(e + 1))):
                e += 1
            while s < off and t[s] in ",–-":
                s += 1
            while e > off + 1 and t[e - 1] in ",–-":
                e -= 1
            done.update(range(s, e))
            seq = "".join(f",{mk_at[k]}," if k in mk_at else t[k] for k in range(s, e))
            nums = sorted(set(expand_cit(re.sub(r",+", ",", seq).strip(","))))
            if not nums:
                continue
            cit = "[" + compress(nums) + "]"
            prev = t[s - 1] if s else ""
            if prev in ".,;:" and not CIT_ABBR_BEFORE.search(t[:s]):
                a, new = s - 1, " " + cit + prev
            else:
                a, new = s, ("" if prev in " (" or not prev else " ") + cit
            hits.append(mk(rule, p, a, e, new, mode=CONFIRM, new_fmt=[(0, len(new), {"superscript": False})],
                           note="endnote reference → [n] citation (style sheet: citations in square brackets)"))
    return hits


@handler("endnote_reference_list")
def endnote_reference_list(ctx, rule):
    """The endnotes, when they are references, become a numbered References list at the end of the chapter
    (the endnote marks themselves are replaced by rule CIT-endnote)."""
    notes = endnote_refs(ctx)
    if not notes or any(p.role in ("reference", "ref_title") for p in ctx.snap.paras):
        return []
    body = [p for p in ctx.snap.paras if not p.in_table and p.role in ("text", "list", "heading", "equation")]
    if not body:
        return []
    last = body[-1]
    items = [("Ref title", "References")] + [("Refs", f"{n.number} {clean_note(n.text)}") for n in notes]
    end = len(last.text)
    h = mk(rule, last, end, end, None, mode=CONFIRM,
           note=f"References list from the {len(notes)} endnotes, after the last paragraph")
    h.append = items
    return [h]


def compress(nums):
    out = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{nums[i]}{EN}{nums[j]}")
        else:
            out.extend(str(x) for x in nums[i:j + 1])
        i = j + 1
    return ",".join(out)


@handler("citation_crosscheck")
def citation_crosscheck(ctx, rule):
    refs = refs_by_number(ctx)
    if not refs:
        return []
    hits = []
    cited_first = {}
    for p, m in finditer(ctx, rule, CIT_RX, roles=CIT_ROLES):
        for n in expand_cit(m.group(1)):
            if n not in cited_first:
                cited_first[n] = (p, m.start(), m.end())
            if n not in refs:
                q = f"AU: Ref. {n} is cited here, but there is no ref. {n} in the reference list. Please check."
                hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    for n, p in sorted(refs.items()):
        if n not in cited_first:
            q = f"AU: Ref. {n} is not cited in the text. Please cite it or let us know if it can be deleted."
            hits.append(mk(rule, p, 0, len(p.text.rstrip()), None, mode=FLAG, query=q))
    hi = 0
    for n, (p, s, e) in sorted(cited_first.items(), key=lambda kv: (kv[1][0].idx, kv[1][1], kv[0])):
        if n not in refs:
            continue
        if n > hi + 1 and any(k not in cited_first or cited_first[k][0].idx > p.idx or
                              (cited_first[k][0].idx == p.idx and cited_first[k][1] > s)
                              for k in range(hi + 1, n)):
            q = f"AU: Ref. {n} is cited before ref. {hi + 1}. References should be cited in numerical order. Please check."
            hits.append(mk(rule, p, s, e, None, mode=FLAG, query=q))
        hi = max(hi, n)
    return hits


def _cited_form(names):
    """How the authors of a reference are named in running text."""
    if len(names) == 1:
        return names[0]
    if len(names) == 2 and names[1] != "et al.":
        return f"{names[0]} and {names[1]}"
    return f"{names[0]} et al."


@handler("et_al_mismatch")
def et_al_mismatch(ctx, rule):
    refs = refs_by_number(ctx)
    if not refs:
        return []
    hits = _author_count_fixes(ctx, rule, refs)
    fixed = {(h.para, h.start) for h in hits}
    hits += [h for h in _et_al_mismatch(ctx, rule, refs) if (h.para, h.start) not in fixed]
    return hits


def _author_count_fixes(ctx, rule, refs):
    """'Wang and et al. … [28]' / 'Wang et al. [28]' where ref. 28 is 'N. Wang and Q. Zhou' -> 'Wang and Zhou';
    one author -> 'Wang'; three or more -> 'Wang et al.'."""
    hits = []
    rx = re.compile(r"\b([A-ZÀ-ſ][\wÀ-ſ'’\-]+)(?:\s+(?:and|&)\s+([A-ZÀ-ſ][\wÀ-ſ'’\-]+))?(?:,?\s+(?:and\s+)?et\.?\s?al\b\.?)")
    for p, m in finditer(ctx, rule, rx, roles=CIT_ROLES):
        name = m.group(1)
        if name in ("The", "This", "In", "As", "By", "From", "However"):
            continue
        old = m.group(0)
        bad_and = bool(re.search(r"\band\s+et\b", old)) and not m.group(2)
        tail = p.text[m.end():m.end() + 400]
        stop = re.search(r"(?<!\bal)(?<!\bet)\.\s+[A-Z]", tail)
        c = CIT_RX.search(tail[:stop.start()] if stop else tail)
        nums = expand_cit(c.group(1)) if c else []
        names = author_surnames(refs[nums[0]].text) if len(nums) == 1 and nums[0] in refs else None
        if not names or strip_accents(names[0]).lower() != strip_accents(name).lower():
            if bad_and and nums:     # can't check against the list: at least drop the stray "and"
                hits.append(mk(rule, p, m.start(), m.end(), f"{name} et al.", mode=AUTO, note="“and et al.” → “et al.”"))
            continue
        want = _cited_form(names)
        if old.rstrip(".") == want.rstrip(".") or old == want:
            continue
        if len(names) == 1:
            note = f"ref. {nums[0]} has one author"
        elif len(names) == 2 and names[1] != "et al.":
            note = f"ref. {nums[0]} has two authors: name both"
        else:
            note = f"ref. {nums[0]} has three or more authors: et al."
        hits.append(mk(rule, p, m.start(), m.end(), want, mode=AUTO, note=note))
    return hits


def _et_al_mismatch(ctx, rule, refs):
    by_name = defaultdict(list)
    first = {}
    for n, p in refs.items():
        s = first_author_surname(p.text)
        if s:
            first[n] = s
            by_name[strip_accents(s).lower()].append(n)
    hits = []
    rx = re.compile(r"\b([A-ZÀ-ſ][\wÀ-ſ'’\-]+)(?:\s+(?:and|&)\s+[A-Z][\w'’\-]+)?\s+et\s+al\.?")
    for p, m in finditer(ctx, rule, rx, roles=CIT_ROLES):
        name = m.group(1)
        if name in ("The", "This", "In", "As", "By", "From", "However"):
            continue
        tail = p.text[m.end():m.end() + 400]
        c = CIT_RX.search(tail)
        if not c:
            continue
        nums = expand_cit(c.group(1))
        key = strip_accents(name).lower()
        if any(strip_accents(first.get(n, "")).lower() == key for n in nums):
            continue
        if not all(n in first for n in nums):
            continue
        others = sorted(by_name.get(key, []))
        cited = ", ".join(str(n) for n in nums)
        auth = " / ".join(sorted({first[n] for n in nums}))
        q = f"AU: {name} et al. is cited as [{cited}], but ref. {cited} is by {auth} et al."
        if others:
            q += f" ({name} et al. is ref{'s' if len(others) > 1 else ''}. {' and '.join(map(str, others))}.)"
        q += " Please check."
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits


@handler("ref_spacing")
def ref_spacing(ctx, rule):
    """Missing space after a comma in references: "Water,1999" -> "Water, 1999"."""
    hits = []
    for p, m in finditer(ctx, rule, r",(?=[A-Za-z(\d])", roles=REF):
        before = p.text[max(0, m.start() - 1):m.start()]
        after = p.text[m.end():m.end() + 1]
        if before.isdigit() and after.isdigit() and not re.match(r"\d{4}", p.text[m.end():m.end() + 4]) and \
                not re.match(r"\d{2,}[\u2013-]", p.text[m.end():m.end() + 6]):
            continue  # 4,4'-... or 1,2-
        hits.append(mk(rule, p, m.end(), m.end(), " ", note="space after comma"))
    return hits


@handler("ref_book_order")
def ref_book_order(ctx, rule):
    """Book references: Title, Publisher, Year. -> Title, Year, Publisher. (style sheet examples)"""
    hits = []
    rx = re.compile(r",\s((?:[A-Z][\w&.\-]*\s?){1,6}),\s((?:19|20)\d\d)\.?\s*$")
    for p in paras(ctx, rule, roles=REF):
        t = p.text.rstrip()
        m = rx.search(t)
        if m and PUBLISHER_RX.search(m.group(1)) and not re.search(r",\s*(?:19|20)\d\d,", t[:m.start()]):
            new = f", {m.group(2)}, {m.group(1).strip()}" + ("." if t.endswith(".") else "")
            hits.append(mk(rule, p, m.start(), len(t), new, mode=CONFIRM, note="book: title, year, publisher (style sheet)"))
    return hits

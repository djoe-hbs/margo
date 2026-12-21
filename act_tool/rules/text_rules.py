"""ACT 0.x / 1.x: spelling, punctuation, quotes, Latin abbreviations, word list, inclusive language,
abbreviations at first use, vague cross-references, whitespace, repeated words/sentences."""
import re

from core import AUTO, CONFIRM, FLAG, THIN, NBSP, overlaps, preserve_case, protected_spans
from engine import BODY_ROLES, finditer, handler, mk, paras

ALL_TEXT = BODY_ROLES + ["heading", "chapter_title", "keywords", "corresp", "affiliation", "author",
                         "reference", "fig_label", "table_label", "abstract_title", "keywords_title", "ref_title"]


# ---------------------------------------------------------------- 0.4 spelling
def _us_regex(ctx):
    if "us_rx" not in ctx.cache:
        m = {k.lower(): v for k, v in ctx.lex.map("us_uk.tsv").items()}
        rx = re.compile(r"\b(" + "|".join(sorted(map(re.escape, m), key=len, reverse=True)) + r")\b", re.I)
        stems = [s for s in ctx.lex.list("ise_stems.txt") if s.endswith("s")]
        srx = re.compile(r"\b(" + "|".join(sorted(set(stems), key=len, reverse=True)) +
                         r")(e|es|ed|ing|ation|ations|ational|er|ers|able)\b", re.I)
        ctx.cache["us_rx"] = (m, rx, srx)
    return ctx.cache["us_rx"]


@handler("spelling_us")
def spelling_us(ctx, rule):
    if ctx.profile.get("spelling", "US") != "US":
        return []
    m, rx, srx = _us_regex(ctx)
    hits = []
    for p, mt in finditer(ctx, rule, rx, roles=ALL_TEXT):
        w = mt.group(0)
        new = preserve_case(w, m[w.lower()])
        if new != w:
            hits.append(mk(rule, p, mt.start(), mt.end(), new, note="UK → US spelling"))
    for p, mt in finditer(ctx, rule, srx, roles=ALL_TEXT):
        stem, suf = mt.group(1), mt.group(2)
        if stem.lower() == "synthesis" and suf.lower() == "es":
            pass
        new_stem = stem[:-1] + ("Z" if stem[-1].isupper() else "z")
        new = new_stem + suf
        mode = AUTO
        # "analyses", "hydrolyses" ... may be plural nouns
        if stem.lower().endswith("ys") and suf.lower() == "es":
            mode = CONFIRM
        hits.append(mk(rule, p, mt.start(), mt.end(), new, mode=mode, note="-ise/-yse → -ize/-yze"))
    # generic -isation (not in stem list)
    for p, mt in finditer(ctx, rule, r"\b([A-Za-z]{3,})is(ation|ations|ing|ed|e|es)\b", roles=ALL_TEXT):
        word = mt.group(0)
        if srx.fullmatch(word) or word.lower() in ("improvisation", "advertising", "advertised", "advertise",
                                                   "promised", "promise", "promises", "premise", "premises",
                                                   "surprise", "surprised", "surprising", "exercise", "exercised",
                                                   "exercises", "otherwise", "comprise", "comprised", "comprises",
                                                   "comprising", "compromise", "compromised", "enterprise",
                                                   "enterprises", "expertise", "franchise", "merchandise",
                                                   "supervise", "supervised", "supervising", "televised", "revise",
                                                   "revised", "revising", "devise", "devised", "advise", "advised",
                                                   "advising", "raise", "raised", "raising", "praise", "noise",
                                                   "precise", "concise", "despise", "disguise", "demise", "excise",
                                                   "incise", "paradise", "treatise", "chastise", "improvise",
                                                   "improvised", "arise", "arising", "arised", "poise", "poised",
                                                   "cruise", "bruise", "anise", "valise", "reprise", "apprise",
                                                   "apprised", "circumcise", "emphasis", "analysis", "chemise",
                                                   "porpoise", "tortoise", "turquoise", "mortise", "elise",
                                                   "expertises", "dioxide"):
            continue
        if not mt.group(2).lower().startswith("ation"):
            continue  # only -isation is reliably UK; others need a dictionary
        new = mt.group(1) + "iz" + mt.group(2)
        hits.append(mk(rule, p, mt.start(), mt.end(), new, mode=CONFIRM, note="-isation → -ization"))
    return hits


# ---------------------------------------------------------------- whitespace
@handler("whitespace")
def whitespace(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles="all"):
        t = p.text
        if p.role in ("equation", "fig_image", "marker"):
            continue
        prot = protected_spans(t)
        # leading / trailing spaces
        m = re.match(r"^[ \t ]+", t)
        if m and p.role != "reference":
            hits.append(mk(rule, p, 0, m.end(), "", note="leading space"))
        m = re.search(r"[ \t ]+$", t)
        if m and m.start() > 0:
            hits.append(mk(rule, p, m.start(), m.end(), "", note="trailing space"))
        end_trail = m.start() if m else len(t)
        start_lead = re.match(r"^[ \t ]*", t).end()
        # multiple spaces
        for mm in re.finditer(r"(?<=\S)[  ]{2,}(?=\S)", t):
            if mm.start() < start_lead or mm.end() > end_trail or overlaps(prot, mm.start(), mm.end()):
                continue
            hits.append(mk(rule, p, mm.start(), mm.end(), " ", note="multiple spaces"))
        # tab inside running text / captions
        if p.role in ("text", "abstract", "fig_caption", "table_caption", "author", "affiliation", "corresp"):
            for mm in re.finditer(r"(?<=\S)\t+(?=\S)", t):
                hits.append(mk(rule, p, mm.start(), mm.end(), " ", note="tab in text"))
        # space before punctuation
        for mm in re.finditer(r"(?<=[\w)\]])[  ]+(?=[,;:](?!\d)|\.(?![\d.]))", t):
            if overlaps(prot, mm.start(), mm.end() + 1):
                continue
            hits.append(mk(rule, p, mm.start(), mm.end(), "", note="space before punctuation"))
        # spaces next to a manual line, page or column break
        for mm in re.finditer(r"[ \t\u00a0]+(?=[\x0b\x0c\x0e])|(?<=[\x0b\x0c\x0e])[ \t\u00a0]+", t):
            if mm.start() >= start_lead and mm.end() <= end_trail:
                hits.append(mk(rule, p, mm.start(), mm.end(), "", note="space next to a line/page break"))
        # space after opening / before closing parenthesis
        for mm in re.finditer(r"(?<=\()[  ]+|[  ]+(?=\))", t):
            hits.append(mk(rule, p, mm.start(), mm.end(), "", note="space inside parentheses"))
    return hits


# ---------------------------------------------------------------- quotes
@handler("quotes_curly")
def quotes_curly(ctx, rule):
    if ctx.profile.get("language") == "de":
        return []
    hits = []
    for p in paras(ctx, rule, roles=ALL_TEXT):
        t = p.text
        prot = protected_spans(t)
        for i, ch in enumerate(t):
            if ch not in "\"'" or overlaps(prot, i, i + 1):
                continue
            prev = t[i - 1] if i else " "
            nxt = t[i + 1] if i + 1 < len(t) else " "
            if ch == '"':
                new = "“" if (prev.isspace() or prev in "([{—–/-") else "”"
                hits.append(mk(rule, p, i, i + 1, new, note="straight → curly double quote"))
            else:
                if prev.isdigit() and (nxt in ",-–" or nxt.isdigit()):
                    hits.append(mk(rule, p, i, i + 1, "′", note="prime in chemical name"))
                elif prev.isalpha() and (nxt.isalpha() or nxt.isspace() or nxt in ".,;:!?)"):
                    hits.append(mk(rule, p, i, i + 1, "’", note="apostrophe"))
                elif prev.isspace() or prev in "([{“":
                    hits.append(mk(rule, p, i, i + 1, "‘", mode=CONFIRM, note="opening single quote"))
                else:
                    hits.append(mk(rule, p, i, i + 1, "’", mode=CONFIRM, note="closing single quote"))
    return hits


@handler("quotes_single_to_double")
def quotes_single_to_double(ctx, rule):
    if ctx.profile.get("quotes", "double") != "double":
        return []
    hits = []
    rx = re.compile(r"(?<![\w“])‘([^‘’“”]{1,120}?)’(?![a-z])")
    for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES + ["heading"]):
        # skip if nested inside double quotes
        before = p.text[:m.start()]
        if before.count("“") > before.count("”"):
            continue
        hits.append(mk(rule, p, m.start(), m.end(), "“" + m.group(1) + "”",
                       note="single quotes → double quotes (style sheet)"))
    return hits


@handler("punct_inside_quotes")
def punct_inside_quotes(ctx, rule):
    if ctx.profile.get("spelling", "US") != "US":
        return []
    hits = []
    for p, m in finditer(ctx, rule, r"”([.,])", roles=BODY_ROLES + ["reference"]):
        hits.append(mk(rule, p, m.start(), m.end(), m.group(1) + "”",
                       note="US style: period/comma inside closing quote"))
    return hits


# ---------------------------------------------------------------- Latin abbreviations
@handler("latin_abbrev")
def latin_abbrev(ctx, rule):
    hits = []
    comma = ctx.profile.get("latin_comma", True)
    roles = BODY_ROLES + ["heading"]
    for p, m in finditer(ctx, rule, r"\b(e\.g|i\.e)(?:\.(?!,)|(?![.\w]))", roles=roles):
        tail = p.text[m.end():m.end() + 1]
        if tail in (")", "]"):
            new = m.group(1) + "."
        else:
            new = m.group(1) + (".," if comma else ".")
        if new != m.group(0):
            hits.append(mk(rule, p, m.start(), m.end(), new, note="e.g., / i.e., (style sheet)"))
    for p, m in finditer(ctx, rule, r"\b(?:and\s+)?et\.?\s?al\b\.?", roles=roles + ["reference"]):
        new = "et al."
        if m.group(0).startswith("and") and p.role != "reference" and \
                re.match(r"[^.\[]{0,300}\[\d", p.text[m.end():]):
            continue    # "Wang and et al. … [28]": the citation rule (CIT-etal) names the authors from ref. 28
        if m.group(0) != new:
            hits.append(mk(rule, p, m.start(), m.end(), new, note="et al."))
    for p, m in finditer(ctx, rule, r"\betc\b(?!\.)", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), "etc.", note="etc."))
    for p, m in finditer(ctx, rule, r"\bvs\b(?!\.)", roles=roles):
        hits.append(mk(rule, p, m.start(), m.end(), "vs.", note="vs."))
    return hits


@handler("roman_terms")
def roman_terms(ctx, rule):
    terms = ctx.profile.get("roman_terms") or []
    if not terms:
        return []
    rx = re.compile(r"(?<!\w)(" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + r")(?!\w)")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES + ["heading", "reference"]):
        f = ctx.font(p.idx, m.start(), m.end())
        if f.get("italic") is True or f.get("italic") is None and f:
            h = mk(rule, p, m.start(), m.end(), None, fmt=[(m.start(), m.end(), {"italic": False})],
                   note=f"“{m.group(0)}” in roman (style sheet / ACT 1.46)")
            hits.append(h)
    return hits


# ---------------------------------------------------------------- title word list (0.5a / style sheet)
SEP = "[-\u2010\u2011\u2013 ]"


def _norm(w):
    return re.sub(r"[-\u2010\u2011\u2013\s]", "", w).lower()


def _wordlist_rx(ctx):
    if "wl" not in ctx.cache:
        words = [w for w in (ctx.profile.get("wordlist") or []) if w.strip()]
        table = {}
        pats = []
        for w in words:
            table[_norm(w)] = w
            letters = [c for c in w if not re.match(r"[-\u2010\u2011\u2013\s]", c)]
            pats.append(("" + SEP + "?").join(re.escape(c) for c in letters))
        rx = re.compile(r"(?<![\w\-\u2013])(?:" + "|".join(sorted(pats, key=len, reverse=True)) + r")(?![\w\u2013]|-\w)",
                        re.I) if pats else None
        ctx.cache["wl"] = (table, rx)
    return ctx.cache["wl"]


def _sep_mode(old, pref):
    """AUTO when only hyphen/en-rule/closing changes; CONFIRM when spaces are involved."""
    o = re.findall(r"[-\u2010\u2011\u2013 ]", old)
    p = re.findall(r"[-\u2010\u2011\u2013 ]", pref)
    if " " in o and " " not in p:
        return CONFIRM          # "lab scale" -> "lab-scale" / "waste water" -> "wastewater"
    if not o and p:
        return CONFIRM          # closed -> hyphenated
    return AUTO


@handler("wordlist")
def wordlist(ctx, rule):
    table, rx = _wordlist_rx(ctx)
    hits = []
    roles = BODY_ROLES + ["heading", "keywords", "chapter_title"]
    if rx is not None:
        for p, m in finditer(ctx, rule, rx, roles=roles):
            old = m.group(0)
            pref = table.get(_norm(old))
            if not pref:
                continue
            # keep the separators where the word list has them; keep an initial capital
            new = pref
            if old[:1].isupper() and not new[:1].isupper():
                new = new[:1].upper() + new[1:]
            if old.isupper() and len(old) > 3:
                continue
            if new == old or new.lower() == old.lower() and _norm(old) == _norm(new) and \
                    re.sub(r"\w", "", old) == re.sub(r"\w", "", new):
                continue
            hits.append(mk(rule, p, m.start(), m.end(), new, mode=_sep_mode(old, pref),
                           note="title word list (style sheet)"))
    # explicit replacements (variant -> preferred) recorded for the title
    for var, pref in (ctx.profile.get("replacements") or {}).items():
        r2 = re.compile(r"(?<![\w\-])" + re.escape(var) + r"(?![\w])", re.I)
        for p, m in finditer(ctx, rule, r2, roles=roles):
            new = pref if not m.group(0)[:1].isupper() else pref[:1].upper() + pref[1:]
            if new != m.group(0):
                hits.append(mk(rule, p, m.start(), m.end(), new, note="title word list (style sheet)"))
    return hits


# ---------------------------------------------------------------- serial comma (style sheet)
@handler("serial_comma")
def serial_comma(ctx, rule):
    """A, B and C -> A, B, and C (3+ items, each short)."""
    item = r"[\w\u00b0\u2009%\u2212\u2013()\-]+(?:[ \u2009][\w\u00b0\u2009%\u2212\u2013()\-]+){0,4}"
    rx = re.compile(r"(?<![\w])(" + item + r"),\s(" + item + r")\s(and|or)\s(?=[\w(])")
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list", "fig_caption", "table_caption"]):
        a, b = m.group(1), m.group(2)
        # the first element must itself follow a list context (another comma, a colon, "such as", "including")
        before = p.text[:m.start()]
        if not re.search(r"(,|:|such as|including|e\.g\.,|i\.e\.,|namely|particularly|especially)\s*$", before):
            continue
        if re.search(r"\b(the|a|an|of|in|on|for|with|by|to|from|at|is|are|was|were|which|that)\b", a + " " + b, re.I):
            continue
        if re.search(r"\b(however|therefore|thus|moreover|furthermore|in addition|for example|similarly)$", a, re.I):
            continue
        if len(b.split()) > 5:
            continue
        hits.append(mk(rule, p, m.end(2), m.end(2), ",", note="serial comma (style sheet)"))
    return hits


@handler("that_is_comma")
def that_is_comma(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r",\s(that is|namely)(?=\s(?:the|a|an)\b)", roles=["text", "abstract", "list"]):
        hits.append(mk(rule, p, m.end(1), m.end(1), ",", note="comma after “that is”"))
    return hits


@handler("hyphen_spacing")
def hyphen_spacing(ctx, rule):
    """'take -made' / 'take- made' -> 'take-made'."""
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=[a-z])\s+-(?=[a-z])|(?<=[a-z])-\s+(?=[a-z]{3,}\b)(?!and\b|or\b|to\b)",
                         roles=["text", "abstract", "list", "fig_caption", "table_caption"]):
        hits.append(mk(rule, p, m.start(), m.end(), "-", note="space around a hyphen"))
    return hits


# ---------------------------------------------------------------- inclusive language (0.7)
# technical or proper uses that stay as they are
_INCL_KEEP_AFTER = re.compile(
    r"\s+(?:equation|equations|curve|curves|plot|plots|alloy|alloys|batch|batches|key|keys|thesis|degree|"
    r"degrees|program|programme|class|classes|clock|cylinder|gauge|mix|mixture|sample\s+set|recipe|"
    r"student|students|course|courses|of\s+(?:science|arts|engineering|philosophy|business|technology))\b", re.I)
_INCL_NOT_NOUN = re.compile(
    r"\s+(?:of|and|or|to|in|on|for|with|by|from|at|as|is|are|was|were|be|been|has|have|had|that|which|who|"
    r"can|could|may|might|will|would|should|must|than|then|but|while|whereas|it|its|their|this|these|those)\b", re.I)


def _incl_case(src, rep):
    if src.isupper() and len(src) > 1:
        return rep.upper()
    if src[:1].isupper():
        return rep[:1].upper() + rep[1:]
    return rep


@handler("inclusive")
def inclusive(ctx, rule):
    """ACT 0.7: replace the term (tracked) and query the author to confirm. Technical terms
    (master equation, master curve, master alloy…) and degree/title uses (Master's, Master of Science) stay."""
    hits = []
    for row in ctx.lex.table("inclusive.tsv"):
        term = row[0]
        noun = row[1]
        adj = row[2] if len(row) > 2 and row[2] else noun
        alts = row[3] if len(row) > 3 else noun
        rx = re.compile(r"\b" + re.escape(term) + r"\b", re.I)
        for p, m in finditer(ctx, rule, rx):
            t, s, e = p.text, m.start(), m.end()
            after = t[e:e + 60]
            if _INCL_KEEP_AFTER.match(after) or re.match(r"['\u2019]s?\b", after):
                continue
            if m.group(0)[:1].isupper() and s > 0 and not re.search(r"[.!?:]\s*$|^\s*$", t[:s]):
                continue            # capitalised mid-sentence: a title, name or degree (Master of …)
            nxt = re.match(r"\s+([a-z][a-z\-]+)", after)
            is_adj = bool(nxt) and not _INCL_NOT_NOUN.match(after) and term.lower() not in (
                "mankind", "manpower", "chairman", "chairmen") and not term.endswith(("ed", "check", "checks"))
            rep = _incl_case(m.group(0), adj if is_adj else noun)
            # a/an before the new word
            art = re.search(r"\b([Aa]n?)\s+$", t[:s])
            new_s = s
            if art:
                want = "an" if rep[:1].lower() in "aeiou" else "a"
                if art.group(1).lower() != want:
                    new_s = art.start(1)
                    rep = (want.capitalize() if art.group(1)[0].isupper() else want) + t[art.end(1):s] + rep
            q = (f"AU: “{m.group(0)}” has been changed to “{_incl_case(m.group(0), adj if is_adj else noun)}” in line "
                 f"with the inclusive language guidelines (alternatives: {alts}). Please check.")
            hits.append(mk(rule, p, new_s, e, rep, mode=FLAG, query=q,
                           note="inclusive language (ACT 0.7): changed, with a query to confirm"))
    return hits


# ---------------------------------------------------------------- trademarks (1.9a) and protected terms (14.5.34/35)
@handler("trademarks")
def trademarks(ctx, rule):
    hits = []
    for low, proper in ctx.lex.table("trademarks.tsv"):
        rx = re.compile(r"(?<![\w.])" + re.escape(low) + r"(?![\w])")
        for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES + ["heading"]):
            hits.append(mk(rule, p, m.start(), m.end(), proper, note="trademark capitalization"))
    return hits


@handler("protected_terms")
def protected_terms(ctx, rule):
    hits = []
    for row in ctx.lex.table("protected_terms.tsv"):
        pat, proper, act = row[0], row[1], (row[2] if len(row) > 2 else "")
        rx = re.compile(pat, re.I)
        for p, m in finditer(ctx, rule, rx, roles=ALL_TEXT):
            if proper == "=" or m.group(0) == proper:
                hits.append(mk(rule, p, m.start(), m.end(), None, mode=AUTO, note=f"logged (ACT {act})"))
            else:
                hits.append(mk(rule, p, m.start(), m.end(), proper, mode=CONFIRM, note=f"protected term (ACT {act})"))
    return hits


# ---------------------------------------------------------------- 1.60 vague cross-references
XREF_RX = re.compile(
    r"\b(?:(?:in|see|of)\s+)?(?:the\s+)?(?:following|next|previous|preceding|subsequent|later|earlier|above|below|"
    r"forthcoming|coming)\s+(?:chapters?|sections?|subsections?|parts?|figures?|tables?)\b"
    r"|\b(?:discussed|described|mentioned|shown|given|explained|presented|outlined|noted)\s+(?:above|below|earlier|later)\b"
    r"|\bsee\s+(?:above|below)\b"
    r"|\b(?:on\s+)?(?:page|p\.|pp\.)\s?\d+(?:[–-]\d+)?\b"
    r"|\bin\s+(?:the\s+)?(?:other|later|further)\s+chapters\b", re.I)


@handler("vague_xrefs")
def vague_xrefs(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, XREF_RX, roles=BODY_ROLES):
        s = m.group(0)
        if re.search(r"\b(page|p\.|pp\.)", s, re.I):
            q = (f"AU: Cross-references to page numbers will not work in digital formats. "
                 f"Please replace “{s}” with a section/figure/table reference or delete.")
        elif re.search(r"chapter", s, re.I):
            q = f"AU: Please give the chapter number(s) for “{s}”."
        elif re.search(r"section", s, re.I):
            q = f"AU: Please give the section number for “{s}”."
        elif re.search(r"figure|table", s, re.I):
            q = f"AU: Please give the figure/table number for “{s}”."
        else:
            if not ctx.profile.get("headings_numbered", True):
                continue
            q = f"AU: Please replace “{s}” with a specific section, figure, table or equation number."
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- 1.16 lowercase after colon
@handler("colon_lowercase")
def colon_lowercase(ctx, rule):
    if ctx.profile.get("language") == "de":
        return []
    vocab = ctx.cache.get("vocab_lower")
    if vocab is None:
        vocab = set()
        for p in ctx.snap.paras:
            if p.role in BODY_ROLES:
                vocab.update(re.findall(r"(?<![.!?:]\s)(?<!^)\b([a-z]{2,})\b", p.text))
        ctx.cache["vocab_lower"] = vocab
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=\w): ([A-Z][a-z]+)\b", roles=["text", "abstract", "fig_caption", "table_caption", "list"]):
        w = m.group(1)
        if w.lower() not in vocab or w in ("I",):
            continue
        rest = p.text[m.end():]
        # several sentences / a question after the colon keep the capital (ACT 1.16)
        if re.match(r"[^.?!]*[.?!]\s+[A-Z]", rest) and rest.count(". ") >= 1 and len(rest) < 400:
            pass
        if rest.split(".")[0].rstrip().endswith("?"):
            continue
        hits.append(mk(rule, p, m.start(1), m.start(1) + 1, w[0].lower(),
                       note="lowercase after colon (ACT 1.16)"))
    return hits


# ---------------------------------------------------------------- informal sentence openers
@handler("informal_openers")
def informal_openers(ctx, rule):
    hits = []
    rx = re.compile(r"(?:(?<=^)|(?<=[.!?]\s))So,?\s+(?!that\b|far\b|called\b|much\b|many\b)")
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract"]):
        hits.append(mk(rule, p, m.start(), m.end(), "Thus, ", note="informal sentence opener “So”"))
    return hits


# ---------------------------------------------------------------- repeated words
@handler("repeated_words")
def repeated_words(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b([A-Za-z]{2,})\s+\1\b", flags=re.I):
        w = m.group(1).lower()
        if w in ("that", "had", "is", "do", "very", "bye", "no", "so", "ha"):
            continue
        hits.append(mk(rule, p, m.start(), m.end(), m.group(1), note="repeated word"))
    return hits


# ---------------------------------------------------------------- repeated sentences (n-gram shingles)
@handler("repeated_sentences")
def repeated_sentences(ctx, rule):
    n = int(rule.params.get("ngram", 10))
    seen = {}
    hits = []
    flagged_upto = {}
    for p in paras(ctx, rule, roles=["text", "abstract", "list"]):
        words = [(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"[A-Za-z0-9]+", p.text)]
        for i in range(len(words) - n + 1):
            key = " ".join(w for w, _, _ in words[i:i + n])
            if key in seen and seen[key][0] != p.idx or key in seen and seen[key][1] + n <= i:
                if flagged_upto.get(p.idx, -1) >= words[i][1]:
                    continue
                first_para = seen[key][0]
                # extend the match as far as it goes
                j = i + n
                s, e = words[i][1], words[j - 1][2]
                flagged_upto[p.idx] = e + 200
                q = "AU: This sentence (or passage) also appears earlier in the chapter. Please delete one of them."
                hits.append(mk(rule, p, s, e, None, mode=FLAG, query=q,
                               note=f"repeats text from paragraph {first_para + 1}"))
            else:
                seen.setdefault(key, (p.idx, i))
    return hits


# ---------------------------------------------------------------- abbreviations at first use
ROMAN_RX = re.compile(r"^(?=[MDCLXVI])M*(C[MD]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})$")


@handler("abbrev_first_use")
def abbrev_first_use(ctx, rule):
    from rules.chemistry import is_formula
    known = set(ctx.lex.list("known_abbrevs.txt"))
    tok_rx = re.compile(r"(?<![\w\-/])([A-Z][A-Z0-9]{1,7})(s?)(?![\w\-/])")
    first = {}
    defined_at = {}
    order = 0
    from core import back_matter
    skip = back_matter(ctx.snap)
    for p in ctx.snap.paras:
        if p.role not in ("text", "abstract", "list", "fig_caption", "table_caption", "table_cell") or p.idx in skip:
            continue
        for m in tok_rx.finditer(p.text):
            tok = m.group(1)
            if sum(c.isupper() for c in tok) < 2 or tok in known or ROMAN_RX.match(tok):
                continue
            if re.search(r"\d", tok) and is_formula(tok):
                continue
            if tok in ("CO", "NO", "HF", "HI", "KI", "CS", "CN", "OH", "NH", "SH"):
                continue
            order += 1
            # defined here? "full name (TOK)" or "TOK (full name)"
            before = p.text[max(0, m.start() - 2):m.start()]
            after = p.text[m.end():m.end() + 3]
            is_def = before.endswith("(") and after.startswith(")") or (after.startswith(" (") and
                                                                       re.match(r" \([a-z]", p.text[m.end():m.end() + 4]))
            if is_def and tok not in defined_at:
                defined_at[tok] = order
            if tok not in first:
                first[tok] = (order, p, m.start(), m.end())
    hits = []
    for tok, (o, p, s, e) in first.items():
        d = defined_at.get(tok)
        if d is not None and d <= o:          # defined at the first mention itself
            continue
        if d is not None and p.role in ("text", "list", "abstract"):
            continue                          # rule ABBR-once moves the full form to the first mention instead
        if d is None:
            q = f"AU: Please expand “{tok}” at first use."
        else:
            q = f"AU: “{tok}” is used here before it is defined later in the chapter. Please expand it at first use."
        hits.append(mk(rule, p, s, e, None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- colour references in a K (black-and-white) book
@handler("color_refs")
def color_refs(ctx, rule):
    if str(ctx.profile.get("color", "K")).upper() not in ("K", "1C"):
        return []
    rx = re.compile(r"\b(red|blue|green|yellow|orange|purple|violet|pink|cyan|magenta|brown|colou?red)\s+"
                    r"(lines?|curves?|regions?|arrows?|circles?|boxes?|dots?|symbols?|areas?|bars?|squares?|"
                    r"triangles?|dashed|solid|shaded|traces?|spheres?|balls?|atoms?|plots?|points?|markers?|"
                    r"colou?r|highlight)\b|\bin\s+(red|blue|green|yellow|orange|purple|pink|colou?r)\b", re.I)
    hits = []
    for p, m in finditer(ctx, rule, rx, roles=["text", "fig_caption", "table_caption", "list", "table_cell"]):
        q = (f"AU: This book is printed in black and white, so “{m.group(0)}” will not be visible. "
             f"Please revise the colour reference (e.g., to line style or a label).")
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits


# ---------------------------------------------------------------- quotations without a source
@handler("quote_source")
def quote_source(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"“([^”]{25,400})”", roles=["text"]):
        after = p.text[m.end():m.end() + 30]
        if re.match(r"\s*[.,;]?\s*\[\d", after) or re.search(r"\[\d", p.text[max(0, m.start() - 40):m.start()]):
            continue
        q = "AU: Please give the source of this quotation (author, year, page) and add it to the reference list."
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits

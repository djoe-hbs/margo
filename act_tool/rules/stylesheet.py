"""Extra style-sheet checks used by the validation report (rules/report_rules.yaml).

They are off by default for Apply, so adding them does not change what Margo edits unless the user ticks them.
"""
import re

from core import CONFIRM, EN, FLAG, THIN
from engine import BODY_ROLES, finditer, handler, mk, paras
from rules.numbers import ALL_NUM_ROLES, NUM_WORDS, num_to_words, unit_alt

PROSE = ["text", "abstract", "list", "fig_caption", "table_caption", "table_note"]
_ORD = {"first": 1, "second": 2, "third": 3, "fifth": 5, "eighth": 8, "ninth": 9, "twelfth": 12}


def _vocab(ctx):
    """Words the chapter itself uses in lower case in running text: safe to lowercase in a caption or heading."""
    if "vocab_lc" not in ctx.cache:
        v = set()
        for p in ctx.snap.paras:
            if p.role in BODY_ROLES:
                v.update(re.findall(r"(?<![\w-])([a-z]{3,})(?![\w-])", p.text))
        ctx.cache["vocab_lc"] = v
    return ctx.cache["vocab_lc"]


@handler("operator_spacing")
def operator_spacing(ctx, rule):
    """97±1% -> 97 ± 1%; pH=7 -> pH = 7 (closed-up operators only; an ordinary space is left alone)."""
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=[\w%)])([±=≈])(?=[\d−])", roles=ALL_NUM_ROLES):
        before = p.text[max(0, m.start() - 25):m.start()]
        if re.search(r"(?:https?:|www\.|[?&]\w*$)", before):
            continue
        hits.append(mk(rule, p, m.start(), m.end(), THIN + m.group(1) + THIN, note="thin spaces around the operator"))
    return hits


@handler("range_unit_once")
def range_unit_once(ctx, rule):
    """64%-100% -> 64–100%; 70 mV - 150 mV -> 70–150 mV; 20 °C-45 °C -> 20–45 °C. A range that starts below
    zero (−5%-10%) is left alone: "−5–10%" is hard to read."""
    hits = []
    alt = unit_alt(ctx, single=True)
    rx = re.compile(r"(?<![\w.,\-−–])(\d+(?:\.\d+)?)\s?(%|°C|" + alt + r")\s?[-‐‑–—−]\s?(\d+(?:\.\d+)?)\s?\2(?![\w−⁻])")
    for p, m in finditer(ctx, rule, rx, roles=ALL_NUM_ROLES):
        gap = "" if m.group(2) == "%" else THIN
        hits.append(mk(rule, p, m.start(), m.end(), m.group(1) + EN + m.group(3) + gap + m.group(2),
                       note="range: en dash, unit given once"))
    return hits


_SCALE = {"million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}
_SEP = "[,\u00a0\u2009\u202f ]"
_NUM = r"(\d{1,3}(?:" + _SEP + r"\d{3}){2,4}|\d{7,15})"
_LB, _LA = r"(?<![\w.,/\-–#])", r"(?![\d,]|\.\d|[\-/–]\d)"
# 2,010,000 / 2 010 000 / 2010000 (not part of an ID, a DOI, a decimal or a citation)
_BIG = re.compile(_LB + _NUM + _LA)
_BIG_RANGE = re.compile(_LB + _NUM + r"\s?[-‐‑–]\s?" + _NUM + _LA)
_ID_BEFORE = re.compile(r"(?:No\.|Nos?\b|Number|ID|ISBN|ISSN|CAS|DOI|doi|[Pp]atent|GAP|Project|DST|grant|"
                        r"[Aa]ccession|https?://\S*|www\.\S*)\W{0,3}$")
_SMALL = (r"(?:(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s](?:one|two|three|four|five|six|seven|"
          r"eight|nine))?|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|ten|one|two|"
          r"three|four|five|six|seven|eight|nine)")
_WORDS_BIG = re.compile(r"(?<![\w-])((?:(?:one|two|three|four|five|six|seven|eight|nine)\s+hundred"
                        r"(?:\s+(?:and\s+)?" + _SMALL + r")?)|" + _SMALL + r")(\s+and\s+a\s+half)?\s+"
                        r"(million|billion|trillion)\b(?!-)", re.I)


def _words_value(w):
    """'twenty-five' -> 25, 'two hundred and fifty' -> 250."""
    vals = {x: n for n, x in enumerate(NUM_WORDS)}
    vals.update({x: 10 * n for n, x in enumerate(["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
                                                     "eighty", "ninety"]) if x})
    total = cur = 0
    for t in re.split(r"[\s-]+", w.lower()):
        if t == "and":
            continue
        if t == "hundred":
            cur *= 100
        else:
            cur += vals[t]
    return total + cur


def _scaled(n):
    """2010000 -> '2.01 million'; None if it needs more than two decimals (an exact count: left alone)."""
    if n < 10 ** 6:
        return None
    word = "trillion" if n >= 10 ** 12 else "billion" if n >= 10 ** 9 else "million"
    q = n / _SCALE[word]
    if round(q, 2) != q:
        return None
    return f"{q:.2f}".rstrip("0").rstrip("."), word


@handler("millions")
def millions(ctx, rule):
    """Large numbers as a numeral with million / billion: 2,010,000 -> 2.01 million; 8,000,000,000 -> 8 billion;
    eight billion -> 8 billion (also at the start of a sentence); 2,000,000-3,000,000 -> 2–3 million."""
    hits, done = [], set()

    def skip(p, m):
        before = p.text[:m.start()]
        if _ID_BEFORE.search(before) or re.search(r"\[[^\]]*$", before):
            return True
        # an ungrouped code such as a patent number: US 7123456, EP1234567
        return m.group(1).isdigit() and re.search(r"[A-Z]{2}\s?$", before)

    for p, m in finditer(ctx, rule, _BIG_RANGE, roles=PROSE):
        a, b = (_scaled(int(re.sub(r"\D", "", g))) for g in m.groups())
        if a and b and a[1] == b[1] and not skip(p, m):
            hits.append(mk(rule, p, m.start(), m.end(), f"{a[0]}{EN}{b[0]} {a[1]}",
                           note="numerals with million / billion; range: word once"))
            done.add((p.idx, m.start(), m.end()))
    for p, m in finditer(ctx, rule, _BIG, roles=PROSE):
        if any(i == p.idx and s <= m.start() < e for i, s, e in done) or skip(p, m):
            continue
        sc = _scaled(int(re.sub(r"\D", "", m.group(1))))
        if sc:
            hits.append(mk(rule, p, m.start(), m.end(), f"{sc[0]} {sc[1]}", note="numerals with million / billion"))
    for p, m in finditer(ctx, rule, _WORDS_BIG, roles=PROSE):
        n = _words_value(m.group(1)) + (0.5 if m.group(2) else 0)
        num = str(int(n)) if n == int(n) else str(n)
        hits.append(mk(rule, p, m.start(), m.end(), f"{num} {m.group(3).lower()}",
                       note="numerals with million / billion, not words (also at the start of a sentence)"))
    return hits


@handler("times_figure")
def times_figure(ctx, rule):
    hits = []
    rx = r"\b(" + "|".join(NUM_WORDS[2:]) + r")(?=\s+times\b(?!\s+(?:new|roman)))"
    for p, m in finditer(ctx, rule, rx, roles=PROSE):
        hits.append(mk(rule, p, m.start(1), m.end(1), str(NUM_WORDS.index(m.group(1))), note="figure + times"))
    return hits


def _ordinal(n):
    w = num_to_words(n)
    head, _, last = w.rpartition("-")
    last = {v: k for k, v in _ORD.items()}.get(NUM_WORDS.index(last) if last in NUM_WORDS else -1) or (
        last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return (head + "-" if head else "") + last


@handler("centuries")
def centuries(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b(\d{1,2})(?:st|nd|rd|th)(?=[\s-]centur(?:y|ies)\b)", roles=PROSE):
        n = int(m.group(1))
        if 1 <= n <= 30:
            new = _ordinal(n)
            if re.search(r"(?:^|[.!?]\s+)$", p.text[:m.start()]):
                new = new[0].upper() + new[1:]
            hits.append(mk(rule, p, m.start(), m.end(), new, note="century spelled out"))
    return hits


@handler("decades")
def decades(ctx, rule):
    return [mk(rule, p, m.start(), m.end(), "", note="no apostrophe in decades")
            for p, m in finditer(ctx, rule, r"(?<=\b(?:1[5-9]|20)\d0)['’](?=s\b)", roles=PROSE + ["reference"])]


@handler("chem_bonds")
def chem_bonds(ctx, rule):
    """C=O -> C═O, C-C -> C─C (two single element symbols only)."""
    hits = []
    el = r"(?:C|N|O|H|S|P|F|Cl|Br|I|Si|M)"
    for p, m in finditer(ctx, rule, r"(?<![\w\-–=─═(])" + el + r"([=\-–])(?=" + el + r"(?![\w\-–=─═]))", roles=BODY_ROLES):
        hits.append(mk(rule, p, m.start(1), m.end(1), "═" if m.group(1) == "=" else "─",
                       note="chemical bond: ─ single, ═ double"))
    return hits


@handler("insitu_words")
def insitu_words(ctx, rule):
    return [mk(rule, p, m.start(), m.end(), " ", note="two words, no hyphen")
            for p, m in finditer(ctx, rule, r"(?<=\b[iI]n)-(?=(?:situ|vitro|vivo)\b)|(?<=\b[eE]x)-(?=situ\b)", roles=BODY_ROLES + ["heading"])]


def _names(ctx):
    """Words that are names: the chapter capitalises them mid-sentence, or Margo's name lists hold them."""
    if "names" not in ctx.cache:
        n = set()
        for p in ctx.snap.paras:
            if p.role in ("text", "abstract", "list"):
                n.update(re.findall(r"(?<=[a-z,;] )([A-Z][a-z]{2,})\b", p.text))
        for f in ("eponyms.txt", "genera.txt"):
            for ln in ctx.lex.list(f):
                n.update(w.capitalize() for w in re.split(r"[\s_]+", ln) if w)
        for ln in ctx.lex.list("trademarks.tsv"):
            n.update(w for w in re.split(r"[\t\s]+", ln) if w[:1].isupper())
        n.update(COUNTRIES)
        ctx.cache["names"] = n
    return ctx.cache["names"]


COUNTRIES = {"Africa", "America", "Asia", "Australia", "Austria", "Belgium", "Brazil", "Britain", "Canada", "China",
             "Denmark", "Egypt", "England", "Europe", "Finland", "France", "Germany", "Greece", "India", "Indonesia",
             "Iran", "Ireland", "Israel", "Italy", "Japan", "Korea", "Malaysia", "Mexico", "Netherlands", "Norway",
             "Pakistan", "Poland", "Portugal", "Russia", "Scotland", "Singapore", "Spain", "Sweden", "Switzerland",
             "Taiwan", "Thailand", "Turkey", "Vietnam", "Wales", "English", "German", "French", "Chinese", "Indian",
             "European", "American", "Celsius", "Kelvin", "Fahrenheit"}


def _sentence_case(ctx, text, first_kept=True, loose=False, keep_paren=False):
    """[(start, end, new)] for capitalised words that this chapter also writes in lower case. loose=True (tables):
    also words the chapter never uses elsewhere, unless they are names. keep_paren=True (table headings): the first
    word inside parentheses keeps its capital, "Spray drying (Conventional method)" (user's house style)."""
    v = _vocab(ctx)
    names = _names(ctx) if loose else set()
    out = []
    for m in re.finditer(r"(?<![\w–/.])(?<!\s-)([A-Z])([a-z]{2,})(?![\w])", text):
        before = text[:m.start()]
        if not re.search(r"\w", before) or re.search(r"(?:[.!?:]\s*|\([a-z]\)\s*|\(?(?:Figure|Table|Fig\.)\s[\d.]+\s*|[⇌→←↔=]\s*)$", before):
            continue
        if re.match(r"(?:Figures?|Tables?|Sections?|Chapters?|Eqs?)$", m.group(0)):
            continue
        w = m.group(0)
        if keep_paren and before.endswith("("):
            continue
        if w.lower() in v or (loose and w not in names):
            out.append((m.start(1), m.end(1), m.group(1).lower()))
    return out


@handler("caption_case")
def caption_case(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["fig_caption", "table_caption"]):
        for s, e, new in _sentence_case(ctx, p.text):
            hits.append(mk(rule, p, s, e, new, note="caption in sentence case"))
    return hits


@handler("table_case")
def table_case(ctx, rule):
    """Column headings (row 1) and body cells in sentence case."""
    want = rule.params.get("part", "head")
    hits = []
    for p in paras(ctx, rule, roles=["table_cell"]):
        if not p.table or (p.table[1] == 1) != (want == "head"):
            continue
        for s, e, new in _sentence_case(ctx, p.text, loose=True, keep_paren=want == "head"):
            hits.append(mk(rule, p, s, e, new, note="table text in sentence case"))
    return hits


@handler("slash_space")
def slash_space(ctx, rule):
    """'steel / glass' -> 'steel/glass'."""
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=[A-Za-z)])[ \u00a0\u2009]+/[ \u00a0\u2009]*(?=[A-Za-z(])|"
                                    r"(?<=[A-Za-z)])[ \u00a0\u2009]*/[ \u00a0\u2009]+(?=[A-Za-z(])", roles=ALL_NUM_ROLES):
        if re.search(r"(?:https?:|www\.)\S*$", p.text[:m.start()]):
            continue
        hits.append(mk(rule, p, m.start(), m.end(), "/", note="no spaces around the slash"))
    return hits


@handler("list_item_case")
def list_item_case(ctx, rule):
    """Run-in list items continue the sentence: '..., and (3) Drying' -> '(3) drying'. Names
    (capitalised mid-sentence elsewhere in the chapter, or in Margo's name lists) keep their capital."""
    names = _names(ctx)
    hits = []
    rx = r"(?:,|;|\band|\bor)\s+\((?:\d{1,2}|[ivx]{1,4}|[a-h])\)\s+([A-Z])([a-z]{2,})\b"
    for p, m in finditer(ctx, rule, rx, roles=["text", "abstract", "list"]):
        w = m.group(1) + m.group(2)
        if w not in names and not re.search(r"[A-Z]", m.group(2)):
            hits.append(mk(rule, p, m.start(1), m.end(1), m.group(1).lower(),
                           note="run-in list item continues the sentence: lower case"))
    return hits


@handler("table_time_space")
def table_time_space(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![\w.,])(\d+(?:\.\d+)?)( ?)(?=(?:h|s|d|min|wk|mo|yr)(?![\w−⁻-]))", roles=["table_cell"]):
        if m.group(2) != THIN:
            hits.append(mk(rule, p, m.start(2), m.end(2), THIN, note="thin space before the time unit"))
    return hits


@handler("abstract_colon")
def abstract_colon(ctx, rule):
    hits = []
    for p in ctx.snap.paras:
        m = re.match(r"\s*Abstract(\s*:)\s*$", p.text, re.I)
        if m:
            hits.append(mk(rule, p, m.start(1), m.end(1), "", note="no colon after “Abstract”"))
    return hits


@handler("affil_state")
def affil_state(ctx, rule):
    """State or province only for the US, Canada and Australia."""
    keep = [s.lower() for s in (ctx.p("opener.affiliation_states_for") or [])] + ["us", "u.s.a.", "usa"]
    states = {
        "india": "Andhra Pradesh|Arunachal Pradesh|Assam|Bihar|Chhattisgarh|Goa|Gujarat|Haryana|Himachal Pradesh|"
                 "Jharkhand|Karnataka|Kerala|Madhya Pradesh|Maharashtra|Manipur|Meghalaya|Mizoram|Nagaland|Odisha|"
                 "Punjab|Rajasthan|Sikkim|Tamil ?Nadu|Telangana|Tripura|Uttar Pradesh|Uttarakhand|West Bengal",
        "china": r"[A-Z][a-z]+ Province|Hebei|Henan|Hubei|Hunan|Jiangsu|Jiangxi|Zhejiang|Guangdong|Shandong|Shanxi|"
                 "Shaanxi|Sichuan|Yunnan|Anhui|Fujian|Liaoning|Gansu|Jilin|Heilongjiang|Guizhou|Hainan|Qinghai"}
    hits = []
    for p in paras(ctx, rule, roles=["affiliation"]):
        t = p.text.rstrip()
        country = t.rstrip(".").split(",")[-1].strip().lower()
        if country in keep:
            continue
        key = next((k for k in states if country.endswith(k)), None)
        if not key:
            continue
        m = re.search(r",\s*(?:" + states[key] + r")(?=,\s*[A-Z][\w ']+\.?$)", t)
        if m:
            hits.append(mk(rule, p, m.start(), m.end(), "", note="state only for US, Canada, Australia"))
    return hits


@handler("affil_street")
def affil_street(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["affiliation"]):
        m = re.search(r"\bNo\.?\s?\d+[^,]*,\s*(?:[^,]*\b(?:Road|Street|Avenue|Lane|District|Lu|Rd\.?|St\.?)\b[^,]*,\s*)*", p.text)
        if m:
            hits.append(mk(rule, p, m.start(), m.end(), "", note="delete street details"))
    return hits


@handler("emails_semicolon")
def emails_semicolon(ctx, rule):
    rx = r"(?<=[\w-]\.[a-z]{2})(?:,\s*|\s+and\s+)(?=[\w.+-]+@)|(?<=[\w-]\.[a-z]{3})(?:,\s*|\s+and\s+)(?=[\w.+-]+@)"
    return [mk(rule, p, m.start(), m.end(), "; ", note="semicolon between e-mail addresses")
            for p, m in finditer(ctx, rule, rx, roles=["corresp", "affiliation", "author"], protect=False)]


@handler("orcid_format")
def orcid_format(ctx, rule):
    """Orcid ID: Name 0000-… -> ORCID: Name: 0000-…"""
    hits = []
    num = r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]"
    for p in paras(ctx, rule, roles=["corresp", "affiliation", "author"]):
        if not re.search(num, p.text):
            continue
        m = re.match(r"\s*(O(?:rcid|RCID|RCiD)(?:\s*(?:ID|iD|id))?)\s*:?\s*", p.text)
        if m and p.text[:m.end()].strip() != "ORCID:":
            hits.append(mk(rule, p, m.start(1), m.end(), "ORCID: ", note="ORCID: Name: number"))
        for n in re.finditer(r"(?<=[A-Za-z])\s+(?=" + num + ")", p.text):
            if not (m and n.start() < m.end()):
                hits.append(mk(rule, p, n.start(), n.end(), ": ", note="ORCID: Name: number"))
        for n in re.finditer(r"(?:(?<=:)|(?<=ID)|(?<=ORCID))\s*(?=" + num + ")", p.text):
            if m and n.start() <= m.end():
                hits.append(mk(rule, p, n.start(), n.end(), None, mode=FLAG,
                               query="AU: Please give the name of the author this ORCID belongs to."))
    return hits


@handler("ref_initials_space")
def ref_initials_space(ctx, rule):
    return [mk(rule, p, m.start(), m.start(), " ", note="space between author initials")
            for p, m in finditer(ctx, rule, r"(?<=\b[A-Z]\.)(?=[A-Z]\.(?:[A-Z]\.)*[\s-][A-Z]?)", roles=["reference"])]


@handler("ref_volume_comma")
def ref_volume_comma(ctx, rule):
    return [mk(rule, p, m.start(), m.end(), ", ", note="commas between the parts of a journal reference")
            for p, m in finditer(ctx, rule, r"(?<=\d|\)):\s*(?=e?\d+(?:[-–]\d+)?\.?\s*(?:$|https?:|doi))",
                                 roles=["reference"], flags=re.I)]


@handler("nested_brackets")
def nested_brackets(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\([^()]{1,60}(\(([a-z]|[a-z]{3,}[^()]{0,30})\))[^()]{0,60}\)", roles=PROSE):
        hits.append(mk(rule, p, m.start(1), m.end(1), "[" + m.group(2) + "]", note="[ ] inside ( )"))
    return hits


@handler("figure_panels")
def figure_panels(ctx, rule):
    """Fig. 15.2. a -> Figure 15.2a; Figure 1.4 a-c -> Figure 1.4a–c; (A) First … (B) Second -> (a) … (b)"""
    hits = []
    rx = r"\b(?:Fig(?:ure)?s?\.?\s*)\d+\.\d+(\.?\s+)([a-h])(?:\s?([-–,])\s?([a-h]))?(?=[),;.\s]|$)"
    for p, m in finditer(ctx, rule, rx, roles=PROSE):
        if not m.group(3) and m.group(2) == "a" and not re.match(r"\s*[),;.]|$", p.text[m.end():]):
            continue                                  # "Figure 2.1 a schematic …"
        new = m.group(2) + ((EN if m.group(3) != "," else ",") + m.group(4) if m.group(3) else "")
        hits.append(mk(rule, p, m.start(1), m.end(), new, note="panel letter joined to the figure number"))
    for p in paras(ctx, rule, roles=["fig_caption"]):
        ms = list(re.finditer(r"\(([A-H])\)", p.text))
        if len(ms) >= 2 and ms[0].group(1) == "A":
            hits += [mk(rule, p, m.start(1), m.end(1), m.group(1).lower(), note="lowercase panel letters") for m in ms]
    return hits


@handler("citation_brackets")
def citation_brackets(ctx, rule):
    """Baker et al. 7 reported -> Baker et al. [7] reported"""
    hits = []
    for p, m in finditer(ctx, rule, r"(?<=\bet al\.)\s+(\d{1,3}(?:\s?[-–,]\s?\d{1,3})*)(?=\s+[a-z]|[,;.)])", roles=PROSE):
        hits.append(mk(rule, p, m.start(), m.end(), " [" + re.sub(r"\s?[-–]\s?", EN, m.group(1)).replace(", ", ",") + "]",
                       note="citation in square brackets"))
    return hits


@handler("serial_symbols")
def serial_symbols(ctx, rule):
    """Pt, Pd and Au -> Pt, Pd, and Au (element symbols, formulas and abbreviations only)."""
    tok = r"(?:[A-Z][a-z]?[A-Z0-9][A-Za-z0-9]*|[A-Z][a-z]?)"
    rx = r"(?<![\w.\-])" + tok + r"(?:, " + tok + r")+(?= (?:and|or) " + tok + r"(?![\w.]))"
    return [mk(rule, p, m.end(), m.end(), ",", note="serial comma") for p, m in finditer(ctx, rule, rx, roles=PROSE)]


@handler("genus_capital")
def genus_capital(ctx, rule):
    genera = {g.lower(): g for g in ctx.lex.list("genera.txt")}
    rx = r"(?<![\w-])(" + "|".join(map(re.escape, genera)) + r")(?=\s[a-z]{4,}(?:us|um|is|a|i|ae|ns|li)\b)"
    return [mk(rule, p, m.start(), m.start() + 1, m.group(1)[0].upper(), note="genus starts with a capital")
            for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES + ["heading"])] if genera else []


@handler("abbrev_expansion_case")
def abbrev_expansion_case(ctx, rule):
    """Dissolved Organic Carbon (DOC) -> dissolved organic carbon (DOC)"""
    hits = []
    v = _vocab(ctx)
    for p, m in finditer(ctx, rule, r"((?:\b[A-Z][a-z]+[\s-]){2,6})\(([A-Z]{2,6})s?\)", roles=["text", "abstract", "list"]):
        words = list(re.finditer(r"[A-Z][a-z]+", m.group(1)))[-len(m.group(2)):]
        if "".join(w.group(0)[0] for w in words) != m.group(2):
            continue
        if not all(w.group(0).lower() in v for w in words):
            continue                                  # an organisation or other proper name
        for k, w in enumerate(words):
            s = m.start(1) + w.start()
            if k == 0 and re.search(r"(?:^|[.!?:]\s+)$", p.text[:s]):
                continue
            hits.append(mk(rule, p, s, s + 1, w.group(0)[0].lower(), note="expanded abbreviation in lower case"))
    return hits


@handler("percent_basis")
def percent_basis(ctx, rule):
    hits = []
    for p, m in finditer(ctx, rule, r"\b\d+(?:\.\d+)?\s?%\s(?=(?:HCl|NaOH|KOH|H2SO4|HNO3|NaCl|KCl|H2O2|HF)\b)", roles=PROSE):
        hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG,
                       query="AU: Please state the basis of this percentage (w/v, v/v or w/w)."))
    return hits


@handler("formula_space")
def formula_space(ctx, rule):
    """H2 O(l) -> H2O(l) in running text and tables."""
    rx = r"(?<=\b[A-Z]\d) (?=O(?:\d|\(|\b(?![a-z])))"
    return [mk(rule, p, m.start(), m.end(), "", note="no space inside a formula")
            for p, m in finditer(ctx, rule, rx, roles=BODY_ROLES)
            if not re.search(r"[→⇌⇄↔]", p.text)]            # reaction equations: rule 14.4-eqsp


@handler("weekday_comma")
def weekday_comma(ctx, rule):
    rx = r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day(?=\s\d{1,2}\s[A-Z][a-z]+)"
    return [mk(rule, p, m.end(), m.end(), ",", note="comma after the weekday")
            for p, m in finditer(ctx, rule, rx, roles=PROSE)]


@handler("molecule_count")
def molecule_count(ctx, rule):
    """3KCl -> 3 KCl (two or more elements; not inside a longer formula or a reaction equation)."""
    from rules.chemistry import parse_formula
    hits = []
    for p, m in finditer(ctx, rule, r"(?<![\w.,·•)\]-])(\d)(?=([A-Z][A-Za-z0-9()]{2,})\b)", roles=PROSE):
        els = parse_formula(m.group(2))
        if els and len(set(els)) >= 2 and not re.search(r"[→⇌⇄↔]", p.text):
            hits.append(mk(rule, p, m.end(1), m.end(1), THIN, note="thin space after the molecule count"))
    return hits


@handler("equation_end_punct")
def equation_end_punct(ctx, rule):
    if ctx.profile.get("equation_punctuation", True):
        return []
    hits = []
    for p in paras(ctx, rule, roles=["equation"]):
        m = re.search(r"(?<=[\w+\-−⁺⁻)\]])[,;.]\s*$", p.text)
        if m:
            hits.append(mk(rule, p, m.start(), m.start() + 1, "", note="no punctuation after chemistry equations"))
    return hits


@handler("heading_number_period")
def heading_number_period(ctx, rule):
    hits = []
    for p in paras(ctx, rule, roles=["heading"]):
        m = re.match(r"\s*\d+(?:\.\d+)*(\.)(?=\s)", p.text)
        if m:
            hits.append(mk(rule, p, m.start(1), m.end(1), "", note="no period after the heading number"))
    return hits


@handler("ref_fonts")
def ref_fonts(ctx, rule):
    """Journal references: journal name italic; year, volume and pages roman (not bold)."""
    hits = []
    for p, m in finditer(ctx, rule, r"(?:(?<=[,.]\s)([A-Z][^,\d]{2,70}?),?\s)?((?:19|20)\d\d),\s(\d{1,4})(?=[,(\s])", roles=["reference"]):
        for g in (2, 3):
            if ctx.font(p.idx, m.start(g), m.end(g)).get("bold") is True:
                hits.append(mk(rule, p, m.start(g), m.end(g), None, fmt=[(m.start(g), m.end(g), {"bold": False})],
                               note="year and volume in roman, not bold"))
        if m.group(1) and ctx.font(p.idx, m.start(1), m.end(1)).get("italic") is False:
            hits.append(mk(rule, p, m.start(1), m.end(1), None, mode=CONFIRM,
                           fmt=[(m.start(1), m.end(1), {"italic": True})], note="journal name in italics"))
    return hits

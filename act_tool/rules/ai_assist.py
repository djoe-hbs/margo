"""AI-assisted checks (Gemini). Every suggestion is review-only: edits pause for Accept/Skip/Edit and
queries pause for approval, whatever the run's "ask" setting.

All selected AI checks are answered in ONE pass over the document (paragraphs are batched, several
checks per request) and cached by paragraph text, so Preview followed by Apply costs one pass.
A suggestion is used only if its quote is found verbatim in the paragraph and passes the check's
sanity test (e.g. the colon rule may only lowercase one letter).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import ai
from console import con
from core import CONFIRM, FLAG, overlaps, protected_spans
from engine import handler, mk

SEND_ROLES = ["text", "abstract", "list", "fig_caption", "table_caption", "table_note"]
CHUNK_CHARS = 7000
WORKERS = 3

CHECKS = {
    "AI-COLON": dict(kind="edit", text=(
        "ACT 1.16 lowercase after a colon: the first word after a colon in running text is lowercase, unless it is a "
        "proper noun (people's names such as Smith, places, organisations, named methods), an acronym or symbol, "
        "the colon introduces two or more complete sentences, a question, or a displayed list or quotation. If you "
        "are not sure whether the word is a proper noun, do not report it. Report only words that should become "
        "lowercase; replacement = the same quote with that single letter lowercased.")),
    "AI-TITLES": dict(kind="italic", text=(
        "ACT 4.1 italic titles: titles of published works (books, journals, newspapers, magazines, reports published "
        "as books), films, TV/radio series, plays, long poems, albums, paintings, video games, and names of ships or "
        "spacecraft are italic. Report only titles that are NOT inside <i>…</i>. quote = the exact title only; leave "
        "replacement empty. Do not report article or chapter titles, software, organisations, standards or Latin terms.")),
    "AI-NUMSTART": dict(kind="edit", text=(
        "ACT 2.14 a sentence must not begin with a numeral (digits). For each sentence that starts with digits, "
        "quote from the numeral to the end of its clause and give a replacement that does not start with a numeral "
        "(spell out a small number, or reword, e.g. 'A total of 250 samples were…'; for a year, reword, e.g. "
        "'In 1998, the first…' rather than spelling the year out). Keep meaning and units unchanged.")),
    "AI-INCL": dict(kind="edit_query", text=(
        "ACT 0.7 inclusive language: wording that is gendered, ableist, racially or culturally insensitive, or "
        "otherwise non-inclusive where a neutral alternative exists (e.g. 'manpower', 'master/slave', 'blacklist', "
        "'he' for an unspecified person, 'suffers from', 'normal people'). Do not report technical terms used "
        "correctly (master equation, master curve). Make the change: replacement = the quote with the wording "
        "replaced by the best-fitting neutral alternative (e.g. 'ED is the master of' -> 'ED is the basis of'), and "
        "query = a short query telling the author what was changed and asking them to confirm.")),
    "AI-GENE": dict(kind="query", text=(
        "ACT 14.5.25–26 genes and proteins: gene symbols are italic, protein names roman. Report a gene symbol used "
        "as a gene that is not inside <i>…</i>, or a protein name that is inside <i>…</i>. Do not report a symbol "
        "the sentence itself identifies as a protein (e.g. 'the protein p53', 'p53 protein levels') or that is "
        "already correctly formatted. Write an author query asking to confirm gene vs protein, since this needs "
        "the author's knowledge.")),
    "AI-GRAMMAR": dict(kind="edit", text=(
        "Grammar and slips: subject–verb agreement, wrong or missing articles, wrong word forms, doubled or missing "
        "words, obvious misspellings (including clearly misspelled well-known place names, e.g. 'Wadonga, Victoria' "
        "-> 'Wodonga, Victoria'), wrong prepositions. Correct them directly; do not query them. Minimal corrections "
        "only. Never rephrase for style and never change technical terms, numbers, units, chemical formulas, "
        "citations, people's names or spelling variants (US/UK is handled elsewhere). replacement = the corrected "
        "quote.")),
    "AI-PARALLEL": dict(kind="edit", text=(
        "Faulty parallel structure: items of a series or list (often separated by semicolons) that do not share the "
        "same grammatical form, e.g. '…; electro-Fenton processes for oxidation; and electrochemical leaching can "
        "also be employed for dissolution' -> '…; electro-Fenton processes for oxidation; and electrochemical "
        "leaching for dissolution'. Rewrite only the item(s) that break the pattern so the sentence reads clearly; "
        "keep the author's terms and meaning. Do not query; make the edit. replacement = the corrected quote.")),
}

SYSTEM = (
    "You are a meticulous copyeditor for Wiley books applying the ACT copyediting guidelines. "
    "Report only problems covered by the checks listed in the request. Never rewrite for style.\n"
    "Edit, don't ask: when the correct fix is clear, give it as a replacement. Never write queries that ask the "
    "author to add or provide a reference or citation, comment on how a section begins or on the logic of the "
    "argument, ask to expand an abbreviation, ask whether a sentence is clear, or ask the author to confirm a "
    "routine edit (dates, spelling, punctuation).\n"
    "Output rules:\n"
    "- 'p' is the paragraph number exactly as given.\n"
    "- 'check' is the id of the check the problem belongs to.\n"
    "- 'quote' is copied character for character from that paragraph (without <i> tags), contains the problem and "
    "is long enough to be unique in the paragraph (normally 3–10 words).\n"
    "- 'replacement' is the corrected version of exactly that quote (edit checks only, otherwise empty).\n"
    "- 'query' is a short, polite author query starting with 'AU:' (only for checks that ask for one, otherwise "
    "empty).\n"
    "- 'reason' is one short sentence a copyeditor would understand.\n"
    "- Text between <i> and </i> is already italic.\n"
    "If nothing needs attention return {\"items\": []}."
)

# ------------------------------------------------------------------ session state
_cache: dict = {}            # (check, model, text hash) -> [items]
_lock = threading.Lock()
_job = {"ids": [], "token": 0, "failed": None, "progress": None, "seen": {}}   # seen: (check, para) -> items


def begin_job(rule_ids, progress=None):
    """Called by the runner before each Preview/Apply with the selected rule ids."""
    _job["ids"] = [r for r in rule_ids if r in CHECKS]
    _job["token"] += 1
    _job["failed"] = None
    _job["progress"] = progress
    _job["seen"] = {}


def clear_cache():
    with _lock:
        _cache.clear()


def _h(text):
    return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()


def _eligible(p):
    return p.role in SEND_ROLES and len(p.text.strip()) >= 25 and re.search(r"[A-Za-z]{3}", p.text)


def _marked(ctx, need_italic):
    """paragraph idx -> text with <i>…</i> around italic spans (only if an italic-aware check runs)."""
    if not need_italic:
        return {}
    spans = {}
    for (pi, s, e, _props) in ctx.formatted("italic"):
        spans.setdefault(pi, []).append((s, e))
    out = {}
    for pi, ss in spans.items():
        t = ctx.snap.paras[pi].text
        res, last = [], 0
        for s, e in sorted(ss):
            if s < last:
                continue
            res += [t[last:s], "<i>", t[s:e], "</i>"]
            last = e
        res.append(t[last:])
        out[pi] = "".join(res)
    return out


def _schema(check_ids):
    return {"type": "OBJECT", "properties": {"items": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {"p": {"type": "INTEGER"}, "check": {"type": "STRING", "enum": list(check_ids)},
                       "quote": {"type": "STRING"}, "replacement": {"type": "STRING"},
                       "query": {"type": "STRING"}, "reason": {"type": "STRING"}},
        "required": ["p", "check", "quote", "reason"]}}}, "required": ["items"]}


def _language(profile):
    if profile.get("language") == "de":
        return "German (Duden)"
    return "English, " + ("British (Oxford) spelling" if str(profile.get("spelling", "US")).upper() in ("UK", "GB", "OED")
                          else "American (Merriam-Webster) spelling")


def _clean(t):
    """Lone UTF-16 surrogates (possible in Word text) can't be sent as JSON; replace 1:1 so offsets still match."""
    return re.sub(r"[\ud800-\udfff]", "\ufffd", t)


def _ask(svc, lang, chunk, marked):
    cids = sorted({c for _, _, miss in chunk for c in miss})
    paras = [{"p": p.idx, "text": _clean(marked.get(p.idx, p.text))} for p, _, _ in chunk]
    prompt = (f"Language: {lang}.\nChecks:\n" + "\n".join(f"- {c}: {CHECKS[c]['text']}" for c in cids)
              + "\n\nParagraphs (JSON):\n" + json.dumps(paras, ensure_ascii=False))
    data, label, secs = svc.generate_json(SYSTEM, prompt, _schema(cids))
    items = data.get("items")
    return (items if isinstance(items, list) else []), label, secs


def _work(svc, lang, chunk, marked, depth=0):
    """-> [(sub_chunk, items|None, label, secs, error)]. A bad answer splits the batch to isolate the cause."""
    try:
        items, label, secs = _ask(svc, lang, chunk, marked)
        return [(chunk, items, label, secs, None)]
    except ai.AIBadAnswer as e:
        if len(chunk) > 1 and depth < 4:
            con.warn(f"{e} Splitting a batch of {len(chunk)} paragraphs and retrying.", "Gemini")
            mid = len(chunk) // 2
            return _work(svc, lang, chunk[:mid], marked, depth + 1) + _work(svc, lang, chunk[mid:], marked, depth + 1)
        return [(chunk, None, "", 0, str(e))]


def _run_pass(ctx, checks, svc):
    """Fill the cache for every eligible paragraph and every selected check."""
    model = svc.model
    todo = []
    for p in ctx.snap.paras:
        if not _eligible(p):
            continue
        h = _h(p.text)
        # answered earlier in this run (the text may since have changed through accepted edits): reuse
        missing = [c for c in checks if (c, model, h) not in _cache and (c, p.idx) not in _job["seen"]]
        if missing:
            todo.append((p, h, missing))
    if not todo:
        return
    marked = _marked(ctx, any(CHECKS[c]["kind"] == "italic" or c == "AI-GENE" for c in checks))
    chunks, cur, size = [], [], 0
    for item in todo:
        n = len(item[0].text)
        if cur and size + n > CHUNK_CHARS:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(item)
        size += n
    if cur:
        chunks.append(cur)
    total_chars = sum(len(p.text) for p, _, _ in todo)
    con.info(f"Sending {len(todo)} paragraphs ({total_chars:,} characters) to {model} in {len(chunks)} "
             f"request(s) for: {', '.join(checks)}", "Gemini")
    lang = _language(ctx.profile)
    done, ok_batches, skipped = 0, 0, []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(_work, svc, lang, c, marked) for c in chunks]
        try:
            for f in as_completed(futs):
                for chunk, items, label, secs, err in f.result():
                    if err:
                        skipped += [p.idx + 1 for p, _, _ in chunk]
                        con.warn(f"Paragraph(s) {', '.join(str(p.idx + 1) for p, _, _ in chunk)} not checked: {err}", "Gemini")
                        continue
                    ok_batches += 1
                    by = {}
                    for it in items:
                        if isinstance(it, dict):
                            by.setdefault((it.get("check"), it.get("p")), []).append(it)
                    with _lock:
                        for p, h, miss in chunk:
                            for c in miss:
                                _cache[(c, model, h)] = _job["seen"][(c, p.idx)] = by.get((c, p.idx), [])
                    con.info(f"Batch: {len(items)} suggestion(s) for {len(chunk)} paragraph(s) via {label} in {secs:.1f} s",
                             "Gemini")
                done += 1
                if _job["progress"]:
                    _job["progress"](done, len(chunks))
        except BaseException:
            svc.cancel.set()           # stop the other workers quickly
            for f in futs:
                f.cancel()
            raise
    if not ok_batches:
        raise ai.AIError("Gemini could not check any paragraph: " + ("see the Console" if skipped else "no answer"))
    if skipped:
        con.warn(f"{len(skipped)} paragraph(s) could not be checked by Gemini (see above); the rest were.", "Gemini")
    con.ok(f"Gemini review finished in {time.time() - t0:.0f} s", "Gemini")


# ------------------------------------------------------------------ matching the answer back to the text
_NORM = {}
for _c in "\u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000\t":
    _NORM[ord(_c)] = " "
for _c in "\u2018\u2019\u201a\u201b\u2032":
    _NORM[ord(_c)] = "'"
for _c in "\u201c\u201d\u201e\u201f\u2033":
    _NORM[ord(_c)] = '"'
for _c in "\u2010\u2011":
    _NORM[ord(_c)] = "-"


def _norm(s):
    """Character-for-character normalisation (same length), so offsets map straight back."""
    return (s or "").translate(_NORM)


def _plain(s):
    return re.sub(r"</?i>", "", s or "")


def _locate(text, quote, used):
    """Offset of the next unused occurrence of quote (exact first, then ignoring space/quote variants)."""
    for hay, needle in ((text, quote), (_norm(text), _norm(quote))):
        k = hay.find(needle)
        while k >= 0 and (k, k + len(needle)) in used:
            k = hay.find(needle, k + 1)
        if k >= 0:
            return k
    return -1


def _merge(orig, repl):
    """Apply the model's replacement but keep the manuscript's own thin spaces, curly quotes, etc.
    wherever the model only 'changed' them by normalising."""
    no, nr = _norm(orig), _norm(repl)
    out = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, no, nr, autojunk=False).get_opcodes():
        out.append(orig[a1:a2] if op == "equal" else repl[b1:b2])
    return "".join(out)


_PROPER_CTX = {"et", "and", "&"}


def _looks_proper(word, text, after):
    """Evidence that a capitalised word after a colon is a name: used capitalised mid-sentence in the document
    (whole-document word census set by the handler), followed by 'et al.', or all caps / mixed caps."""
    if len(word) > 1 and (word.isupper() or any(c.isupper() for c in word[1:])):
        return True
    if re.match(r"\s+et al\b", after) or re.match(r"\s+(?:and|&)\s+[A-Z][a-z]+\b", after):
        return True
    caps, low = _census.get(word, 0), _census.get(word.lower(), 0)
    return caps > 0 and low == 0


_census = {}


def _take_census(paras):
    """Count words used capitalised in mid-sentence positions vs lowercase anywhere."""
    _census.clear()
    for p in paras:
        for m in re.finditer(r"(?<![.!?:]\s)(?<!^)\b([A-Za-z][a-z'\-]+)\b", p.text):
            w = m.group(1)
            k = m.start()
            if re.fullmatch(r"\W*", p.text[:k]) or re.search(r"[.!?:]['\u2019\u201d\")\]]?\s+['\u2018\u201c\"(\[]?$",
                                                             p.text[max(0, k - 6):k]):
                continue
            _census[w] = _census.get(w, 0) + 1


_SENT_START = re.compile(r"(?:^|[.!?]['\u2019\u201d\")\]]?\s+)['\u2018\u201c\"(\[]?$")


def _validate(check, text, k, quote, repl, kind=None):
    """-> (ok, why). Rule-specific sanity checks on the suggestion and where it sits."""
    kind = kind or CHECKS[check]["kind"]
    if kind == "italic":
        if not (2 <= len(quote) <= 150) or not re.search(r"[A-Za-z]", quote):
            return False, "implausible title"
        return True, ""
    if kind == "query":
        return (len(quote) <= 300), "quote too long"
    if check == "AI-PARALLEL":
        if not repl or repl == quote:
            return False, "no change"
        ratio = difflib.SequenceMatcher(None, quote, repl).ratio()
        if ratio < 0.5 or abs(len(repl) - len(quote)) > 80:
            return False, "too large a rewrite"
        return True, ""
    if not repl or repl == quote:
        return False, "no change"
    if check == "AI-COLON":
        diff = [n for n, (a, b) in enumerate(zip(quote, repl)) if a != b]
        if len(quote) != len(repl) or len(diff) != 1:
            return False, "changes more than one letter"
        n = diff[0]
        a, b = quote[n], repl[n]
        if not (a.isupper() and b == a.lower()):
            return False, "not a lowercase change"
        word = re.match(r"[A-Za-z][\w'\-]*", quote[n:])
        if word and _looks_proper(word.group(0), text, text[k + n + len(word.group(0)):]):
            return False, "looks like a proper noun"
        before = text[:k + n]
        if not re.search(r":\s+['\u2018\u201c\"(]?$", before):
            return False, "letter is not right after a colon"
        return True, ""
    if check == "AI-NUMSTART":
        if not quote[:1].isdigit() or repl[:1].isdigit():
            return False, "quote must start with a numeral"
        if not _SENT_START.search(text[:k]):
            return False, "numeral is not at the start of a sentence"
        return True, ""
    ratio = difflib.SequenceMatcher(None, quote, repl).ratio()
    if ratio < 0.6 or abs(len(repl) - len(quote)) > 40:
        return False, "too large a rewrite"
    return True, ""


UNWANTED_QUERY = re.compile(
    r"\b(?:add|provide|include|insert|supply|give)\b[^.]{0,40}\b(?:reference|citation|source)s?\b|"
    r"\b(?:reference|citation)s?\s+(?:is|are)\s+(?:missing|needed|required)|"
    r"\b(?:section|paragraph|chapter)\s+(?:starts|begins|opens)\b|no\s+approach\s+is\s+mentioned|"
    r"\bexpan(?:d|ded|ding|sion)\b|\bspell\s+out\b|"
    r"\b(?:is|was|seems)\s+(?:not|un)\s*clear\b|\bunclear\b|"
    r"\b(?:date|spelling|punctuation)\s+(?:has\s+been\s+|was\s+)?changed\b|\bplease\s+check\s+the\s+spelling\b",
    re.I)


@handler("ai_review")
def ai_review(ctx, rule):
    svc = ai.get()
    if not svc or not svc.ready():
        con.warn(f"{rule.id} skipped: AI assist is off or has no API key", "Gemini")
        return []
    checks = list(dict.fromkeys(_job["ids"] or [rule.id]))
    if rule.id not in checks:
        checks.append(rule.id)
    if _job["failed"] == _job["token"]:
        raise ai.AIError("Gemini was unavailable earlier in this run")
    try:
        _run_pass(ctx, checks, svc)
    except ai.AICancelled:
        con.warn("Gemini review cancelled", "Gemini")
        return []
    except Exception as e:
        _job["failed"] = _job["token"]
        con.error(str(e), "Gemini")
        raise
    finally:
        svc.cancel.clear()

    hits, rejected = [], {}
    if rule.id == "AI-COLON":
        _take_census(ctx.snap.paras)
    model = svc.model
    italic = None
    kind = CHECKS[rule.id]["kind"]
    from core import back_matter
    back = back_matter(ctx.snap)
    for p in ctx.snap.paras:
        if not _eligible(p):
            continue
        items = _cache.get((rule.id, model, _h(p.text)))
        if items is None:
            items = _job["seen"].get((rule.id, p.idx), [])
        used, seen = set(), {}
        prot = protected_spans(p.text)
        for it in items:
            quote = _plain(it.get("quote") if isinstance(it.get("quote"), str) else "")
            repl = _plain(it.get("replacement") if isinstance(it.get("replacement"), str) else "")
            sig = (quote, repl, (it.get("query") or "") if isinstance(it.get("query"), str) else "")
            if not quote.strip():
                continue
            # the same suggestion twice is fine only if the phrase really occurs that often
            seen[sig] = seen.get(sig, 0) + 1
            if seen[sig] > max(p.text.count(quote), _norm(p.text).count(_norm(quote))):
                continue
            k = _locate(p.text, quote, used)
            if k < 0:
                rejected["quote not found in the paragraph"] = rejected.get("quote not found in the paragraph", 0) + 1
                continue
            e = k + len(quote)
            orig = p.text[k:e]
            if overlaps(prot, k, e):
                rejected["touches a URL, DOI or code"] = rejected.get("touches a URL, DOI or code", 0) + 1
                continue
            ek = "query" if (kind == "edit_query" and not repl.strip()) else kind
            if ek in ("edit", "edit_query"):
                repl = _merge(orig, repl)
            q_raw = it.get("query") if isinstance(it.get("query"), str) else ""
            if ek == "query" and q_raw and UNWANTED_QUERY.search(q_raw):
                rejected["unnecessary query"] = rejected.get("unnecessary query", 0) + 1
                continue
            if ek == "query" and p.idx in back:
                rejected["query in acknowledgments/back matter"] = rejected.get("query in acknowledgments/back matter", 0) + 1
                continue
            ok, why = _validate(rule.id, p.text, k, orig, repl, ek)
            if not ok:
                rejected[why] = rejected.get(why, 0) + 1
                continue
            used.add((k, e))
            reason = (it.get("reason") or "").strip() if isinstance(it.get("reason"), str) else ""
            note = (reason + " · " if reason else "") + "suggested by Gemini"
            if ek == "edit":
                h = mk(rule, p, k, e, repl, mode=CONFIRM, note=note)
            elif ek == "edit_query":
                # change it, then ask the author to confirm (ACT 0.7 practice)
                q = q_raw.strip()
                if not q or UNWANTED_QUERY.search(q) and not re.search(r"confirm|check", q, re.I):
                    q = f"AU: “{orig}” has been changed to “{repl}”. Please check."
                if not q.startswith("AU:"):
                    q = "AU: " + q
                h = mk(rule, p, k, e, repl, mode=FLAG, query=q, note=note)
            elif ek == "italic":
                if italic is None:
                    italic = {}
                    for (pi, s, en, _x) in ctx.formatted("italic"):
                        italic.setdefault(pi, []).append((s, en))
                if any(s <= k and en >= e for s, en in italic.get(p.idx, [])):
                    continue
                h = mk(rule, p, k, e, None, mode=CONFIRM, note=note, fmt=[(k, e, {"italic": True})])
            else:
                q = it.get("query") if isinstance(it.get("query"), str) else ""
                q = q.strip() or f"AU: Please check “{orig}”. {reason}".strip()
                if not q.startswith("AU:"):
                    q = "AU: " + q
                h = mk(rule, p, k, e, None, mode=FLAG, query=q, note=note)
            h.ai = True
            hits.append(h)
    if rejected:
        con.info(f"{rule.id}: ignored {sum(rejected.values())} suggestion(s) – "
                 + "; ".join(f"{n}× {w}" for w, n in rejected.items()), "Gemini")
    con.info(f"{rule.id}: {len(hits)} suggestion(s) to review", "Gemini")
    return hits

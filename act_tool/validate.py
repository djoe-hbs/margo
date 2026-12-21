"""Validate a copyedit against the style rules and sort every finding into the rows of the report rulebook.

    Fixed          the edit gives the result the rule asks for (or the query was raised)
    Missed         the rule still finds the error in the edited text
    Wrong Change   the edited place still breaks, or now breaks, the rule
    Query Pending  a person has to decide: no rule matches the edit, or the rule is not certain enough

Only reads: the document is never changed.
"""
from __future__ import annotations

import copy
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import yaml

from core import AUTO, FLAG, Ctx, apply_hits_to_text, minimal_diff
from engine import HERE, scan_rule
from revisions import DEL, INS, KEEP, PROPS

# Labels the team uses; they appear as they are in the app and in the Excel report.
CORRECT, MISSED, WRONG, REVIEW = "Fixed", "Missed", "Wrong Change", "Query Pending"
STATUSES = [CORRECT, MISSED, WRONG, REVIEW]
_RANK = {CORRECT: 0, REVIEW: 1, MISSED: 2, WRONG: 3}
# short paragraphs are shown whole, with all their changes of one kind in one row, like the sample sheet
WHOLE = {"heading", "chapter_title", "fig_label", "table_label", "fig_caption", "table_caption", "keywords", "author",
         "corresp", "abstract_title", "keywords_title", "ref_title", "equation"}
# Their "possible misses" were mostly wrong on the test chapter: used only to confirm edits that were made.
CONFIRM_ONLY = {"SERIAL"}
NOT_OFFLINE = {"14.1-EQ", "14.4-EQBAL"}        # need Word's equation objects

# Rules whose certainty differs from their Apply mode, from the hand-checked results (tests/test_validate.py).
TRUSTED: set = {"ABBR-once"}         # checked on c02 and the test cases; unsure hits still go to a person
DOUBTFUL: set = set()


@dataclass
class Finding:
    id: int
    status: str
    tab: str
    item: str
    what: str
    para: int                       # 1-based paragraph number
    role: str
    rule: str = ""
    before: list = field(default_factory=list)     # [(text, props)]
    after: list = field(default_factory=list)
    track: list = field(default_factory=list)      # [(text, props, state)] for the picture
    note: str = ""
    reason: str = ""                # why it is Review
    include: bool = True
    reviewed: bool = False

    def text(self, which):
        return "".join(x[0] for x in getattr(self, which))

    def to_json(self):
        return {"id": self.id, "status": self.status, "tab": self.tab, "item": self.item, "what": self.what,
                "para": self.para, "rule": self.rule, "note": self.note, "reason": self.reason,
                "include": self.include, "reviewed": self.reviewed, "before": self.text("before"),
                "after": self.text("after"),
                "track": [[t, s, [k for k in PROPS if p.get(k)]] for t, p, s in self.track]}


class Rulebook:
    def __init__(self, path=None):
        with open(path or os.path.join(HERE, "rules", "report_rules.yaml"), encoding="utf-8") as f:
            self.tabs = yaml.safe_load(f)["tabs"]
        self.cond, self.plain = defaultdict(list), {}
        for ti, t in enumerate(self.tabs):
            for ri, row in enumerate(t["rows"]):
                for r in row.get("rules", []):
                    if isinstance(r, dict):
                        self.cond[r["rule"]].append((r, (ti, ri)))
                    else:
                        self.plain.setdefault(r, (ti, ri))
        self.rule_ids = sorted(set(self.cond) | set(self.plain))

    def find(self, tab, item):
        for ti, t in enumerate(self.tabs):
            if t["tab"] == tab:
                for ri, r in enumerate(t["rows"]):
                    if r["item"] == item:
                        return ti, ri
        raise KeyError((tab, item))

    def row(self, hit, role):
        for c, key in self.cond.get(hit.rule_id, []):
            if "role" in c and not re.fullmatch(c["role"], role):
                continue
            if "old" in c and not re.search(c["old"], hit.old or ""):
                continue
            if "new" in c and (hit.new is None or not re.search(c["new"], hit.new)):
                continue
            if "query" in c and not re.search(c["query"], (hit.query or "") + " " + (hit.old or ""), re.I):
                continue
            if "fmt" in c and not any(c["fmt"] in pr for _s, _e, pr in hit.fmt or []):
                continue
            return key
        if hit.rule_id in self.plain:
            return self.plain[hit.rule_id]
        return self.cond[hit.rule_id][0][1] if self.cond.get(hit.rule_id) else self.find("Other rules", "Language edit")


class _Para:
    """One paragraph: positions on either side <-> positions in the character list."""

    def __init__(self, rp):
        self.rp, self.n = rp, len(rp.chars)
        b, a = rp.side(False), rp.side(True)
        self.idx, self.text = [b[2], a[2]], [b[0], a[0]]
        self.state = [c[3] for c in rp.chars]

    def span(self, side, s, e):
        """Tightest character-list span of visible positions [s, e) on one side."""
        ix = self.idx[side]
        if e > s:
            return ix[s], ix[e - 1] + 1
        return (ix[s - 1] + 1 if s > 0 else 0), (ix[s] if s < len(ix) else self.n)

    def widen(self, a, b):
        while a > 0 and self.state[a - 1] != KEEP:
            a -= 1
        while b < self.n and self.state[b] != KEEP:
            b += 1
        return a, b

    def sub(self, side, a, b):
        skip = DEL if side else INS
        return "".join(c[0] for c in self.rp.chars[a:b] if c[3] != skip)

    def edited(self, a, b):
        return any(x != KEEP for x in self.state[a:b])

    def words(self, a, b, extra=0):
        """Widen to whole words (plus `extra` words on both sides)."""
        ch = self.rp.chars
        for k in range(extra + 1):
            if k:
                while a > 0 and ch[a - 1][0].isspace():
                    a -= 1
                while b < self.n and ch[b][0].isspace():
                    b += 1
            while a > 0 and not ch[a - 1][0].isspace():
                a -= 1
            while b < self.n and not ch[b][0].isspace():
                b += 1
        return a, b

    def visible(self, side, a, b):
        """Character-list span -> visible positions on one side."""
        ix = self.idx[side]
        s = next((k for k, i in enumerate(ix) if i >= a), len(ix))
        e = next((k for k, i in enumerate(ix) if i >= b), len(ix))
        return s, e


_DOUBLED = re.compile(r"(?<![.])\.\.(?!\.)|,\s?,|;\s?;|::|[ \u2009\u00a0]{2}|[–—-]{2}")


def _glued(a, b):
    """Two characters that can't meet at the edge of a finished correction."""
    return a.isalnum() and b.isalnum() or a == b


def edits_of(P):
    """[(a, b)] runs of tracked text changes, joined when only a few characters of one word lie between."""
    out, k = [], 0
    while k < P.n:
        if P.state[k] == KEEP:
            k += 1
            continue
        j = k
        while j < P.n and P.state[j] != KEEP:
            j += 1
        if out and k - out[-1][1] <= 3 and not any(c[0].isspace() for c in P.rp.chars[out[-1][1]:k]):
            out[-1] = (out[-1][0], j)
        else:
            out.append((k, j))
        k = j
    return out


class Validator:
    def __init__(self, revdoc, profile, rules, lex, book=None, progress=None):
        self.doc, self.profile, self.lex = revdoc, profile, lex
        self.book = book or Rulebook()
        self.rules = {r.id: r for r in rules}
        self.progress = progress or (lambda k, n: None)
        self.P = [_Para(p) for p in revdoc.paras]
        self.errors = []
        self.raw = []

    # ------------------------------------------------------------ scanning
    def _scan(self, side, base, total):
        snap = self.doc.snaps[side]
        ctx = Ctx(snap, self.profile, self.lex, font=self.doc.font(side), formatted=self.doc.formatted(side))
        hits = defaultdict(list)
        for k, rid in enumerate(self.book.rule_ids):
            self.progress(base + k, total)
            r = self.rules.get(rid)
            if r is None or rid in NOT_OFFLINE or r.d.get("ai"):
                continue
            try:
                for h in scan_rule(r, ctx):
                    hits[h.para].append(h)
            except Exception as e:
                self.errors.append(f"{rid}: {e}")
        return hits

    def _certain(self, h):
        if h.rule_id in TRUSTED:
            return not getattr(h, "unsure", False)
        if h.rule_id in DOUBTFUL or h.query or h.mode == FLAG:
            return False
        return h.mode == AUTO and self.rules[h.rule_id].mode == AUTO

    def run(self):
        n = 2 * len(self.book.rule_ids)
        before, after = self._scan(0, 0, n), self._scan(1, len(self.book.rule_ids), n)
        for pi, P in enumerate(self.P):
            if P.n:
                self._para(pi, P, self.doc.snaps[0].paras[pi].role, before.get(pi, []), after.get(pi, []))
        return self._collect()

    # ------------------------------------------------------------ one paragraph
    def _add(self, h, role, status, pi, a, b, note="", reason="", suggestion=None, key=None):
        self.raw.append((key or self.book.row(h, role), status, pi, a, b, h.rule_id if h else "",
                         note or (h.note if h else ""), reason, suggestion))

    def _para(self, pi, P, role, hb, ha):
        explained, fmt_done = set(), set()     # changes a rule accounts for
        chars = P.rp.chars
        # --- 1. errors in the original that the copyeditor dealt with
        for h in hb:
            if h.is_edit:
                a, b = P.span(0, h.start, h.end)
                wa, wb = P.widen(a, b)
                if not P.edited(wa, wb):
                    continue                   # untouched: the scan of the edited text reports it
                got = self._same_result(P, h, hb, a, b, wa, wb)
                if got:
                    self._add(h, role, CORRECT, pi, *self._tight(P, *got))
                    explained.update(range(*got))
                    continue
                got = self._contained(P, h, ha, a, b, wa, wb)
                if got:                          # speaks only for its own words; the rest is judged below
                    self._add(h, role, CORRECT, pi, *self._tight(P, wa, wb),
                              note=(h.note + "; " if h.note else "") + "other words here were changed too")
                    explained.update(k for k in range(wa, wb) if P.state[k] == DEL or k in got)
            elif h.fmt and not h.query:
                ok = changed = True
                for s, e, props in h.fmt:
                    a, b = P.span(0, s, e)
                    live = [c for c in chars[a:b] if c[3] != DEL]
                    ok = ok and bool(live) and all(c[2].get(k) == v for c in live for k, v in props.items())
                    changed = changed and any(c[1] != c[2] for c in live)
                if ok and changed:
                    a, b = P.span(0, h.fmt[0][0], h.fmt[-1][1])
                    self._add(h, role, CORRECT, pi, a, b)
                    fmt_done.update(range(a, b))
        # --- 2. what the rules still find in the edited text
        notes = list(P.rp.comments)
        for h in ha:
            if h.rule_id in CONFIRM_ONLY:
                continue
            a, b = P.span(1, h.start, h.end)
            if h.query and not h.is_edit:
                said = self._matching_note(notes, h, a, b)
                if said:
                    notes.remove(said)
                    self._add(h, role, CORRECT, pi, a, b, note="Query raised: " + said[2])
                else:
                    self._add(h, role, REVIEW, pi, a, b, note=h.query,
                              reason="Possible query to the author that was not raised")
                continue
            wa, wb = (a, b) if h.end > h.start else P.widen(a, b)
            touched = P.edited(wa, wb)
            certain = self._certain(h)
            status = (WRONG if touched else MISSED) if certain else REVIEW
            reason = "" if certain else ("Edited, but the rule still finds something here" if touched
                                         else "Possible missed error: please confirm")
            self._add(h, role, status, pi, a, b, reason=reason, suggestion=h)
            if touched:
                explained.update(range(wa, wb))
        # --- 3. edits no rule accounts for
        for a, b in edits_of(P):
            # spaces and commas around words a rule accounts for need no reason of their own
            if not any(k not in explained and P.state[k] != KEEP and (not explained & set(range(a, b)) or chars[k][0].isalnum()
                       or not re.match(r"[\s,.]", chars[k][0])) for k in range(a, b)):
                continue
            near = [h for h in hb if h.is_edit and self._near(P, h, a, b)]
            if near:
                self._add(near[0], role, REVIEW, pi, a, b, reason="The edit differs from what the rule suggests",
                          note=f"Rule suggests “{near[0].new}”")
            else:
                key = self.book.find(*(("Queries", "Spelling mistake") if self._typo(P, a, b)
                                       else ("Other rules", "Language edit")))
                self._add(None, role, REVIEW, pi, a, b, key=key, reason="No style rule matches this edit")
        k = 0
        while k < P.n:
            j = k
            while j < P.n and chars[j][3] == KEEP and chars[j][1] != chars[j][2] and j not in fmt_done:
                j += 1
            if j == k:
                k += 1
                continue
            if P.sub(1, k, j).strip():
                good = self._fmt_allowed(P, k, j)
                self._add(None, role, CORRECT if good else REVIEW, pi, k, j, key=self._fmt_row(P, k, j, role),
                          reason="" if good else "Formatting change with no matching rule", note=_fmt_change(chars[k:j]))
            k = j
        for a, b, t in notes:
            self._add(None, role, REVIEW, pi, a, max(b, a + 1), key=self.book.find("Queries", "Author query"), note=t,
                      reason="Author query: please confirm it is needed")

    def _matching_note(self, notes, h, a, b):
        """The copyeditor's comment about the same thing: anchored there, and sharing a telling word."""
        def words(s):
            return set(re.findall(r"[a-z]{5,}|\d+(?:\.\d+)*|[A-Z]{2,}", s)) - {"please", "check", "there", "where", "which"}
        for n in notes:
            near = n[0] < b + 1 and a < n[1] + 1
            if near and (words(n[2]) & words(h.query + " " + h.old)):
                return n
        return None

    def _fmt_allowed(self, P, a, b):
        """Formatting the style sheet asks for everywhere: no bold in the text or references, ionic charges up,
        single-letter symbols in italic."""
        ch = P.rp.chars[a:b]
        if all(c[1]["bold"] and not c[2]["bold"] and all(c[1][k] == c[2][k] for k in PROPS if k != "bold") for c in ch):
            return True
        t = P.sub(1, a, b).strip()
        before = P.sub(1, max(0, a - 3), a)
        if all(c[2]["superscript"] and not c[1]["superscript"] for c in ch):
            return bool(re.fullmatch(r"\d?[+−]", t) and re.search(r"[A-Za-z\d)]$", before))
        return all(c[2]["italic"] and not c[1]["italic"] and c[1]["subscript"] == c[2]["subscript"] for c in ch) \
            and bool(re.fullmatch(r"[b-zB-Zα-ω]", t)) and not re.search(r"\w$", before)

    def _contained(self, P, h, ha, a, b, wa, wb):
        """The rule's result stands in the edited text, next to a further edit of the same words. Numbers must match."""
        new = h.new.strip()
        if len(new) < 2 or not P.edited(a, b):
            return None
        x, y = P.words(wa, wb)
        s, e = P.visible(1, x, y)
        old_t, new_t = P.sub(0, x, y), P.sub(1, x, y)
        if re.findall(r"\d+", old_t) != re.findall(r"\d+", new_t):
            return None
        if any(g.rule_id == h.rule_id and g.start < e and s < g.end for g in ha):
            return None
        if len(_DOUBLED.findall(new_t)) > len(_DOUBLED.findall(old_t)):
            return None
        for m in re.finditer(re.escape(new), new_t):
            if not (m.start() and _glued(new_t[m.start() - 1], new[0])) \
                    and not (m.end() < len(new_t) and _glued(new[-1], new_t[m.end()])):
                return set(P.idx[1][s + m.start():s + m.end()])
        return None

    def _near(self, P, h, a, b):
        wa, wb = P.widen(*P.span(0, h.start, h.end))
        return wa < b and a < wb

    def _tight(self, P, a, b):
        while a < b and P.state[a] == KEEP:
            a += 1
        while b > a and P.state[b - 1] == KEEP:
            b -= 1
        return a, b

    def _same_result(self, P, h, hb, a, b, wa, wb):
        """The edited text equals the rule's result: alone, or together with the other rules on the same words."""
        for x, y in ((wa, wb), (wa, b), (a, wb), (a, b)):
            if P.edited(x, y) and P.sub(1, x, y) == P.sub(0, x, a) + h.new + P.sub(0, b, y) and self._clean(P, x, y):
                return x, y
        x, y = P.words(*P.widen(*P.words(wa, wb)))
        s, e = P.visible(0, x, y)
        shifted = []
        for g in hb:
            if g.is_edit and s <= g.start and g.end <= e:
                g = copy.copy(g)
                g.start, g.end = g.start - s, g.end - s
                shifted.append(g)
        if len(shifted) > 1 and e > s and apply_hits_to_text(P.text[0][s:e], shifted) == P.sub(1, x, y):
            return x, y
        return None

    def _clean(self, P, x, y):
        """Nothing was typed against the ends of the span ("Introductionn", "Journal..")."""
        s, e = P.visible(1, x, y)
        t, ix = P.text[1], P.idx[1]
        for k in (s, e):
            if 0 < k < len(t) and INS in (P.state[ix[k - 1]], P.state[ix[k]]) and _glued(t[k - 1], t[k]):
                outside = ix[k - 1] if k == s else ix[k]
                if P.state[outside] == INS:
                    return False
        return True

    def _typo(self, P, a, b):
        x, y = P.words(a, b)
        o, n = (P.sub(k, x, y).strip(".,;:()").lower() for k in (0, 1))
        return bool(re.fullmatch(r"[a-z]{4,}", o) and re.fullmatch(r"[a-z]{4,}", n)) and o.rstrip("s") != n.rstrip("s") \
            and not n.startswith(o) and not o.startswith(n)

    def _fmt_row(self, P, a, b, role):
        ch = P.rp.chars[a:b]
        changed = {k for c in ch for k in PROPS if c[1][k] != c[2][k]}
        t = P.sub(1, a, b).strip()
        f = self.book.find
        if "subscript" in changed:
            return f("Chemical formula", "Atom count")
        if "superscript" in changed:
            return f("Affiliations", "Numbers") if role in ("author", "affiliation") else f("Chemical formula", "Charge")
        if "italic" in changed or "bold" in changed and role == "reference":
            if role == "reference":
                return f("Italic-Roman", "Journal name in reference")
            if len(t) == 1:
                return f("Italic-Roman", "Lowercase Greek variable" if "α" <= t <= "ω" else "Single-letter variable")
            return f("Italic-Roman", "Variable with 2+ letters")
        return f("updated instruction", "Bold")

    # ------------------------------------------------------------ findings
    def _collect(self):
        groups, places = {}, {}
        for key, st, pi, a, b, rid, note, reason, sug in self.raw:
            role = self.doc.snaps[0].paras[pi].role
            whole = role in WHOLE or role == "table_cell" and self.P[pi].n < 120
            if whole:
                g = (key, pi, sug is not None)
            else:                                # several edits inside the same words: one row
                x, y = self.P[pi].words(*self.P[pi].widen(a, b)) if sug is None else (a, b)
                near = places.setdefault((key, pi, st, sug is None), [])
                g = next((g for s, e, g in near if x < e and s < y or (s, e) == (x, y)), None)
                if g is None:
                    g = (key, pi, st, a, b, sug is None)
                near.append((x, y, g))
            groups.setdefault(g, []).append((st, a, b, rid, note, reason, sug))
        out = []
        for g, items in groups.items():
            key, pi = g[0], g[1]
            role = self.doc.snaps[0].paras[pi].role
            P = self.P[pi]
            st = max((x[0] for x in items), key=_RANK.get)
            a, b = min(x[1] for x in items), max(x[2] for x in items)
            short = role in WHOLE or P.n < (120 if role == "table_cell" else 80)
            va, vb = (0, P.n) if short else P.words(*P.widen(*P.words(a, b, extra=3)))
            t = self.book.tabs[key[0]]
            row = t["rows"][key[1]]

            def uniq(k, items=items):
                return " · ".join(dict.fromkeys(x[k] for x in items if x[k]))
            f = Finding(0, st, t["tab"], row["item"], row["what"], pi + 1, role, uniq(3), note=uniq(4), reason=uniq(5))
            sugs = [x[6] for x in items if x[6] is not None]
            if sugs:
                self._suggested(P, f, sugs, va, vb)
            else:
                self._made(P, f, va, vb)
            out.append(((key, pi, a), f))
        out.sort(key=lambda kf: kf[0])
        for i, (_k, f) in enumerate(out, 1):
            f.id = i
        return [f for _k, f in out]

    def _made(self, P, f, a, b):
        for c, p0, p1, st in P.rp.chars[a:b]:
            if st != INS:
                _push(f.before, c, p0)
            if st != DEL:
                _push(f.after, c, p1)
            _push(f.track, c, p0 if st == DEL else p1, "fmt" if st == KEEP and p0 != p1 else st)

    def _suggested(self, P, f, hits, a, b):
        """Before = the edited text as it stands; After = the correction the rule asks for."""
        chars = [P.rp.chars[i] for i in P.idx[1]]
        s0, e0 = P.visible(1, a, b)
        edits, taken = [], -1
        for h in sorted((h for h in hits if h.is_edit), key=lambda h: (h.start, h.end)):
            if h.start >= taken:
                edits.append(h)
                taken = max(h.end, h.start + 1)
        fm = [x for h in hits for x in (h.fmt or [])]

        def keep(k, upto):
            for i in range(k, max(k, upto)):
                c, p = chars[i][0], chars[i][2]
                q = dict(p)
                for s, e, pr in fm:
                    if s <= i < e:
                        q.update(pr)
                _push(f.before, c, p)
                _push(f.after, c, q)
                _push(f.track, c, q, "fmt" if p != q else KEEP)
            return max(k, upto)

        k = s0
        for h in edits:
            n, old_mid, new_mid = minimal_diff(h.old, h.new)
            k = keep(k, h.start + n)
            near = chars[min(k, len(chars) - 1)] if old_mid else chars[max(k - 1, 0)]
            for i in range(k, k + len(old_mid)):
                _push(f.before, chars[i][0], chars[i][2])
                _push(f.track, chars[i][0], chars[i][2], DEL)
            k += len(old_mid)
            for j, c in enumerate(new_mid):
                q = dict(near[2])
                for off, ln, pr in h.new_fmt or []:
                    if off <= n + j < off + ln:
                        q.update(pr)
                _push(f.after, c, q)
                _push(f.track, c, q, INS)
        keep(k, e0)


def _fmt_change(chars):
    on = sorted({("" if c[2][k] else "not ") + k for c in chars for k in PROPS if c[1][k] != c[2][k]})
    return "Formatted: " + ", ".join(on)


def _push(lst, c, *rest):
    if lst and lst[-1][1:] == rest:
        lst[-1] = (lst[-1][0] + c,) + rest
    else:
        lst.append((c,) + rest)


def summary(findings) -> dict:
    return dict(Counter(f.status for f in findings if f.include))

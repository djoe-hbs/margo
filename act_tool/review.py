"""Review after the run: every change and query Margo made, with a live Word range, so the user can go to it,
accept it, reject it or edit it later.

Accept keeps the tracked change in Word and only marks it as reviewed. Reject puts the original text back.
A Word Range moves along with later edits, so it still points at its change after hundreds of others.
Everything that touches Word must run on the COM thread; `items` is shared with the GUI under `lock`.
"""
from __future__ import annotations

import bisect
import re
import threading
import time

from core import minimal_diff

WD_PAGE = 3                    # wdActiveEndPageNumber
WD_PAGES = 4                   # wdNumberOfPagesInDocument
CTX = 70


class CannotReject(Exception):
    """The change can't be taken back or edited automatically; the message tells the user why."""


def _norm(t):
    return (t or "").replace("\r", "\n").replace("\x07", "").rstrip("\n")


def _sentence(text, s, e, most=420):
    """The rest of the sentence before s and after e, for the one-at-a-time view."""
    a = max([m.end() for m in re.finditer(r"[.!?]\s+(?=[A-Z(\u201c\u2018])", text[:s])] or [0])
    m = re.search(r"[.!?](?=\s+[A-Z(\u201c\u2018]|\s*$)", text[e:])
    z = e + m.end() if m else len(text)
    return ("\u2026" if s - a > most else "") + text[max(a, s - most):s], text[e:min(z, e + most)] + ("\u2026" if z - e > most else "")


class Item:
    def __init__(self, n, kind, rule, title, act, mode, **k):
        self.id, self.kind, self.rule, self.title, self.act, self.mode = n, kind, rule, title, act, mode
        self.state = ""              # "" | "accepted" | "rejected"
        self.ai = self.eq = False
        self.para = self.page = None
        self.before = self.old = self.new = self.after = self.fmt = self.note = self.query = self.err = ""
        self.rng = None              # live Word range (COM thread only)
        self.vis_old = self.vis_new = None      # visible text of the range before and after the change
        self.edited = False          # the user wrote their own text
        self.lb = self.la = ""       # the whole sentence before and after
        self.lead = self.tail = ""   # unchanged text the card shows around the changed characters
        self.breaks = None           # line breaks set in an equation: distances from its start (not tracked by Word)
        self.props = None            # formatting-only change of the whole range: what was set
        self.ver = 0
        self.__dict__.update(k)

    def to_json(self):
        d = {k: getattr(self, k) for k in ("id", "kind", "state", "rule", "title", "act", "mode", "ai", "para", "page",
                                           "before", "old", "new", "after", "fmt", "note", "query", "err", "edited", "lb", "la")}
        d["can_edit"] = self.rng is not None and (self.kind == "queries" or (self.kind == "changes" and self.vis_new is not None
                                                                             and not self.eq))
        return d


class Review:
    _runs = 0

    def __init__(self, bridge=None, author=""):
        Review._runs += 1
        self.run = Review._runs
        self.bridge, self.author = bridge, author
        self.lock = threading.Lock()
        self.items: list[Item] = []
        self.by_id: dict[int, Item] = {}
        self.by_para: dict[int, list[Item]] = {}
        self.ver = 0

    # ------------------------------------------------------------ shared with the GUI
    def _touch(self, it):
        self.ver += 1
        it.ver = self.ver

    def add(self, kind, rule, hit=None, state="", **k):
        with self.lock:
            it = Item(len(self.items) + 1, kind, rule.id if rule else "", rule.title if rule else "",
                      rule.act if rule else "", (getattr(hit, "mode", None) or rule.mode) if rule else "", **k)
            it.state = state
            if hit is not None:
                it.para, it.ai = hit.para + 1, bool(getattr(hit, "ai", False))
            self.items.append(it)
            self.by_id[it.id] = it
            self._touch(it)
        return it

    def since(self, run, ver):
        """Items changed since the GUI's last look (all of them if it is showing an older run)."""
        with self.lock:
            ver = ver if run == self.run else 0
            return {"run": self.run, "ver": self.ver, "items": [i.to_json() for i in self.items if i.ver > ver]}

    def accept(self, ids):
        with self.lock:
            for i in ids:
                it = self.by_id.get(i)
                if it and it.kind in ("changes", "queries") and it.state == "":
                    it.state, it.err = "accepted", ""
                    self._touch(it)

    # ------------------------------------------------------------ recording (COM thread)
    def resume(self, bridge, author):
        """Go on with the same list when more rules are applied to the same document. Call after begin().
        False: another document or author, or the document was closed meanwhile; start a new list."""
        if self.bridge is None or author != self.author or not self.items:
            return False
        try:
            if bridge.doc.FullName != self.bridge.doc.FullName:
                return False
            bridge._final_view()
            starts = [m.start for m in bridge.maps]
            by_para = {}
            for it in self.items:
                if it.kind != "changes" or it.rng is None:
                    continue
                pos = it.rng.Start
                # a rejected change, or text edited in Word since, is ordinary text for the next run
                if it.state == "rejected" or (it.vis_new is not None and _norm(it.rng.Text) != _norm(it.vis_new)):
                    continue
                by_para.setdefault(max(0, bisect.bisect_right(starts, pos) - 1), []).append(it)
        except Exception:
            return False
        self.bridge, self.by_para = bridge, by_para
        with self.lock:                                # what was skipped is judged again by the new run
            for it in self.items:
                if it.kind == "skipped":
                    it.kind = "gone"
                    self._touch(it)
        return True

    def before_edit(self, i, start, hit, new_text=None):
        """Call just before the edit. Returns what after_edit needs."""
        b = self.bridge
        text = b.current_text(i)
        shift = start - hit.start
        new = hit.new if new_text is None else new_text
        new = hit.old if new is None else new
        shown = (start, start + len(hit.old), new)     # what the card shows; the range can be smaller
        spans = [(start, start + len(hit.old))] + [(s + shift, e + shift) for s, e, _p in hit.fmt or []]
        if hit.new is None and new_text is None and hit.fmt:      # formatting only
            spans = spans[1:]
        s, e = min(x[0] for x in spans), max(x[1] for x in spans)
        if new == hit.old or hit.fmt or getattr(hit, "append", None):
            shown = None
            new_vis = text[s:start] + new + text[start + len(hit.old):e] if s <= start and start + len(hit.old) <= e else text[s:e]
        else:
            # only the characters WordBridge.replace changes: it looks up the same positions, so this costs no
            # time, and changes next to each other keep their own cards
            k, omid, new_vis = minimal_diff(hit.old, new)
            s = start + k
            e = s + len(omid)
        after = getattr(hit, "append", None) and not hit.before
        if after:
            e = len(text)
        r = b._rng(i, s, e)
        a, z = r.Start, r.End
        if after:
            z = max(z, b._para_range(i).End - 1)
        near = []
        for it in self.by_para.get(i, []):
            near.append((it, it.rng.Start, it.rng.End))
        hit_ = [n for n in near if max(a, n[1]) < min(z, n[2]) or (a == z and n[1] < a < n[2])
                or (n[1] == n[2] and a < n[1] < z)]
        # the original and the resulting visible text of the whole stretch, seen through earlier changes in it
        old_vis = text[s:e]
        if hit_:
            shown = None
            parts = sorted(((b._vis_index(i, x), it) for it, x, _y in hit_), key=lambda p: p[0])
            us = min([s] + [p[0] for p in parts])
            ue = max([e] + [p[0] + len(p[1].vis_new) for p in parts])
            out, k = "", us
            for vs, it in parts:
                out += text[k:vs] + it.vis_old
                k = vs + len(it.vis_new)
            old_vis = out + text[k:ue]
            new_vis = text[us:s] + new_vis + text[e:ue]
            s, e = us, ue
            a, z = min([a] + [n[1] for n in hit_]), max([z] + [n[2] for n in hit_])
        card, lead, tail = (old_vis, new_vis), "", ""
        if shown:
            lead, tail = text[start:s], text[e:start + len(hit.old)]
            s, e = shown[:2]
            card = (text[s:e], shown[2])
        elif hit_:                                     # joined changes: show whole words
            ds, de = s, e
            while ds > 0 and text[ds - 1].isalnum():
                ds -= 1
            while de < len(text) and text[de].isalnum():
                de += 1
            lead, tail = text[ds:s], text[e:de]
            card = (lead + old_vis + tail, lead + new_vis + tail)
            s, e = ds, de
        lb, la = _sentence(text, s, e)
        return {"card": card, "lb": lb, "la": la, "lead": lead, "tail": tail, "i": i, "a": a, "z": z, "len": b.doc.Content.End, "near": [n for n in near if n not in hit_],
                "hit": [n[0] for n in hit_], "old": old_vis, "new": new_vis,
                "before": ("…" if s > CTX else "") + text[max(0, s - CTX):s],
                "after": text[e:e + CTX] + ("…" if len(text) > e + CTX else "")}

    def after_edit(self, pre, rule, hit, fmt="", state=""):
        b, i = self.bridge, pre["i"]
        grown = b.doc.Content.End - pre["len"]
        for it, a, z in pre["near"]:                  # neighbours keep exactly their own text
            if a >= pre["z"]:
                a, z = a + grown, z + grown
            if (it.rng.Start, it.rng.End) != (a, z):
                it.rng.SetRange(a, z)
        merged = [m for m in pre["hit"]]
        rng = b.doc.Range(pre["a"], max(pre["a"], pre["z"] + grown))
        it = self.add("changes", rule, hit, state, before=pre["before"], old=pre["card"][0], new=pre["card"][1], after=pre["after"],
                      fmt=fmt, note=hit.note, rng=rng, vis_old=pre["old"], vis_new=pre["new"], lead=pre["lead"], tail=pre["tail"], lb=pre["lb"], la=pre["la"])
        if getattr(hit, "append", None):
            it.vis_new = None
        elif not merged and hit.fmt and len(hit.fmt) == 1 and pre["old"] == pre["new"] and len(pre["old"]) == hit.fmt[0][1] - hit.fmt[0][0]:
            it.props = dict(hit.fmt[0][2])
        if merged:
            # changes on top of each other can only be taken back together: one card for all of them
            titles = []
            for t in [m.title for m in merged] + [rule.title]:
                titles += [x for x in t.split(" + ") if x not in titles]
            with self.lock:
                it.title = " + ".join(titles)
                it.fmt = "; ".join(dict.fromkeys(x for x in [m.fmt for m in merged] + [fmt] if x))
                it.state = state if all(m.state == state for m in merged) else ""
                for m in merged:
                    m.kind, m.rng = "gone", None
                    self._touch(m)
        lst = self.by_para.setdefault(i, [])
        lst[:] = [x for x in lst if x.kind != "gone"] + [it]
        return it

    def equation(self, rule, hit, a, z, state="", breaks=None):
        eq = hit.eq
        rng = self.bridge.doc.Range(a, z)
        it = self.add("changes", rule, hit, state, before="Equation: ", old=eq["label"], new=eq["new_label"], note=hit.note,
                      rng=rng, vis_old=eq["disp"], vis_new=None, eq=True, breaks=breaks)
        self.by_para.setdefault(hit.para, []).append(it)
        it.vis_new = _norm(rng.Text)
        return it

    def comment(self, rule, hit, start, query, state=""):
        b, i = self.bridge, hit.para
        text = b.current_text(i)
        s, e = start, start + max(len(hit.old), 1)
        if e > len(text):
            s, e = max(0, len(text) - 1), len(text)
        lb, la = _sentence(text, s, e)
        return self.add("queries", rule, hit, state, before=("…" if s > CTX else "") + text[max(0, s - CTX):s], old=text[s:e],
                        after=text[e:e + CTX] + ("…" if len(text) > e + CTX else ""), query=query, rng=b._rng(i, s, e), lb=lb, la=la)

    def pages(self):
        """Page numbers, once at the end: find where each page starts, then look the changes up."""
        its = [x for x in self.items if x.rng is not None]
        if not its:
            return
        doc = self.bridge.doc
        n = int(doc.Content.Information(WD_PAGES))
        starts = [0] + [doc.GoTo(1, 1, k).Start for k in range(2, n + 1)]      # wdGoToPage, wdGoToAbsolute
        for it in its:
            p = bisect.bisect_right(starts, it.rng.Start)
            if p != it.page:
                with self.lock:
                    it.page = p
                    self._touch(it)

    def _page(self, it):
        try:
            p = int(it.rng.Information(WD_PAGE))
        except Exception:
            return
        if p > 0 and p != it.page:
            with self.lock:
                it.page = p
                self._touch(it)

    # ------------------------------------------------------------ actions (COM thread)
    def show(self, i):
        it = self.by_id.get(i)
        if not it or it.rng is None:
            return False
        self.bridge.select_range(it.rng.Start, it.rng.End)
        try:
            self.bridge.doc.Activate()
            self.bridge.app.Activate()
        except Exception:
            pass
        self._page(it)
        return True

    def edit(self, i, text):
        """Use the user's own wording for a change or a query. Returns (done, failed) as reject does."""
        it = self.by_id.get(i)
        if not it or it.kind not in ("changes", "queries"):
            return 0, 0
        text = " ".join(str(text or "").replace("\x07", "").splitlines()) if it.kind == "changes" else str(text or "").strip()
        return self._work([it], lambda x: self._edit_comment(x, text) if x.kind == "queries" else self._edit_change(x, text))

    def reject(self, ids, progress=None):
        """Take the changes back, last one first. Returns (done, failed)."""
        its = [self.by_id[i] for i in ids if i in self.by_id]
        its = [x for x in its if x.kind in ("changes", "queries") and x.state != "rejected"]

        def one(it):
            self._reject_comment(it) if it.kind == "queries" else self._reject_change(it)
            return "rejected"
        return self._work(its, one, progress)

    def restore(self, specs, progress=None):
        """Undo: give each item the state and wording it had. specs: [{id, state, text, edited}]. Returns (done, failed)."""
        its, want, done = [], {}, 0
        for sp in specs:
            it = self.by_id.get(sp["id"])
            if not it or it.kind not in ("changes", "queries"):
                continue
            want[it.id] = sp
            now = it.query if it.kind == "queries" else it.new
            if sp["text"] == now and (it.state == "rejected") == (sp["state"] == "rejected"):
                with self.lock:                        # only the list is concerned, not the document
                    it.state, it.edited, it.err = sp["state"], sp["edited"], ""
                    self._touch(it)
                done += 1
            else:
                its.append(it)

        def one(it):
            sp = want[it.id]
            same = sp["text"] == it.new
            if sp["state"] == "rejected":
                self._reject_comment(it) if it.kind == "queries" else self._reject_change(it)
                if it.kind == "queries":
                    it.query = sp["text"]
                else:
                    it.new = sp["text"]
            elif it.kind == "queries":
                self._edit_comment(it, sp["text"])
            elif it.state == "rejected" and it.props and same:
                self._set_format(it)
            elif it.breaks:
                self._eq_breaks(it, True)
            elif it.eq or it.vis_new is None or (it.state == "rejected" and it.fmt):
                raise CannotReject("Margo can't put this one back. In Word, press Ctrl+Z, or apply the rule again.")
            else:
                self._edit_change(it, sp["text"])
            it.edited = sp["edited"]
            return sp["state"]
        a, b = self._work(its, one, progress)
        return done + a, b

    def _set_format(self, it):
        """Apply a formatting-only change again after it was rejected."""
        from word_bridge import FMT_PROPS
        r = it.rng
        if r is None or _norm(r.Text) != _norm(it.vis_old):
            raise CannotReject("This text was changed in Word after Margo's edit, so it was left as it is.")
        self.bridge.undo_start("Margo: undo reject")
        try:
            font = self.bridge.doc.Range(r.Start, r.End).Font
            for p, v in it.props.items():
                if p in FMT_PROPS:
                    setattr(font, FMT_PROPS[p], bool(v))
        finally:
            self.bridge.undo_end()

    def _work(self, its, one, progress=None):
        """Run one(item) -> new state for each item, last one in the document first."""
        if not its:
            return 0, 0
        b, done, failed = self.bridge, 0, 0
        b.begin(self.author)
        try:
            b._final_view()
            b.screen(False)
            for k, it in enumerate(sorted(its, key=lambda x: (x.para or 0, x.id), reverse=True), 1):
                try:
                    state, err = one(it), ""
                    done += 1
                except CannotReject as e:
                    state, err = it.state, str(e)
                    failed += 1
                except Exception as e:
                    state, err = it.state, f"Word reported a problem: {e}"
                    failed += 1
                with self.lock:
                    it.state, it.err = state, err
                    self._touch(it)
                if progress:
                    progress(k, len(its))
        finally:
            b.undo_end()
            b.end()
        return done, failed

    def _comment(self, it):
        want = " ".join(it.query.split()).casefold()
        if it.rng is not None:
            for c in self.bridge.doc.Range(it.rng.Start, it.rng.End).Comments:
                if " ".join((c.Range.Text or "").split()).casefold() == want:
                    return c
        raise CannotReject("The query was not found: it may have been edited or deleted in Word.")

    def _reject_comment(self, it):
        self._comment(it).Delete()

    def _edit_comment(self, it, text):
        if not text:
            raise CannotReject("The query is empty. To remove it, use Reject.")
        b = self.bridge
        b.undo_start("Margo: edit query")
        track = b.doc.TrackRevisions
        try:
            b.doc.TrackRevisions = False               # a comment's text is not part of the copyedit
            if it.state == "rejected":                 # its comment was deleted: add it again
                b.comment_at(b.doc.Range(it.rng.Start, it.rng.End), text)
            else:
                self._comment(it).Range.Text = text
        finally:
            b.doc.TrackRevisions = track
            b.undo_end()
        it.edited = it.edited or text != it.query
        it.query = text
        return "accepted"

    def _edit_change(self, it, text):
        b, r = self.bridge, it.rng
        if r is None or it.vis_new is None or it.eq:
            raise CannotReject("Margo can't edit this one. Please change it in Word.")
        gone = it.state == "rejected"
        cur = it.vis_old if gone else it.vis_new
        if _norm(r.Text) != _norm(cur):
            raise CannotReject("This text was changed in Word after Margo's edit, so it was left as it is.")
        if text == it.lead + it.vis_old + it.tail and not it.fmt:       # back to the original wording
            if not gone:
                self._reject_change(it)
            return "rejected"
        # the card shows some unchanged text around the change; take in as much of it as the user edited
        lead, tail, room = it.lead, it.tail, len(text)
        p = 0
        while p < min(len(lead), room) and lead[p] == text[p]:
            p += 1
        q = 0
        while q < min(len(tail), room - p) and tail[-1 - q] == text[-1 - q]:
            q += 1
        more_l, more_r = lead[p:], tail[:len(tail) - q]
        core = text[p:room - q]
        a, z = r.Start, r.End
        na, nz = self._reach(a, more_l, -1), self._reach(z, more_r, 1)
        near = [(o, o.rng.Start, o.rng.End) for o in self.items
                if o is not it and o.kind == "changes" and o.rng is not None and o.para is not None and o.para == it.para]
        for _o, s, e in near:
            if (na < e and s < a) or (z < e and s < nz):
                raise CannotReject("Another change is part of these words. Please edit them in Word, or reject that change first.")
        size = b.doc.Content.End
        b.undo_start("Margo: edit change")
        try:
            self._write(na, nz, more_l + cur + more_r, core)
        finally:
            b.undo_end()
        grown = b.doc.Content.End - size
        r.SetRange(na, max(na, nz + grown))
        if _norm(r.Text) != _norm(core):
            b.doc.Undo(1)
            r.SetRange(a, z)
            raise CannotReject("Word didn't take the new text as written. Please change it in Word.")
        for o, s, e in near:                           # neighbours keep exactly their own text
            if s >= nz:
                s, e = s + grown, e + grown
            if (o.rng.Start, o.rng.End) != (s, e):
                o.rng.SetRange(s, e)
        it.vis_old, it.vis_new = more_l + it.vis_old + more_r, core
        it.lead, it.tail = lead[:p], tail[len(tail) - q:]
        it.new, it.edited, it.props = text, True, None
        return "accepted"

    def _reach(self, at, more, side):
        """The position `more` further from `at`, past any hidden deleted text."""
        if not more:
            return at
        doc = self.bridge.doc
        p = at
        for _ in range(60):
            span = (p, at) if side < 0 else (at, p)
            seen = (doc.Range(*span).Text or "") if p != at else ""
            if len(seen) >= len(more):
                if seen == more:
                    return p
                break
            p += side * (len(more) - len(seen))
            if p < 0:
                break
        raise CannotReject("The words around this change were edited in Word, so it was left as it is.")

    def _write(self, a, z, old, new):
        """Tracked replacement of the visible text `old` in [a, z) by `new`, changing only what differs."""
        doc = self.bridge.doc
        k, omid, nmid = minimal_diff(old, new)

        def at(n):                                     # position of visible character n
            lo, hi = a, z
            while lo < hi:
                mid = (lo + hi) // 2
                if len(doc.Range(a, mid).Text or "") < n + 1:
                    lo = mid + 1
                else:
                    hi = mid
            return max(a, lo - 1)
        if omid:
            s = at(k)
            e = at(k + len(omid) - 1) + 1
            if nmid:
                doc.Range(s, e).Text = nmid
            else:
                doc.Range(s, e).Delete()
        elif nmid:
            s = at(k) if k < len(old) else (at(k - 1) + 1 if k else a)
            doc.Range(s, s).InsertAfter(nmid)

    def _reject_change(self, it):
        b, r = self.bridge, it.rng
        if r is None:
            raise CannotReject("Margo lost track of this place. Please reject the change in Word (Review › Reject).")
        if it.breaks:
            return self._eq_breaks(it, False)
        a, z = r.Start, r.End
        if it.vis_new is not None and _norm(r.Text) != _norm(it.vis_new):
            raise CannotReject("This text was changed in Word after Margo's edit, so it was left as it is.")
        b.undo_start("Margo: reject change")
        n = 0
        try:
            clean, n = self._reject_revisions(r)
        finally:
            b.undo_end()
        if clean and n and (it.vis_old is None or _norm(r.Text) == _norm(it.vis_old)):
            return
        if n:                                          # not the original text: take our own step back
            b.doc.Undo(1)
            r.SetRange(a, z)
        if it.props and not n and self._reset_format(it):
            return
        if it.vis_new is None or it.vis_new == it.vis_old or _norm(r.Text) != _norm(it.vis_new):
            raise CannotReject("Word can't take this change back on its own. Please change it by hand.")
        # Part of the original was itself a tracked insertion (for example by an earlier run), which Word
        # removes for good when it is replaced. Write the original text back as a tracked change instead.
        size = b.doc.Content.End
        b.undo_start("Margo: reject change")
        try:
            if it.vis_old:
                b.doc.Range(z, z).InsertAfter(it.vis_old)
            if it.vis_new:
                b.doc.Range(a, z).Delete()
        finally:
            b.undo_end()
        r.SetRange(a, max(a, z + b.doc.Content.End - size))
        if _norm(r.Text) != _norm(it.vis_old):
            b.doc.Undo(1)
            r.SetRange(a, z)
            raise CannotReject("Word can't take this change back on its own. Please change it by hand.")

    def _eq_breaks(self, it, on):
        if it.rng is None or _norm(it.rng.Text) != _norm(it.vis_new):
            raise CannotReject("The equation was changed after Margo's edit, so its line breaks were left as they are.")
        self.bridge.undo_start("Margo: line breaks")
        try:
            n = self.bridge.set_eq_breaks(it.rng.Start, it.rng.End, it.breaks, on)
        finally:
            self.bridge.undo_end()
        if not n:
            raise CannotReject("The line breaks were not found: they may have been changed in Word.")

    def _reset_format(self, it):
        """Word doesn't track formatting inside text that is itself a tracked insertion: set it back by hand."""
        from word_bridge import FMT_PROPS
        font = self.bridge.doc.Range(it.rng.Start, it.rng.End).Font
        todo = [(FMT_PROPS[p], bool(v)) for p, v in it.props.items() if p in FMT_PROPS]
        if not todo or any(bool(getattr(font, com)) != v or getattr(font, com) == 9999999 for com, v in todo):
            return False                               # the formatting was changed in Word since
        self.bridge.undo_start("Margo: reject change")
        try:
            for com, v in todo:
                setattr(font, com, not v)
        finally:
            self.bridge.undo_end()
        return True

    def _reject_revisions(self, r):
        """Reject Margo's own revisions inside the range only. Returns (all handled, number rejected).

        Once a revision in a Range has been rejected, Word's Range.Revisions of that same object lists other
        parts of the document, and RejectAll on it would undo those too. So every step takes a new Range, and
        nothing is rejected if Word lists a revision outside it."""
        doc, n = self.bridge.doc, 0
        for _ in range(200):
            a, z = r.Start, r.End
            own = []
            for v in doc.Range(a, z).Revisions:
                w = v.Range
                va, vz = w.Start, w.End
                if va > z or vz < a:
                    return False, n
                if v.Author == self.author and max(a, va) < min(z, vz):
                    own.append((v, va, vz))
            if not own:
                return True, n
            v, va, vz = own[-1]
            if va >= a and vz <= z:
                v.Reject()
            else:                                      # Word joined it with a neighbouring change: only our part
                sa, sz = max(a, va), min(z, vz)
                for w in doc.Range(sa, sz).Revisions:
                    if w.Author != self.author or w.Range.Start > sz or w.Range.End < sa:
                        return False, n
                doc.Range(sa, sz).Revisions.RejectAll()
            n += 1
        return False, n

"""Runs ACT rules against the open Word document on a dedicated COM thread.

The GUI talks to the Runner only through thread-safe methods:
    submit(job)      queue a job: {"type": "attach"|"scan"|"run"|"resync", ...}
    decide(dict)     answer the current pause
    stop()           stop the current run after the current hit
    state(since)     snapshot of status/progress/pending/log for polling
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import queue
import threading
import time
import traceback

import ai
from console import con
from core import AUTO, CONFIRM, FLAG, Ctx
from engine import HERE, LOG_DIR, PROFILES_DIR, Lexicons, load_profile, load_rules, scan_rule



class StopRun(Exception):
    pass


class Runner:
    def __init__(self):
        self.jobs: "queue.Queue[dict]" = queue.Queue()
        self.decisions: "queue.Queue[dict]" = queue.Queue()
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self.rules = load_rules()
        self.rule_by_id = {r.id: r for r in self.rules}
        self.lex = Lexicons(os.path.join(HERE, "lexicons"))
        self.profile_name = None
        self.profile = {}
        self.bridge = None
        self.doc_full = None
        self.author = "CE"
        self._st = {"status": "idle", "message": "", "busy": False, "progress": [0, 0],
                    "pending": None, "counts": {}, "doc": None, "totals": {}, "error": None}
        self.val = None              # validation: {"parts", "name", "findings", "tabs", "about", "words"}
        self.log: list = []
        self._changed: set = set()
        self._declined: set = set()
        self.thread = threading.Thread(target=self._loop, daemon=True, name="ACT-COM")
        self.thread.start()

    # ------------------------------------------------------------ thread-safe API
    def submit(self, job: dict):
        self._stop.clear()
        self.jobs.put(job)

    def decide(self, d: dict):
        self.decisions.put(d)

    def stop(self):
        self._stop.set()
        svc = ai.get()
        if svc:
            svc.cancel.set()
        con.warn("Stop requested", "Run")
        self.decisions.put({"action": "stop"})

    def state(self, since: int = 0, con_since: int = 0) -> dict:
        with self.lock:
            s = dict(self._st)
            s["log"] = self.log[since:]
            s["log_len"] = len(self.log)
        s["console"] = con.since(int(con_since or 0))
        return s

    def set_profile(self, name):
        self.profile_name = name
        self.profile = load_profile(os.path.join(PROFILES_DIR, name))
        self.refresh_ai()
        con.info(f"Profile: {name}", "Setup")

    def refresh_ai(self):
        """AI rules are only offered when AI assist is on and at least one key exists."""
        svc = ai.get()
        if self.profile is not None:
            self.profile["_ai_ready"] = bool(svc and svc.ready())

    def _ai_job(self, ids):
        from rules import ai_assist
        ai_ids = [i for i in ids if i in ai_assist.CHECKS]
        svc = ai.get()
        if svc:
            svc.cancel.clear()
        ai_assist.begin_job(ai_ids, progress=lambda i, n: self._set(
            message=f"Gemini is reviewing the text… batch {i} of {n}"))

    # ------------------------------------------------------------ helpers
    def _set(self, **kw):
        with self.lock:
            self._st.update(kw)

    def _log(self, rule_id, action, hit=None, old=None, new=None, note="", context=""):
        entry = {"time": dt.datetime.now().strftime("%H:%M:%S"), "rule": rule_id, "action": action,
                 "para": hit.para + 1 if hit else "", "old": old if old is not None else (hit.old if hit else ""),
                 "new": new if new is not None else (hit.new if hit and hit.new is not None else ""),
                 "note": note or (hit.note if hit else ""), "context": context}
        with self.lock:
            self.log.append(entry)
            t = self._st["totals"]
            t[action] = t.get(action, 0) + 1

    def _loop(self):
        import pythoncom
        pythoncom.CoInitialize()
        while True:
            job = self.jobs.get()
            try:
                self._set(busy=True, error=None)
                kind = job.get("type")
                if kind == "attach":
                    self._attach(job)
                elif kind == "scan":
                    self._scan(job)
                elif kind == "run":
                    self._run(job)
                elif kind == "val_load":
                    self._val_load()
                elif kind == "validate":
                    self._validate(job)
                elif kind == "val_show":
                    self._val_show(job["id"])
                elif kind == "resync":
                    self._snapshot()
            except StopRun:
                self._set(status="stopped", message="Stopped by user.")
                con.warn("Stopped by user – changes made so far are kept as tracked changes", "Run")
            except Exception as e:
                traceback.print_exc()
                self._set(status="error", message=str(e), error=traceback.format_exc(limit=3))
                con.error(f"{type(e).__name__}: {e}", "Run")
            finally:
                if self.bridge:
                    try:
                        self.bridge.undo_end()
                        self.bridge.end()
                    except Exception:
                        pass
                self._set(busy=False, pending=None)

    # ------------------------------------------------------------ jobs
    def _attach(self, job):
        from word_bridge import WordBridge
        self.doc_full = job.get("doc")
        self.bridge = WordBridge(self.doc_full)
        self._set(doc=self.bridge.name, status="attached", message=f"Attached to {self.bridge.name}")
        con.info(f"Attached to {self.bridge.name}", "Word")

    # ------------------------------------------------------------ validation (reads only)
    def _val_load(self):
        from revisions import authors, parts_from_flat
        self._set(status="reading", message="Reading the tracked changes…", progress=[0, 0])
        self._ensure()
        parts = parts_from_flat(self.bridge.flat_xml())
        who = authors(parts)
        with self.lock:
            self.val = {"parts": parts, "name": self.bridge.name, "findings": None}
            self._st["val_authors"] = [{"name": a, "count": n} for a, n in who]
        self._set(status="val_ready", message=f"{sum(n for _a, n in who)} tracked changes by {len(who)} author(s)")

    def _validate(self, job):
        from revisions import from_revisions, from_two_files, load_parts
        from validate import STATUSES, Rulebook, Validator, summary
        if not self.val:
            self._val_load()
        t0, parts, prof = time.time(), self.val["parts"], self.profile or {}
        self._set(status="validating", message="Checking the edits against the rules…", progress=[0, 0])

        def progress(k, n):
            if self._stop.is_set():
                raise StopRun()
            self._set(progress=[k, n])
        original = job.get("original")
        if original:
            try:
                before = load_parts(original)
            except Exception as e:
                raise ValueError(f"Margo can't read “{os.path.basename(original)}” as a Word .docx file ({e}).") from e
            doc = from_two_files(before, parts, prof.get("styles"))
            how = f"Compared with {os.path.basename(original)}"
        else:
            who = [a for a in job.get("authors") or []]
            if not who:
                raise ValueError("Choose whose changes to validate, or the original file to compare with.")
            doc = from_revisions(parts, who, prof.get("styles"))
            how = "Tracked changes by " + ", ".join(who)
        v = Validator(doc, prof, self.rules, self.lex, Rulebook(), progress)
        found = v.run()
        for e in v.errors:
            con.error(f"Not checked – {e}", "Validate")
        about = [("Document", self.val["name"]), ("Edits checked", how),
                 ("Title profile", self.profile_name or "–"), ("Date", dt.datetime.now().strftime("%d %B %Y %H:%M").lstrip("0")),
                 ("Not checked", "Styling inside Word equations; serial commas that are still missing between ordinary words."
                  + (" Rules that failed: " + "; ".join(v.errors) if v.errors else ""))]
        from word_bridge import norm_text
        texts = [[norm_text(p.text) for p in doc.snaps[1].paras],
                 [norm_text("".join(c[0] for c in p.chars)) for p in doc.paras],
                 [norm_text(p.text) for p in doc.snaps[0].paras]]
        with self.lock:
            self.val.update(findings=found, tabs=v.book.tabs, about=about, texts=texts)
        n = summary(found)
        msg = ", ".join(f"{n.get(s, 0)} {s.lower()}" for s in STATUSES)
        con.ok(f"Validated {self.val['name']} in {time.time() - t0:.1f} s: {msg}", "Validate")
        self._set(status="validated", message=f"Validation finished: {msg}")

    def _val_show(self, fid):
        f = next((x for x in (self.val or {}).get("findings") or [] if x.id == fid), None)
        if f:
            self._ensure()
            ok = self.bridge.show_paragraph(f.para - 1, self.val["texts"])
            if not ok:
                con.warn(f"Paragraph {f.para} was not found in Word – it may have been deleted or changed since the check", "Validate")
        self._set(status="validated")

    def val_update(self, ids, patch):
        """Changes made by the user in the review window."""
        from validate import STATUSES
        ids = set(ids)
        with self.lock:
            v = self.val or {}
            for f in v.get("findings") or []:
                if f.id not in ids:
                    continue
                if patch.get("status") in STATUSES:
                    f.status = patch["status"]
                if "include" in patch:
                    f.include = bool(patch["include"])
                if patch.get("row"):
                    ti, ri = patch["row"]
                    t = v["tabs"][ti]
                    f.tab, f.item, f.what = t["tab"], t["rows"][ri]["item"], t["rows"][ri]["what"]
                f.reviewed = True
            return [f.to_json() for f in v.get("findings") or [] if f.id in ids]

    def _ensure(self):
        if self.bridge is None:
            self._attach({"doc": self.doc_full})
        else:
            try:
                _ = self.bridge.doc.Name
            except Exception:
                self._attach({"doc": self.doc_full})

    def _snapshot(self):
        self._ensure()
        self._set(status="reading", message="Reading document…", progress=[0, 0])
        t0 = time.time()
        snap = self.bridge.snapshot((self.profile or {}).get("styles"),
                                    progress=lambda i, n: self._set(progress=[i, n]))
        self._set(status="ready", message=f"Read {len(snap.paras)} paragraphs in {time.time() - t0:.1f}s")
        con.info(f"Read {len(snap.paras)} paragraphs in {time.time() - t0:.1f} s", "Word")
        return snap

    def _ctx(self):
        b = self.bridge
        return Ctx(b.snap, self.profile, self.lex, font=b.font, formatted=b.formatted, equations=b.equations)

    def _scan(self, job):
        self._snapshot()
        ids = job.get("rules") or [r.id for r in self.rules]
        self._ai_job(ids)
        con.info(f"Preview of {len(ids)} rule(s) started", "Run")
        counts = {}
        for k, rid in enumerate(ids):
            if self._stop.is_set():
                raise StopRun()
            r = self.rule_by_id.get(rid)
            if not r:
                continue
            self._set(status="scanning", message=f"Scanning {r.id} – {r.title}", progress=[k + 1, len(ids)])
            try:
                hits = scan_rule(r, self._ctx())
            except Exception as e:
                counts[rid] = -1
                self._log(rid, "error", note=f"scan failed: {e}")
                con.error(f"{rid} could not be checked: {e}", "Rule")
                continue
            counts[rid] = len(hits)
        con.ok(f"Preview finished: {sum(v for v in counts.values() if v > 0)} places in "
               f"{sum(1 for v in counts.values() if v > 0)} rules", "Run")
        self._set(counts=counts, status="scanned",
                  message=f"Scan complete: {sum(v for v in counts.values() if v > 0)} hits in "
                          f"{sum(1 for v in counts.values() if v > 0)} rules")

    def _effective_mode(self, hit, opts, rule_all):
        mode = hit.mode or AUTO
        if mode == AUTO and not hit.is_edit and not hit.fmt and not hit.query:
            return "LOG"
        if opts.get("review_all") and mode == AUTO:
            mode = CONFIRM
        if opts.get("accept_all") or rule_all:
            if mode == CONFIRM:
                mode = AUTO
            elif mode == FLAG and opts.get("accept_all"):
                mode = "FLAG_AUTO"
        if mode == FLAG and opts.get("skip_queries"):
            return "SKIP"
        if getattr(hit, "ai", False) and not rule_all:
            # Gemini suggestions always pause, even in "Don't ask" mode (only "accept all of this rule" skips it)
            mode = {AUTO: CONFIRM, "FLAG_AUTO": FLAG}.get(mode, mode)
        return mode

    def _context(self, text, s, e, width=90):
        a = max(0, s - width)
        b = min(len(text), e + width)
        return {"before": ("…" if a > 0 else "") + text[a:s], "match": text[s:e],
                "after": text[e:b] + ("…" if b < len(text) else "")}

    def _locate(self, hit, delta):
        """Find where hit.old sits now: expected offset hit.start + delta, else search nearby."""
        text = self.bridge.current_text(hit.para)
        s = hit.start + delta
        if text[s:s + len(hit.old)] == hit.old:
            return s
        if hit.old:
            cands = []
            k = text.find(hit.old)
            while k != -1:
                cands.append(k)
                k = text.find(hit.old, k + 1)
            if cands:
                best = min(cands, key=lambda c: abs(c - s))
                if abs(best - s) <= 60:
                    return best
        elif 0 <= s <= len(text):
            return s
        return None

    def _wait(self):
        while True:
            try:
                d = self.decisions.get(timeout=0.25)
            except queue.Empty:
                if self._stop.is_set():
                    raise StopRun()
                continue
            if d.get("action") == "stop":
                raise StopRun()
            return d

    def _run(self, job):
        opts = job.get("options") or {}
        self.author = (job.get("author") or "").strip() or (self.profile or {}).get("author") or self.author or "CE"
        ids = [rid for rid in (job.get("rules") or []) if rid in self.rule_by_id]
        # keep catalogue order (rule order matters: e.g. spelling before word list before references)
        order = {r.id: n for n, r in enumerate(self.rules)}
        ids.sort(key=lambda x: order[x])
        # drain stale decisions
        while not self.decisions.empty():
            self.decisions.get_nowait()
        self._snapshot()
        self._ai_job(ids)
        self._changed, self._declined = set(), set()
        con.info(f"Apply started: {len(ids)} rule(s), author “{self.author}”", "Run")
        b = self.bridge
        b.begin(self.author)
        started = dt.datetime.now()
        self._set(totals={})
        try:
            for k, rid in enumerate(ids):
                if self._stop.is_set():
                    raise StopRun()
                r = self.rule_by_id[rid]
                self._set(status="running", message=f"{r.id} – {r.title}", progress=[k + 1, len(ids)])
                try:
                    hits = scan_rule(r, self._ctx())
                except Exception as e:
                    self._log(rid, "error", note=f"scan failed: {e}")
                    con.error(f"{rid} could not be checked: {e}", "Rule")
                    continue
                if not hits:
                    continue
                self._apply_rule(r, hits, opts)
            self._follow_up(ids, opts)
        finally:
            b.undo_end()
            b.end()
            path = self._write_log(started)
            self._set(log_file=path)
        if not self._stop.is_set():
            t = self.state()["totals"]
            self._set(status="done", message="Finished: " + ", ".join(f"{v} {k}" for k, v in t.items()))
            con.ok("Apply finished: " + (", ".join(f"{v} {k}" for k, v in t.items()) or "nothing to change"), "Run")

    def _follow_up(self, ids, opts, rounds=2):
        """One rule's change can create work for a rule that already ran (e.g. 'mins' -> 'min' then needs the
        number–unit thin space). Re-check only the paragraphs changed in this run, automatic fixes only,
        never anything the user declined."""
        for _ in range(rounds):
            changed = set(self._changed)
            if not changed:
                return
            self._changed.clear()
            n = 0
            for rid in ids:
                if self._stop.is_set():
                    raise StopRun()
                r = self.rule_by_id[rid]
                if r.d.get("ai") or (r.id, "*") in self._declined:
                    continue
                try:
                    hits = scan_rule(r, self._ctx())
                except Exception:
                    continue
                hits = [h for h in hits if h.para in changed and (h.mode or r.mode) == AUTO
                        and (h.is_edit or h.fmt) and (r.id, h.para, h.old, h.new) not in self._declined]
                if hits:
                    self._set(status="running", message=f"Follow-up: {r.id} – {r.title}")
                    before = self.state()["totals"].get("applied", 0)
                    self._apply_rule(r, hits, opts)
                    n += self.state()["totals"].get("applied", 0) - before
            if n:
                con.info(f"Follow-up pass: {n} more change(s) made possible by earlier rules", "Run")
            else:
                return

    def _apply_eq_hits(self, r, hits, opts):
        """Changes inside Word equations: applied in document order, keeping later positions in step."""
        b = self.bridge
        rule_all = False
        shift = 0
        n = len(hits)
        b.undo_start(f"ACT {r.id}")
        for hn, hit in enumerate(sorted(hits, key=lambda h: h.eq["start"]), 1):
            if self._stop.is_set():
                raise StopRun()
            eq = hit.eq
            a, z = eq["start"] + shift, eq["end"] + shift
            mode = self._effective_mode(hit, opts, rule_all)
            ctx_str = f"[{eq['label']}]"
            if mode in (CONFIRM, FLAG):
                b.undo_end()
                b.select_range(a, z)
                self._set(pending={
                    "rule": r.id, "act": r.act, "title": r.title, "text": r.text, "mode": CONFIRM,
                    "note": hit.note, "old": eq["label"], "new": eq["new_label"], "query": None, "ai": False,
                    "fmt": hit.note.split(" – ", 1)[-1].split(" (in ")[0],
                    "context": {"before": "equation: ", "match": eq["label"], "after": ""},
                    "index": hn, "count": n, "para": hit.para + 1, "style": b.snap.paras[hit.para].style,
                })
                d = self._wait()
                self._set(pending=None)
                act = d.get("action")
                b.undo_start(f"ACT {r.id}")
                if act == "skip":
                    self._log(r.id, "skipped", hit, old=eq["label"], new=eq["new_label"], context=ctx_str)
                    continue
                if act == "skip_rule":
                    self._log(r.id, "skipped", hit, old=eq["label"], context=ctx_str, note="rest of rule skipped")
                    break
                if act == "all":
                    rule_all = True
                b.screen(False)
            try:
                delta = b.apply_eq(a, z, eq)
            except Exception as e:
                self._log(r.id, "error", hit, old=eq["label"], note=f"equation edit failed: {e}")
                continue
            if delta is None:
                self._log(r.id, "stale", hit, old=eq["label"], note="equation changed; skipped")
                continue
            shift += delta
            try:
                b.refresh_para(hit.para)
            except Exception:
                pass
            self._log(r.id, "applied", hit, old=eq["label"], new=eq["new_label"], context=ctx_str)
        b.undo_end()
        b.screen(True)

    def _apply_rule(self, r, hits, opts):
        b = self.bridge
        eq_hits = [h for h in hits if getattr(h, "eq", None)]
        if eq_hits:
            self._apply_eq_hits(r, eq_hits, opts)
            hits = [h for h in hits if not getattr(h, "eq", None)]
            if not hits:
                return
        rule_all = False
        deltas: dict = {}
        taken: dict = {}
        b.undo_start(f"ACT {r.id}")
        b.screen(False)
        n = len(hits)
        for hn, hit in enumerate(hits, 1):
            if self._stop.is_set():
                raise StopRun()
            i = hit.para
            delta = deltas.get(i, 0)
            start = self._locate(hit, delta)
            if start is None:
                self._log(r.id, "stale", hit, note="text changed; skipped")
                continue
            span = (start, start + max(len(hit.old), 1))
            if hit.is_edit and any(a < span[1] and span[0] < c for a, c in taken.get(i, [])):
                self._log(r.id, "overlap", hit, note="overlaps an earlier change; skipped")
                continue
            mode = self._effective_mode(hit, opts, rule_all)
            text = b.current_text(i)
            ctxt = self._context(text, start, start + len(hit.old))
            ctx_str = ctxt["before"][-40:] + "[" + ctxt["match"] + "]" + ctxt["after"][:40]
            if mode == "LOG":
                self._log(r.id, "logged", hit, context=ctx_str)
                continue
            if mode == "SKIP":
                self._log(r.id, "skipped", hit, context=ctx_str)
                continue
            new_text = None
            query = hit.query
            force_comment = False
            if mode in (CONFIRM, FLAG):
                b.undo_end()
                b.select(i, start, start + len(hit.old))
                self._set(pending={
                    "rule": r.id, "act": r.act, "title": r.title, "text": r.text, "mode": mode,
                    "note": hit.note, "old": hit.old, "new": hit.new, "query": query, "ai": bool(getattr(hit, "ai", False)),
                    "fmt": _fmt_desc(hit), "context": ctxt, "index": hn, "count": n,
                    "para": i + 1, "style": b.snap.paras[i].style,
                })
                d = self._wait()
                self._set(pending=None)
                act = d.get("action")
                b.undo_start(f"ACT {r.id}")
                if act == "skip":
                    self._declined.add((r.id, i, hit.old, hit.new))
                    self._log(r.id, "skipped", hit, context=ctx_str)
                    continue
                if act == "skip_rule":
                    self._declined.add((r.id, "*"))
                    self._log(r.id, "skipped", hit, context=ctx_str, note="rest of rule skipped")
                    break
                if act == "all":
                    rule_all = True
                if act == "edit":
                    new_text = d.get("text", "")
                if mode != FLAG and (d.get("add_query") or "").strip():
                    query, force_comment = d["add_query"], True
                if mode == FLAG:
                    query = d.get("query") or query
                    if not hit.is_edit and new_text is None:
                        self._comment(hit, start, query, r, ctx_str)
                        continue
                b.screen(False)
            # apply
            # re-locate: user may have typed in Word during the pause
            if not b.verify_para(i):
                b.refresh_para(i)
                start = self._locate(hit, deltas.get(i, 0))
                if start is None:
                    self._log(r.id, "stale", hit, note="text changed during review; skipped")
                    continue
            if mode == "FLAG_AUTO" and not hit.is_edit:
                self._comment(hit, start, query, r, ctx_str)
                continue
            before_len = len(b.current_text(i))
            try:
                done = self._apply_with_retry(hit, start, new_text, deltas.get(i, 0))
            except Exception as e:
                self._log(r.id, "error", hit, note=f"apply failed: {e}")
                try:
                    b.refresh_para(i)
                except Exception:
                    pass
                continue
            if not done:
                self._log(r.id, "stale", hit, note="Word was busy and the text changed; skipped")
                continue
            after_len = len(b.current_text(i))
            deltas[i] = deltas.get(i, 0) + (after_len - before_len)
            self._changed.add(i)
            if hit.is_edit or new_text is not None:
                new_val = new_text if new_text is not None else hit.new
                taken.setdefault(i, []).append((start, start + len(new_val or "") or start + 1))
            self._log(r.id, "edited" if new_text is not None else "applied", hit,
                      new=new_text, context=ctx_str)
            if query and (mode in (FLAG, "FLAG_AUTO") or force_comment):
                self._comment(hit, start, query, r, ctx_str)
            with self.lock:
                c = self._st["counts"]
                if r.id in c and c[r.id] > 0:
                    c[r.id] -= 1
        b.undo_end()
        b.screen(True)

    def _apply_with_retry(self, hit, start, new_text, delta, tries=40):
        """Apply a hit; if Word rejects a call because it is busy, wait, re-read the paragraph and continue
        only if the change has not already gone in (a rejected call is never executed, but earlier calls
        of the same edit may have been). Returns False if the text no longer allows the edit."""
        from word_bridge import is_busy
        b = self.bridge
        i = hit.para
        new = hit.new if new_text is None else new_text
        for attempt in range(tries):
            try:
                b.apply_hit(hit, start, new_text=new_text)
                return True
            except Exception as e:
                if not is_busy(e) or attempt == tries - 1:
                    raise
                time.sleep(0.25)
                b.refresh_para(i)
                text = b.current_text(i)
                if new is not None and new != hit.old and text[start:start + len(new)] == new \
                        and text[start:start + len(hit.old)] != hit.old:
                    return True                      # the text change itself went through
                s2 = self._locate(hit, delta)
                if s2 is None:
                    return False
                start = s2
        return False

    def _comment(self, hit, start, query, r, ctx_str):
        q = (query or "").strip()
        if not q:
            return
        if not q.upper().startswith("AU:"):
            q = "AU: " + q
        if self.bridge.has_comment(hit.para, q):
            self._log(r.id, "skipped", hit, new=q, context=ctx_str, note="same query already in the document")
            return
        from word_bridge import is_busy
        try:
            for attempt in range(40):
                try:
                    self.bridge.add_comment(hit.para, start, start + max(len(hit.old), 1), q)
                    break
                except Exception as e:
                    if not is_busy(e) or attempt == 39:
                        raise
                    time.sleep(0.25)
                    if self.bridge.has_comment(hit.para, q):
                        break
            self._log(r.id, "queried", hit, new=q, context=ctx_str)
        except Exception as e:
            self._log(r.id, "error", hit, note=f"comment failed: {e}")

    def _write_log(self, started):
        if not self.log:
            return None
        os.makedirs(LOG_DIR, exist_ok=True)
        name = (self.bridge.name if self.bridge else "doc").rsplit(".", 1)[0]
        path = os.path.join(LOG_DIR, f"{name}_{started:%Y%m%d_%H%M%S}.csv")
        with self.lock:
            rows = list(self.log)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["time", "rule", "action", "para", "old", "new", "note", "context"])
            w.writeheader()
            w.writerows(rows)
        return path


def _fmt_desc(hit):
    out = []
    for s, e, props in hit.fmt or []:
        out.append(", ".join(f"{k}={'on' if v else 'off'}" for k, v in props.items()))
    for off, ln, props in hit.new_fmt or []:
        out.append(", ".join(f"{k}={'on' if v else 'off'}" for k, v in props.items()) + " (new text)")
    if getattr(hit, "append", None):
        out.append(f"adds {len(hit.append)} paragraphs after this one, starting “{hit.append[0][1][:60]}”")
    return "; ".join(out)

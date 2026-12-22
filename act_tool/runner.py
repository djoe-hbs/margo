"""Runs ACT rules against the open Word document on a dedicated COM thread.

The GUI talks to the Runner only through thread-safe methods:
    submit(job)      queue a job: {"type": "attach"|"scan"|"run"|"resync", ...}
    decide(dict)     answer the current pause
    stop()           stop the current run after the current hit
    state(since)     snapshot of status/progress/pending/log for polling
"""
from __future__ import annotations

import contextlib
import csv
import dataclasses
import datetime as dt
import os
import queue
import re
import threading
import time
import traceback

import ai
from console import con
from core import AUTO, CONFIRM, FLAG, Ctx
from review import Review
from engine import HERE, LOG_DIR, PROFILES_DIR, Lexicons, load_profile, load_rules, scan_rule
from rules import custom
from rules.ai_assist import _language



class StopRun(Exception):
    pass


def keep_awake(on):
    """Don't let Windows go to sleep in the middle of a run (the screen may still turn off)."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
    except Exception:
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
        self.rv = Review()           # the changes of the last run, for reviewing them afterwards
        self._by_user = False        # the user answered a pause for the current hit: already reviewed
        self._changed: set = set()
        self._declined: set = set()
        self.ask = {"step": "idle"}      # Ask (experimental): the request being worked on
        self._ask_n = 0
        self._ask_rule = None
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

    def state(self, since: int = 0, con_since: int = 0, rv_run: int = 0, rv_since: int = 0) -> dict:
        with self.lock:
            s = dict(self._st)
            s["log"] = self.log[since:]
            s["log_len"] = len(self.log)
        s["ask"] = [self._ask_n, self.ask["step"]]
        s["console"] = con.since(int(con_since or 0))
        s["review"] = self.rv.since(rv_run, rv_since)
        return s

    def rv_accept(self, ids):
        self.rv.accept(ids)

    def rv_job(self, kind, **k):
        """Go to or reject a change. Queued without submit(), which would clear a Stop the user just pressed."""
        with self.lock:
            self._st["rv_busy"] = True
        self.jobs.put({"type": kind, **k})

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
        if action in ("skipped", "stale", "overlap", "error"):
            r = self.rule_by_id.get(rule_id) or self._ask_rule
            a, _, rest = context.partition("[")
            match, _, z = rest.rpartition("]")
            self.rv.add("skipped", r, hit, before=a, old=entry["old"] or match, new=entry["new"] if action != "error" else "",
                        after=z, note=note or entry["note"], err=note if action == "error" else "")
        elif action == "logged":
            con.info(f"{rule_id}: {entry['old']} (paragraph {entry['para']}) {entry['note']}", "Rule")

    def _loop(self):
        import pythoncom
        pythoncom.CoInitialize()
        while True:
            job = self.jobs.get()
            if job.get("type") in ("rv_show", "rv_reject", "rv_edit", "rv_restore"):
                self._rv_do(job["type"], job)
                self._set(rv_busy=False, rv_progress=None)
                continue
            try:
                self._set(busy=True, error=None)
                keep_awake(True)
                kind = job.get("type")
                if kind == "attach":
                    self._attach(job)
                elif kind == "scan":
                    self._scan(job)
                elif kind == "run":
                    self._run(job)
                elif kind in ("ask_plan", "ask_read", "ask_apply"):
                    self._ask_do(kind, job)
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
                keep_awake(False)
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

    # ------------------------------------------------------------ review after the run
    def _rv_do(self, kind, job):
        """Runs while Margo is otherwise idle; problems are shown on the card, never as a failed run."""
        try:
            if kind == "rv_show":
                if not self.rv.show(job["id"]):
                    con.warn("That place is no longer in the document", "Review")
                return
            if kind == "rv_edit":
                done, failed = self.rv.edit(job["id"], job["text"])
                con.ok("Your wording is in Word", "Review") if done else con.warn("The edit could not be made; see the note on the card", "Review")
                self._set(rv_note={"n": self._st.get("rv_note", {}).get("n", 0) + 1, "done": done, "failed": failed, "edit": True})
                return
            if kind == "rv_restore":
                done, failed = self.rv.restore(job["specs"], lambda k, n: self._set(rv_progress=[k, n]))
                con.ok(f"Undone: {done} item(s)", "Review") if done else None
                self._set(rv_note={"n": self._st.get("rv_note", {}).get("n", 0) + 1, "done": done, "failed": failed, "undo": True})
                return
            done, failed = self.rv.reject(job["ids"], lambda k, n: self._set(rv_progress=[k, n]))
            if done:
                con.ok(f"Rejected {done} item(s): the original text is back", "Review")
            if failed:
                con.warn(f"{failed} item(s) could not be rejected; see the note on each one", "Review")
            self._set(rv_note={"n": self._st.get("rv_note", {}).get("n", 0) + 1, "done": done, "failed": failed})
        except Exception as e:
            con.error(f"{type(e).__name__}: {e}", "Review")
            self._set(rv_note={"n": self._st.get("rv_note", {}).get("n", 0) + 1, "done": 0, "failed": 0,
                               "error": "Word didn't respond. Is the document still open?"})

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
        return Ctx(b.snap, self.profile, self.lex, font=b.font, formatted=b.formatted, equations=b.equations,
                   long_equations=b.long_equations)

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
        if getattr(hit, "ai", False) and not rule_all and not opts.get("after"):
            # Gemini suggestions always pause when the run asks at all (only "accept all of this rule" skips it);
            # with "Review afterwards" they are listed for review like every other change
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
        with self._writing():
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
        self._all_done()

    @contextlib.contextmanager
    def _writing(self):
        """Track changes on, a review list for them, and afterwards the log file and page numbers."""
        b = self.bridge
        b.begin(self.author)
        if not self.rv.resume(b, self.author):
            self.rv = Review(b, self.author)
        started = dt.datetime.now()
        self._set(totals={})
        try:
            yield
        finally:
            b.undo_end()
            b.end()
            path = self._write_log(started)
            self._set(log_file=path)
            if self.rv.items:
                self._set(message="Finding page numbers…")
                try:
                    self.rv.pages()
                except Exception as e:
                    con.warn(f"Page numbers are not available: {e}", "Review")

    def _all_done(self):
        if not self._stop.is_set():
            t = self.state()["totals"]
            self._set(status="done", message="Finished: " + ", ".join(f"{v} {k}" for k, v in t.items()))
            con.ok("Apply finished: " + (", ".join(f"{v} {k}" for k, v in t.items()) or "nothing to change"), "Run")

    # ------------------------------------------------------------ Ask (experimental), see rules/custom.py
    def set_custom(self, saved):
        """The scripts the user kept as rules."""
        rules = [r for r in self.rules if not r.d.get("custom")]
        for d in saved or []:
            try:
                rules.append(custom.make_rule(d))
            except (custom.BadScript, KeyError, TypeError, AttributeError) as e:
                con.warn(f"Your rule “{d.get('title') if isinstance(d, dict) else d}” can't be used: {e}", "Ask")
        self.rules, self.rule_by_id = rules, {r.id: r for r in rules}

    def _ask_set(self, **k):
        with self.lock:
            self._ask_n += 1
            self.ask = {**self.ask, **k}

    def ask_json(self):
        a = self.ask
        out = {k: a.get(k) for k in ("step", "request", "kind", "title", "explain", "section", "warn", "error", "paras", "chars", "summary", "model")}
        out["steps"], out["where"] = custom.describe(a["steps"], a["roles"], a["section"]) if a.get("steps") else ([], "")
        out["items"] = [{"n": n, **{k: i[k] for k in ("para", "before", "old", "new", "after", "query", "note", "warn", "advice", "fmt")}}
                        for n, i in enumerate(a.get("items") or [])]
        return out

    def _ask_do(self, kind, job):
        svc = ai.get()
        if svc:
            svc.cancel.clear()
        try:
            if kind == "ask_apply":
                return self._ask_apply(job)
            if not svc or not svc.ready():
                raise ai.AIError("Turn on AI assist and add a Gemini key in Settings first.")
            getattr(self, "_" + kind)(svc, job)
            self._set(status="asked", message="Ready")
        except (StopRun, ai.AICancelled):
            if kind == "ask_apply":                # what was changed so far stays, and is in the review list
                self._ask_set(step="applied", items=[])
                raise StopRun()
            self._ask_set(step="stopped")
            self._set(status="asked", message="Stopped")
        except Exception as e:
            known = isinstance(e, (ai.AIError, ValueError))
            if not known:
                traceback.print_exc()
            con.error(str(e) if known else f"{type(e).__name__}: {e}", "Ask")
            text = str(e)
            if isinstance(e, ai.AIError) and re.search(r"quota|rate.?limit|resting|high demand|overloaded", text, re.I):
                text = "Gemini's limit for your key is used up for now, or Gemini is busy. Wait a minute and try again. The Console has the details."
            self._ask_set(step="error", error=text)
            self._set(status="asked", message="Ready")
        finally:
            if svc:
                svc.cancel.clear()

    def _ask_plan(self, svc, job):
        self.ask = {"step": "busy", "request": job["text"]}
        self._ask_n += 1
        self._set(status="asking", message="Gemini is working out how to do it…", progress=[0, 0])
        p = custom.plan(svc, job["text"], _language(self.profile))
        if self._stop.is_set():
            raise StopRun()
        self.ask.update(p, model=svc.model)
        self._ask_new_rule()
        if p["kind"] == "answer":
            return self._ask_set(step="answer")
        self._snapshot()
        if p["kind"] != "script":
            return self._ask_consent()
        self._set(message="Looking for the places…")
        hits = scan_rule(self._ask_rule, self._ctx())
        groups = {}
        for h in hits:
            groups.setdefault((h.para, h.start, h.end), []).append(h)
        self._ask_items([{"para": k[0], "start": k[1], "end": k[2], "old": hs[0].old, "new": hs[0].new, "hits": hs,
                          "query": next((h.query for h in hs if h.query), ""), "note": "", "warn": "", "advice": False}
                         for k, hs in groups.items()])

    def _ask_new_rule(self):
        a = self.ask
        d = {"id": f"ASK-{self._ask_n}", "title": a["title"], "explain": a["explain"], "request": a["request"],
             "steps": a["steps"] or [{"find": "x", "action": "delete"}], "roles": a["roles"], "section": a["section"]}
        self._ask_rule = custom.make_rule(d)

    def _ask_consent(self):
        ps = custom.scope(self.bridge.snap, self.ask["roles"], self.ask["section"])
        if not ps:
            raise ai.AIError("There is no text of that kind in this document.")
        self._ask_set(step="consent", paras=len(ps), chars=sum(len(p.text) for p in ps))

    def _ask_read(self, svc, job):
        """The user agreed to send the text (or asks for it because the script found nothing)."""
        a = self.ask
        if a.get("kind") not in ("script", "edit", "advice"):
            raise ai.AIError("Write a request first.")
        if job.get("consent") is not True:
            a.update(kind="edit", steps=[], warn="", items=[])
            self._snapshot()
            self._ask_new_rule()
            return self._ask_consent()
        self._snapshot()
        ps = custom.scope(self.bridge.snap, a["roles"], a["section"])
        self._set(status="asking", message="Gemini is reading the text…", progress=[0, 0])
        advice = a["kind"] == "advice"
        got, summary = custom.read(svc, ps, a["request"], self.profile, advice,
                                   lambda i, n: self._set(message=f"Gemini is reading the text… part {i} of {n}", progress=[i, n]))
        if self._stop.is_set():
            raise StopRun()
        a["summary"] = summary
        self._ask_items(custom.suggestions(self._ctx(), self._ask_rule, got, advice))

    def _ask_items(self, items):
        texts = {p.idx: p.text for p in self.bridge.snap.paras}
        for i in items:
            c = self._context(texts[i["para"]], i["start"], i["end"], 60)
            i.update(before=c["before"], after=c["after"], text=texts[i["para"]], fmt=_fmt_desc(i["hits"][0]))
            for h in i["hits"]:
                h.ai, h.rule_id = True, self._ask_rule.id
        con.ok(f"“{self.ask['title']}”: {len(items)} place(s)", "Ask")
        self._ask_set(step="results", items=items)

    def _ask_apply(self, job):
        a, r = self.ask, self._ask_rule
        items = [a["items"][n] for n in sorted(set(job["ids"])) if 0 <= n < len(a.get("items") or [])]
        if a.get("step") != "results" or not items:
            raise ValueError("Nothing was chosen.")
        self.author = (job.get("author") or "").strip() or self.author or "CE"
        self._snapshot()
        # the document may have changed since the preview: find each paragraph again by its text
        where = {}
        for p in self.bridge.snap.paras:
            where.setdefault(p.text, []).append(p.idx)
        hits, lost, moved = [], 0, {}
        for i in items:
            same = where.get(i["text"])
            if not same:
                lost += 1
                continue
            to = moved.setdefault(i["para"], min(same, key=lambda k: abs(k - i["para"])))
            hits += [dataclasses.replace(h, para=to) for h in i["hits"]]
        hits.sort(key=lambda h: (h.para, h.start))
        con.info(f"Ask: applying “{r.title}” to {len(items)} place(s), author “{self.author}”", "Run")
        self._changed, self._declined = set(), set()
        with self._writing():
            self._set(status="running", message=r.title, progress=[1, 1])
            self._apply_rule(r, hits, {"accept_all": True, "after": True})
        if lost:
            con.warn(f"{lost} place(s) were left out: the text was changed since the preview", "Ask")
        self._ask_set(step="applied", items=[])
        self._all_done()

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
            self._by_user = mode in (CONFIRM, FLAG) or rule_all
            ctx_str = f"[{eq['label']}]"
            if eq.get("inline"):
                self._log(r.id, "skipped", hit, old=eq["label"], new="", context=ctx_str,
                          note="Word can't break an equation that shares its line with other text, such as its number. Please break it by hand.")
                continue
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
                if eq.get("breaks"):
                    places = b.break_eq(a, z, eq)
                    delta = None if not places else 0          # nothing left to do: the layout changed since
                else:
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
            self._note(self.rv.equation, r, hit, a, z + delta, "accepted" if self._by_user else "",
                       places if eq.get("breaks") else None)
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
            self._by_user = mode in (CONFIRM, FLAG) or rule_all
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
                pre = self._note(self.rv.before_edit, i, start, hit, new_text)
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
            seen = "accepted" if self._by_user else ""
            if not pre or not self._note(self.rv.after_edit, pre, r, hit, _fmt_desc(hit), seen):
                self.rv.add("changes", r, hit, seen, before=ctxt["before"], old=hit.old, after=ctxt["after"],
                            new=(hit.new if new_text is None else new_text) or hit.old, fmt=_fmt_desc(hit), note=hit.note)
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

    def _note(self, fn, *a):
        """Record a change for the review. Recording must never cost the edit itself: on a problem the change
        stays in Word and is listed without its position."""
        from word_bridge import retry_busy
        try:
            return retry_busy(fn, *a)
        except Exception as e:
            con.warn(f"A change could not be linked to its place in Word: {e}", "Review")
            return None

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
            self._note(self.rv.comment, r, hit, start, q, "accepted" if self._by_user else "")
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
        n, first = len(hit.append), hit.append[0][1]
        out.append(f"adds a paragraph {'before' if hit.before else 'after'} this one: “{first[:90]}”" if n == 1 else
                   f"adds {n} paragraphs {'before' if hit.before else 'after'} this one, starting “{first[:60]}”")
    return "; ".join(out)

"""Margo 1.3.0 – pywebview GUI that applies ACT Guidelines CE v6.9.1 rules to the Word document
that is open right now, as tracked changes, pausing for the user's validation where needed.

    python act_gui.py
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webview  # noqa: E402

from engine import APP_DIR, HERE, LOG_DIR, PROFILES_DIR, ensure_user_files, list_profiles  # noqa: E402
from version import GUIDELINES, NAME, TAGLINE, VERSION  # noqa: E402
from runner import Runner  # noqa: E402
import ai  # noqa: E402
from console import con  # noqa: E402

SETTINGS = os.path.join(APP_DIR, "settings.json")


def _load_settings():
    import json
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_settings(d):
    import json
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
    except Exception:
        pass



def _author(saved):
    """Saved author name, with the old defaults ("Margo", "ACT-Auto", empty) upgraded to "CE"."""
    from version import DEFAULT_AUTHOR, OLD_DEFAULT_AUTHORS
    return DEFAULT_AUTHOR if (saved or "").strip() in OLD_DEFAULT_AUTHORS else saved.strip()

class Api:
    def __init__(self, ai_store=None):
        self.runner = Runner()
        self.settings = _load_settings()
        try:
            ai.service = ai.GeminiService(self.settings, save=self._save, store=ai_store)
        except Exception as e:          # no credential store available: AI assist stays off
            ai.service = None
            con.error(f"AI assist unavailable: {e}", "Gemini")
        self.runner.set_custom(self.settings.get("custom_rules"))
        profs = list_profiles()
        prof = self.settings.get("profile")
        if prof not in profs:
            prof = next((p for p in profs if not p.startswith("default")), profs[0] if profs else None)
        if prof:
            self.runner.set_profile(prof)

    # ---------------------------------------------------------------- init / settings
    def get_init(self):
        docs, active = self._docs()
        return {
            "profiles": list_profiles(),
            "profile": self.runner.profile_name,
            "profile_info": self._profile_info(),
            "rules": [r.to_json(self.runner.profile) for r in self.runner.rules],
            "docs": docs, "active": active,
            "author": _author(self.settings.get("author")),
            "app": {"name": NAME, "version": VERSION, "tagline": TAGLINE, "guidelines": GUIDELINES},
            "selected": self.settings.get("selected"),
            "options": self.settings.get("options", {}),
            "theme": getattr(self, "theme", None) or self.settings.get("theme", "light"),
            "open_groups": self.settings.get("open_groups"),
            "nav_closed": self.settings.get("nav_closed"),
            "sidebar_rail": self.settings.get("sidebar_rail", False),
            "sound": self.settings.get("sound", True), "motion": self.settings.get("motion", True),
            "rv_group": self.settings.get("rv_group", True),
            "ai": ai.service.public() if ai.service else None,
            "demo_ui": getattr(self, "demo_ui", None),
            "open_info": getattr(self, "open_info", None),
        }

    def _profile_info(self):
        p = self.runner.profile or {}
        return {"title": p.get("title", ""), "language": p.get("language"), "spelling": p.get("spelling"),
                "subject": p.get("subject"), "color": p.get("color")}

    def _docs(self):
        try:
            from word_bridge import list_documents
            import pythoncom
            pythoncom.CoInitialize()
            return list_documents()
        except Exception as e:
            return [], None if "not running" not in str(e) else None

    def refresh_docs(self):
        docs, active = self._docs()
        return {"docs": docs, "active": active}

    def set_profile(self, name):
        self.runner.set_profile(name)
        self.settings["profile"] = name
        _save_settings(self.settings)
        return {"rules": [r.to_json(self.runner.profile) for r in self.runner.rules],
                "profile_info": self._profile_info()}

    def save_prefs(self, prefs):
        self.settings.update(prefs or {})
        _save_settings(self.settings)
        return True

    # ---------------------------------------------------------------- jobs
    def attach(self, doc_full):
        self.runner.submit({"type": "attach", "doc": doc_full})
        return True

    def scan(self, doc_full, rule_ids):
        self._attach_if_needed(doc_full)
        self.runner.submit({"type": "scan", "rules": rule_ids})
        return True

    def run(self, doc_full, rule_ids, options, author):
        self._attach_if_needed(doc_full)
        self.settings.update({"author": author, "options": options, "selected": rule_ids})
        _save_settings(self.settings)
        self.runner.submit({"type": "run", "rules": rule_ids, "options": options, "author": author})
        return True

    def _attach_if_needed(self, doc_full):
        b = self.runner.bridge
        if b is None or self.runner.doc_full != doc_full:
            self.runner.doc_full = doc_full
            self.runner.submit({"type": "attach", "doc": doc_full})

    def poll(self, since, con_since=0, rv_run=0, rv_since=0):
        return self.runner.state(int(since or 0), int(con_since or 0), int(rv_run or 0), int(rv_since or 0))

    # ---------------------------------------------------------------- review after the run
    def rv_show(self, item):
        self.runner.rv_job("rv_show", id=int(item))
        return True

    def rv_accept(self, ids):
        self.runner.rv_accept([int(i) for i in ids or []])
        return True

    def rv_edit(self, item, text):
        self.runner.rv_job("rv_edit", id=int(item), text=str(text))
        return True

    def rv_reject(self, ids):
        self.runner.rv_job("rv_reject", ids=[int(i) for i in ids or []])
        return True

    def rv_restore(self, specs):
        self.runner.rv_job("rv_restore", specs=[{"id": int(x["id"]), "state": str(x["state"]), "text": str(x["text"]),
                                                 "edited": bool(x.get("edited"))} for x in specs or []])
        return True

    def _save(self):
        _save_settings(self.settings)

    # ---------------------------------------------------------------- AI assist (Gemini)
    def _ai_reply(self, fn, *a):
        svc = ai.service
        if svc is None:
            return {"error": "AI assist is not available on this computer."}
        err = None
        try:
            fn(svc, *a)
        except ai.AIError as e:
            err = str(e)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            con.error(err, "Gemini")
        self.runner.refresh_ai()
        return {"ai": svc.public(), "rules": [r.to_json(self.runner.profile) for r in self.runner.rules],
                "error": err}

    def ai_get(self):
        return self._ai_reply(lambda s: None)

    def ai_set(self, opts):
        opts = opts or {}
        return self._ai_reply(lambda s: s.set_options(opts.get("enabled"), opts.get("model")))

    def ai_add_key(self, key, label=""):
        return self._ai_reply(lambda s: s.add_key(key, label))

    def ai_remove_key(self, kid):
        return self._ai_reply(lambda s: s.remove_key(kid))

    def ai_move_key(self, kid, delta):
        return self._ai_reply(lambda s: s.move_key(kid, delta))

    def ai_rename_key(self, kid, label):
        return self._ai_reply(lambda s: s.rename_key(kid, label))

    def ai_test(self):
        return self._ai_reply(lambda s: s.test_keys())

    # ---------------------------------------------------------------- Ask (experimental)
    def ask(self, doc_full, text):
        self._attach_if_needed(doc_full)
        self.runner.submit({"type": "ask_plan", "text": str(text or "").strip()[:4000]})
        return True

    def ask_read(self, consent):
        """consent True: send the text to Gemini. False: only work out how much would be sent."""
        self.runner.submit({"type": "ask_read", "consent": consent is True})
        return True

    def ask_apply(self, ids, author):
        self.runner.submit({"type": "ask_apply", "ids": [int(i) for i in ids or []], "author": author})
        return True

    def ask_get(self):
        return self.runner.ask_json()

    def _custom_reply(self):
        _save_settings(self.settings)
        self.runner.set_custom(self.settings["custom_rules"])
        return {"rules": [r.to_json(self.runner.profile) for r in self.runner.rules]}

    def ask_save(self):
        """Keep the current script as a rule of the user's own."""
        a = self.runner.ask
        if not a.get("steps"):
            return {"error": "There is no script to keep."}
        have = self.settings.setdefault("custom_rules", [])
        n = max([int(d["id"][3:]) for d in have if re.fullmatch(r"MY-\d+", str(d.get("id")))] or [0]) + 1
        d = {"id": f"MY-{n}", **{k: a[k] for k in ("title", "explain", "request", "steps", "roles", "section")}}
        self.settings["custom_rules"] = have + [d]
        con.ok(f"Kept as your own rule: {d['title']}", "Ask")
        return {**self._custom_reply(), "id": d["id"]}

    def ask_delete(self, rid):
        self.settings["custom_rules"] = [d for d in self.settings.get("custom_rules") or [] if d.get("id") != rid]
        return self._custom_reply()

    def open_key_page(self):
        import webbrowser
        webbrowser.open("https://aistudio.google.com/apikey")
        return True

    # ---------------------------------------------------------------- validation report
    def val_load(self, doc_full):
        self._attach_if_needed(doc_full)
        self.runner.submit({"type": "val_load"})
        return True

    def val_pick(self):
        """Choose the original .docx to compare with."""
        got = webview.windows[0].create_file_dialog(webview.OPEN_DIALOG, file_types=("Word documents (*.docx)",))
        return (got[0] if isinstance(got, (list, tuple)) else got) if got else None

    def val_run(self, authors, original):
        self.runner.submit({"type": "validate", "authors": authors or [], "original": original or None})
        return True

    def val_get(self):
        v = self.runner.val or {}
        return {"name": v.get("name"), "findings": [f.to_json() for f in v.get("findings") or []],
                "tabs": [{"tab": t["tab"], "items": [r["item"] for r in t["rows"]]} for t in v.get("tabs") or []]}

    def val_update(self, ids, patch):
        return self.runner.val_update(ids or [], patch or {})

    def val_show(self, fid):
        self.runner.submit({"type": "val_show", "id": fid})
        return True

    def val_export(self):
        v = self.runner.val or {}
        if not v.get("findings"):
            return {"error": "There is nothing to export yet."}
        got = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG, directory=self.settings.get("report_folder") or "")
        folder = (got[0] if isinstance(got, (list, tuple)) else got) if got else None
        if not folder:
            return {"cancelled": True}
        return self._val_write(folder)

    def _val_write(self, folder):
        from report_xlsx import free_name, write_report
        v = self.runner.val
        stem = os.path.splitext(v["name"])[0]
        try:
            path = write_report(free_name(folder, f"{stem}_Validation_Report"), v["findings"], v["tabs"],
                                {"document": v["name"], "about": v["about"]})
        except Exception as e:
            con.error(f"Report not saved: {type(e).__name__}: {e}", "Validate")
            return {"error": f"The report could not be saved: {e}"}
        self.settings["report_folder"] = folder
        _save_settings(self.settings)
        self.last_report = path
        con.ok(f"Report saved: {path}", "Validate")
        return {"path": path, "name": os.path.basename(path)}

    def val_open(self):
        if getattr(self, "last_report", None) and os.path.exists(self.last_report):
            os.startfile(self.last_report)
            return True
        return False

    # ---------------------------------------------------------------- console
    def console_clear(self):
        con.clear()
        return True

    def console_copy(self):
        text = con.text()
        try:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
            return True
        except Exception:
            return False

    def decide(self, decision):
        self.runner.decide(decision or {})
        return True

    def stop(self):
        self.runner.stop()
        return True

    def open_logs(self):
        os.startfile(LOG_DIR)
        return True

    def open_profile(self):
        if self.runner.profile_name:
            os.startfile(os.path.join(PROFILES_DIR, self.runner.profile_name))
        return True


AI_DEMO_PENDING = {
    "rule": "AI-COLON", "act": "1.16", "title": "Lowercase after a colon (AI)",
    "text": "Lowercase the first word after a colon unless it is a proper noun.",
    "mode": "CONFIRM", "note": "“Cost” is a common noun, not the start of a new sentence · suggested by Gemini",
    "old": "matter: Cost, speed", "new": "matter: cost, speed", "query": None, "fmt": "", "ai": True,
    "index": 2, "count": 9, "para": 64, "style": "Text",
    "context": {"before": "…for industrial use. Three things ", "match": "matter: Cost, speed",
                "after": " and reliability in every reactor design…"},
}


class DemoApi(Api):
    """--demo: no Word needed; shows a paused review and some activity (for trying out the interface)."""

    def __init__(self):
        super().__init__(ai_store=ai.MemoryStore())
        self.settings = dict(self.settings)
        self.settings["ai"] = {"enabled": True, "model": ai.DEFAULT_MODEL, "keys": []}
        ai.service = ai.GeminiService(self.settings, save=lambda: None, store=ai.MemoryStore())
        for k, lab in (("AIzaDemoKeyNumberOne000000000000abcd", "Main"), ("AIzaDemoKeyNumberTwo000000000000wxyz", "Backup")):
            ai.service.add_key(k, lab)
        ai.service.status[ai.service.keys()[0]["id"]] = {"state": "limited", "until": __import__("time").time() + 42,
                                                          "msg": "Quota exceeded"}
        ai.service.status[ai.service.keys()[1]["id"]] = {"state": "ok"}
        self.runner.refresh_ai()
        con.info("Attached to chapter_demo.docx", "Word")
        con.info("Read 306 paragraphs in 5.2 s", "Word")
        con.info(f"Sending 214 paragraphs (61,230 characters) to {ai.DEFAULT_MODEL} in 9 request(s)", "Gemini")
        con.warn("Main (…abcd) hit its limit – resting 42 s. Trying the next key.", "Gemini")
        con.info("Batch 1/9: 4 suggestion(s) via Backup in 6.1 s", "Gemini")
        con.error("AI-GENE could not be checked: example error", "Rule")
        self.demo_ui = {"drawer": "--drawer" in sys.argv, "skip": "--skip-dialog" in sys.argv,
                        "tab": "console" if "--console" in sys.argv else "feed"}
        self._t = 0
        rv = self.runner.rv
        for rid, kind, para, page, before, old, new, after, extra in (
                ("11.5", "changes", 12, 3, "The method has two steps: ", "1)", "(i)", " weigh the sample, and…", {}),
                ("SI-percent", "changes", 14, 3, "The yield rose to ", "64 percent", "64%", " in the second test.", {}),
                ("3.2", "changes", 21, 4, "The frame has a ", "non-conductive", "nonconductive", " coating.", {}),
                ("0.4", "changes", 30, 6, "The ", "colour", "color", " changed at once.", {}),
                ("14.5.9", "changes", 33, 6, "Samples of ", "Escherichia coli", "Escherichia coli", " were used.", {"fmt": "italic on"}),
                ("1.60", "queries", 40, 7, "This is covered in the ", "next chapter", "", ".", {"query": "AU: Please give the chapter number."}),
                ("1.16", "skipped", 44, None, "Note: ", "The", "the", " sample is small.", {"note": "Skipped by you"})):
            r = self.runner.rule_by_id.get(rid)
            if r:
                rv.add(kind, r, para=para, page=page, before=before, old=old, new=new, after=after, **extra)

    def _docs(self):
        return [{"name": "chapter_demo.docx", "full": "demo"}], "demo"

    def scan(self, doc_full, rule_ids):
        return True

    def run(self, doc_full, rule_ids, options, author):
        return True

    def poll(self, since, con_since=0, rv_run=0, rv_since=0):
        self._t += 1
        if "--review" in sys.argv:
            return {"status": "done", "message": "Done: 5 changes, 1 query, 1 skipped.", "busy": False, "progress": [0, 0],
                    "counts": {}, "doc": "chapter_demo.docx", "error": None, "totals": {"applied": 5, "queried": 1, "skipped": 1},
                    "log": [], "log_len": 0, "pending": None, "console": con.since(int(con_since or 0)),
                    "review": self.runner.rv.since(int(rv_run or 0), int(rv_since or 0))}
        if "--idle" in sys.argv:
            return {"status": "ready", "message": "Ready. Read 306 paragraphs in 5.2s", "busy": False, "progress": [0, 0],
                    "counts": {}, "doc": "chapter_demo.docx", "error": None, "totals": {}, "log": [], "log_len": 0,
                    "pending": None, "console": con.since(int(con_since or 0))}
        log = [
            {"time": "12:00:01", "rule": "0.4", "action": "applied", "para": 51, "old": "optimise", "new": "optimize", "note": "", "context": ""},
            {"time": "12:00:02", "rule": "SI-space", "action": "applied", "para": 51, "old": "32mA", "new": "32\u2009mA", "note": "", "context": ""},
            {"time": "12:00:03", "rule": "8-callout", "action": "applied", "para": 200, "old": "Fig. ", "new": "Figure ", "note": "", "context": ""},
            {"time": "12:00:04", "rule": "ABBR", "action": "queried", "para": 52, "old": "TOC", "new": "AU: Please expand “TOC” at first use.", "note": "", "context": ""},
            {"time": "12:00:05", "rule": "1.16", "action": "skipped", "para": 30, "old": "S", "new": "s", "note": "", "context": ""},
        ]
        counts = {"0.4": 21, "0.5a-wordlist": 43, "3.2": 6, "7-case": 33, "8-callout": 20, "15-and": 49, "ABBR": 18}
        return {
            "status": "running", "message": "3.2 – Close up prefixes (nonlinear, cooperative)", "busy": True,
            "progress": [14, 60], "counts": counts, "doc": "chapter_demo.docx", "error": None,
            "totals": {"applied": 312, "queried": 41, "skipped": 7},
            "log": log if int(since or 0) == 0 else [], "log_len": len(log),
            "console": con.since(int(con_since or 0)),
            "pending": AI_DEMO_PENDING if "--aipause" in sys.argv else {
                "rule": "3.2", "act": "3.2", "title": "Close up prefixes (nonlinear, cooperative)",
                "text": "Wiley style is to keep hyphens in noun compounds to a minimum: cooperative, coordinate, nonlinear. "
                        "Hyphenate where closing is absurd: cross-section, semi-infinite.",
                "mode": "CONFIRM", "note": "ACT 3.2: close up prefix “non-”", "old": "non-conductive", "new": "nonconductive",
                "query": None, "fmt": "", "index": 3, "count": 6, "para": 200, "style": "Text",
                "context": {"before": "…The electrodes were mounted on a ",
                            "match": "non-conductive", "after": " frame, as shown in Figure 2.5d, so that the current flows only through the electrolyte…"},
            },
        }

    def decide(self, decision):
        return True

    def ask(self, doc_full, text):
        self.runner.ask = {"step": "consent", "request": text, "kind": "edit", "title": "Demo request", "roles": ["text"], "section": "",
                           "explain": "The demo has no document and sends nothing to Gemini.", "paras": 0, "chars": 0}
        self.runner._ask_n += 1
        return True

    def ask_read(self, consent):
        return True

    def ask_apply(self, ids, author):
        return True

    def rv_show(self, item):
        return True

    def rv_edit(self, item, text):
        it = self.runner.rv.by_id.get(int(item))
        if it:
            if it.kind == "queries":
                it.query = text
            else:
                it.new = text
            it.edited, it.state = True, "accepted"
            self.runner.rv._touch(it)
        return True

    def rv_reject(self, ids):
        for i in ids or []:
            it = self.runner.rv.by_id.get(int(i))
            if it:
                it.state = "rejected"
                self.runner.rv._touch(it)
        return True

    def rv_restore(self, specs):
        rv = self.runner.rv
        for x in specs or []:
            it = rv.by_id.get(int(x["id"]))
            if it:
                setattr(it, "query" if it.kind == "queries" else "new", x["text"])
                it.state, it.edited = x["state"], x["edited"]
                rv._touch(it)
        return True

    def val_load(self, doc_full):
        return True

    def val_show(self, fid):
        return True

    def ai_test(self):                # demo keys are fake: never call Google
        return self.ai_get()

    def save_prefs(self, prefs):      # demo never touches the real settings
        return True

    def set_profile(self, name):
        self.runner.set_profile(name)
        return {"rules": [r.to_json(self.runner.profile) for r in self.runner.rules],
                "profile_info": self._profile_info()}


def selftest():
    """Margo.exe --selftest: check Python, HTTPS and every Gemini key; writes margo_selftest.txt next to settings."""
    import platform
    import ssl
    import traceback
    out = os.path.join(APP_DIR, "margo_selftest.txt")
    lines = [f"{NAME} {VERSION} self-test", f"frozen={getattr(sys, 'frozen', False)} python={platform.python_version()}",
             f"ssl={ssl.OPENSSL_VERSION}", f"settings={SETTINGS}"]
    try:
        settings = _load_settings()
        svc = ai.GeminiService(settings, save=lambda: None)
        lines.append(f"ai enabled={svc.enabled} model={svc.model} keys={len(svc.keys())}")
        pub = svc.test_keys()
        for k in pub["keys"]:
            lines.append(f"key {k['label']} {k['hint']}: {k['state']} {k.get('msg', '')}")
        try:
            data, label, secs = svc.generate_json("Reply with JSON.", 'Return {"items": []}.',
                                                  {"type": "OBJECT", "properties": {"items": {"type": "ARRAY", "items": {"type": "STRING"}}}})
            lines.append(f"generate {svc.model}: OK via {label} in {secs:.1f}s")
        except Exception as e:
            lines.append(f"generate {svc.model}: FAILED {e}")
    except Exception:
        lines.append(traceback.format_exc())
    try:                                  # validation report: rulebook, fonts and Excel writer are bundled
        import tempfile
        from report_xlsx import write_report
        from validate import Finding, Rulebook
        tabs = Rulebook().tabs
        row = tabs[0]["rows"][0]
        plain = {"bold": False, "italic": False, "subscript": False, "superscript": False}
        f = Finding(1, "Fixed", tabs[0]["tab"], row["item"], row["what"], 1, "text", before=[("HELLO", plain)],
                    after=[("Hello", plain)], track=[("H", plain, "keep"), ("ELLO", plain, "del"), ("ello", plain, "ins")])
        with tempfile.TemporaryDirectory() as d:
            p = write_report(os.path.join(d, "selftest.xlsx"), [f], tabs, {"document": "selftest"})
            lines.append(f"validation report: OK, {len(tabs)} tabs, {os.path.getsize(p)} bytes")
    except Exception:
        lines.append("validation report: FAILED " + traceback.format_exc())
    try:                                  # Ask: the search engine for scripts is bundled
        from rules import custom
        bad = custom.try_examples(custom.check_steps([{"find": r"\bcat\b", "action": "replace", "replace": "dog"}]),
                                  [{"before": "A cat.", "after": "A dog."}])
        lines.append("ask script: " + ("FAILED " + "; ".join(bad) if bad else "OK"))
    except Exception:
        lines.append("ask script: FAILED " + traceback.format_exc())
    lines.append("--- console ---")
    lines.append(con.text())
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out


def main():
    if "--selftest" in sys.argv:
        selftest()
        return
    ensure_user_files()
    demo = "--demo" in sys.argv
    api = DemoApi() if demo else Api()
    url = os.path.join(HERE, "ui", "index.html")
    for a in sys.argv:
        if a.startswith("--theme="):
            api.theme = a.split("=", 1)[1]
        if a.startswith("--info="):
            api.open_info = a.split("=", 1)[1]
    webview.create_window(f"{NAME} {VERSION}" + (" (demo)" if demo else ""), url, js_api=api,
                          width=1180, height=820, min_size=(900, 600), on_top=False)
    webview.start(debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()

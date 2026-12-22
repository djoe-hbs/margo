"""Rule engine: loads rule metadata (rules/act_rules.yaml), lexicons and profiles, and scans a snapshot."""
from __future__ import annotations

import os
import re
import shutil
import sys
from typing import Callable, Iterable, Optional

import yaml

from core import AUTO, CONFIRM, FLAG, Ctx, Hit, Snapshot, in_locked, overlaps, protected_spans

# HERE    = read-only resources (rules, lexicons, ui); inside the exe this is the unpacked bundle.
# APP_DIR = writable user files (settings.json, logs/, profiles/); next to the exe when possible.
if getattr(sys, "frozen", False):
    HERE = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    try:
        _probe = os.path.join(APP_DIR, ".margo_write_test")
        open(_probe, "w").close()
        os.remove(_probe)
    except OSError:                       # e.g. installed under Program Files
        APP_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Margo")
else:
    HERE = APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROFILES_DIR = os.path.join(APP_DIR, "profiles")
LOG_DIR = os.path.join(APP_DIR, "logs")


def ensure_user_files() -> None:
    """Create the writable folders; in the exe, copy the shipped profiles out once so users can edit them."""
    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(PROFILES_DIR, exist_ok=True)
    shipped = os.path.join(HERE, "profiles")
    if os.path.normcase(shipped) != os.path.normcase(PROFILES_DIR) and os.path.isdir(shipped):
        for f in os.listdir(shipped):
            dst = os.path.join(PROFILES_DIR, f)
            if not os.path.exists(dst):
                shutil.copy2(os.path.join(shipped, f), dst)
HANDLERS: dict = {}

BODY_ROLES = ["text", "abstract", "list", "fig_caption", "table_caption", "table_cell", "table_note"]


def handler(name: str):
    def deco(fn):
        HANDLERS[name] = fn
        return fn
    return deco


# ---------------------------------------------------------------------------
# Lexicons
# ---------------------------------------------------------------------------
class Lexicons:
    def __init__(self, folder: str):
        self.folder = folder
        self._cache = {}

    def _lines(self, name):
        path = os.path.join(self.folder, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [ln.rstrip("\n") for ln in f if ln.strip() and not ln.startswith("#")]

    def list(self, name):
        if name not in self._cache:
            self._cache[name] = [ln.strip() for ln in self._lines(name)]
        return self._cache[name]

    def table(self, name):
        key = "tbl:" + name
        if key not in self._cache:
            rows = []
            for ln in self._lines(name):
                parts = ln.split("\t")
                if len(parts) >= 2:
                    rows.append(parts)
            self._cache[key] = rows
        return self._cache[key]

    def map(self, name):
        key = "map:" + name
        if key not in self._cache:
            self._cache[key] = {r[0]: r[1] for r in self.table(name)}
        return self._cache[key]


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------
class Rule:
    def __init__(self, d: dict):
        self.d = d
        self.id = str(d["id"])
        self.group = d.get("group", "Other")
        self.title = d.get("title", self.id)
        self.act = str(d.get("act", ""))
        self.text = d.get("text", "")
        self.mode = d.get("mode", AUTO)
        self.lang = d.get("lang", "en")           # en | de | any
        self.subject = d.get("subject")           # e.g. chemistry
        self.roles = d.get("roles", BODY_ROLES)
        self.handler = d.get("handler")
        self.params = d.get("params", {}) or {}
        self.default_on = d.get("default", True)

    def applicable(self, profile: dict) -> tuple:
        if self.d.get("ai") and not profile.get("_ai_ready"):
            return False, "turn on AI assist and add a Gemini key in Settings"
        lang = profile.get("language", "en")
        if self.lang not in ("any", lang):
            return False, f"only for language={self.lang}"
        if self.subject:
            subj = profile.get("subject") or []
            need = self.subject if isinstance(self.subject, list) else [self.subject]
            if not any(s in subj for s in need):
                return False, f"only for subject {'/'.join(need)}"
        return True, ""

    def to_json(self, profile):
        ok, why = self.applicable(profile)
        return {"id": self.id, "group": self.group, "title": self.title, "act": self.act,
                "text": self.text, "mode": self.mode, "applicable": ok, "why": why,
                "default": self.default_on, "ai": bool(self.d.get("ai")), "custom": bool(self.d.get("custom"))}


def load_rules(path: Optional[str] = None) -> list:
    import rules  # noqa: F401  (registers handlers)
    path = path or os.path.join(HERE, "rules", "act_rules.yaml")
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    out = []
    for d in data["rules"]:
        r = Rule(d)
        if r.handler not in HANDLERS and not d.get("pattern"):
            raise ValueError(f"rule {r.id}: unknown handler {r.handler}")
        out.append(r)
    return out


def load_profile(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def list_profiles() -> list:
    ensure_user_files()
    folder = PROFILES_DIR
    return sorted(f for f in os.listdir(folder) if f.endswith((".yaml", ".yml")))


def scan_rule(rule: Rule, ctx: Ctx) -> list:
    ok, _ = rule.applicable(ctx.profile)
    if not ok:
        return []
    if rule.handler:
        hits = HANDLERS[rule.handler](ctx, rule) or []
    else:
        hits = regex_rule(ctx, rule)
    for h in hits:
        h.rule_id = rule.id
        if not h.mode:
            h.mode = rule.mode
    hits = [h for h in hits if not _touches_locked(ctx, h)]
    hits.sort(key=lambda h: (h.para, h.start))
    return dedupe(hits)


def _touches_locked(ctx, h):
    """Edits and formatting inside Word fields, equations or locked content controls are never made
    (Word would overwrite them when fields update). Queries are still allowed."""
    try:
        p = ctx.snap.paras[h.para]
    except (IndexError, TypeError):
        return False
    if not p.locked:
        return False
    if h.is_edit and in_locked(p, h.start, h.end):
        return True
    return any(in_locked(p, s, e) for s, e, _x in (h.fmt or []))


def dedupe(hits):
    out, seen = [], set()
    for h in hits:
        k = (h.para, h.start, h.end, h.new, h.query, (h.eq or {}).get("start"))
        if k in seen:
            continue
        seen.add(k)
        out.append(h)
    return out


# ---------------------------------------------------------------------------
# Helpers for handlers
# ---------------------------------------------------------------------------
def paras(ctx: Ctx, rule: Rule, roles=None) -> Iterable:
    roles = roles or rule.roles
    for p in ctx.snap.paras:
        if p.role == "code":
            continue
        if roles == "all" or p.role in roles:
            yield p


def finditer(ctx, rule, pattern, roles=None, flags=0, protect=True):
    """Yield (para, match) for every regex match outside protected spans."""
    rx = re.compile(pattern, flags) if isinstance(pattern, str) else pattern
    for p in paras(ctx, rule, roles):
        prot = protected_spans(p.text) if protect else []
        for m in rx.finditer(p.text):
            if prot and overlaps(prot, m.start(), m.end()):
                continue
            yield p, m


def mk(rule, p, start, end, new, mode=None, query=None, note="", fmt=None, new_fmt=None):
    return Hit(rule.id, p.idx, start, end, p.text[start:end], new, mode or rule.mode,
               query=query, note=note, fmt=fmt or [], new_fmt=new_fmt or [])


def regex_rule(ctx, rule):
    """Generic YAML rule: pattern + replace (+ optional query)."""
    d = rule.d
    flags = 0
    for fl in d.get("flags", []):
        flags |= getattr(re, fl)
    hits = []
    for p, m in finditer(ctx, rule, d["pattern"], flags=flags, protect=d.get("protect", True)):
        if "replace" in d:
            new = m.expand(d["replace"])
            if new == m.group(0):
                continue
            hits.append(mk(rule, p, m.start(), m.end(), new))
        else:
            q = d.get("query", "AU: Please check.").format(match=m.group(0), **m.groupdict())
            hits.append(mk(rule, p, m.start(), m.end(), None, mode=FLAG, query=q))
    return hits

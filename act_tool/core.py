"""Core data model shared by the rules engine, the Word bridge and the offline test harness."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

THIN = " "      # thin space
MINUS = "−"     # true minus sign
EN = "–"        # en rule
EM = "—"        # em rule
NBSP = " "

AUTO, CONFIRM, FLAG = "AUTO", "CONFIRM", "FLAG"


@dataclass
class Hit:
    rule_id: str
    para: int                 # paragraph index in the snapshot
    start: int                # offsets in the paragraph's visible text
    end: int
    old: str
    new: Optional[str]        # replacement text; None = formatting-only / query-only hit
    mode: str = AUTO
    query: Optional[str] = None             # AU: query text (FLAG)
    fmt: list = field(default_factory=list)  # [(s, e, {prop: bool})] on existing text (paragraph offsets)
    new_fmt: list = field(default_factory=list)  # [(offset_in_new, length, {prop: bool})]
    note: str = ""            # short explanation shown in the GUI
    ai: bool = False          # suggested by Gemini: always reviewed, never applied silently
    eq: Optional[dict] = None  # change inside a Word equation: {start, end, disp, plain, italic}
    append: list = field(default_factory=list)  # [(style, text[, (length, props) for its start])] new paragraphs after this one
    before: bool = False      # put the new paragraphs before this one instead (nothing can follow a table's last cell)

    @property
    def is_edit(self) -> bool:
        return (self.new is not None and self.new != self.old) or bool(self.append)


@dataclass
class Para:
    idx: int
    text: str                 # visible text (no paragraph mark, no tracked deletions)
    style: str = ""
    role: str = "text"
    level: int = 0            # heading level
    in_table: bool = False
    table: tuple = ()         # (table_no, row, col) when in_table
    is_list: bool = False
    locked: list = field(default_factory=list)   # [(s, e)] Word field results, equations, locked controls


BACK_MATTER_RX = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\s+)?(acknowledge?ments?|funding(?: information)?|conflicts? of interest|"
    r"competing interests?|declaration of (?:competing )?interests?|author contributions?|data availability"
    r"(?: statement)?|ethics(?: statement)?)\s*$", re.I)


def back_matter(snap) -> set:
    """Paragraph indexes in Acknowledgments / Funding / Conflict of interest / Author contributions sections:
    these name grants, agencies and people; queries about abbreviations or wording are not wanted there."""
    out, inside = set(), False
    for p in snap.paras:
        t = p.text.strip()
        if p.role in ("heading", "ref_title", "chapter_title", "abstract_title") or (len(t) < 60 and BACK_MATTER_RX.match(t)):
            inside = bool(BACK_MATTER_RX.match(t))
            continue
        if inside:
            out.add(p.idx)
    return out


def in_locked(p, s, e) -> bool:
    """True if span [s, e) touches a locked part of the paragraph (an insertion point strictly inside counts)."""
    for a, b in getattr(p, "locked", None) or []:
        if (a < e and s < b) or (s == e and a < s < b):
            return True
    return False


@dataclass
class Snapshot:
    paras: list
    notes: list = field(default_factory=list)   # [Note] footnote/endnote reference marks, in document order

    def __iter__(self):
        return iter(self.paras)

    def by_role(self, *roles):
        return [p for p in self.paras if p.role in roles]


@dataclass
class Note:
    """A footnote or endnote reference mark (shown as "\x02" in the paragraph text) and the note's text."""
    kind: str                 # "endnote" | "footnote"
    para: int
    offset: int               # index of the "\x02" in the paragraph's visible text
    number: int               # 1, 2, 3 ... in document order, per kind
    text: str


# ---------------------------------------------------------------------------
# Paragraph roles from style names
# ---------------------------------------------------------------------------
DEFAULT_ROLE_MAP = [
    # (regex on style name, role, level)
    (r"^chap(ter)?\s*num", "chapter_number", 0),
    (r"^chap(ter)?\s*title|^title$", "chapter_title", 0),
    (r"^chap(ter)?\s*auth|^author", "author", 0),
    (r"affiliation", "affiliation", 0),
    (r"corps?txt|corresp", "corresp", 0),
    (r"^abs(tract)?\s*para|^abstract$", "abstract", 0),
    (r"^kwd\s*title|^keywords?\s*title", "keywords_title", 0),
    (r"^kwd\s*txt|^keywords?$", "keywords", 0),
    (r"^ref(erence)?s?\s*title|^bib(liography)?\s*title", "ref_title", 0),
    (r"^refs?$|^reference|^bibliography$|^bib\s*entry", "reference", 0),
    (r"^fig(ure)?\s*num", "fig_label", 0),
    (r"^fig(ure)?\s*(title|caption|leg)|^caption$", "fig_caption", 0),
    (r"^fig(ure)?\s*img|^fig(ure)?\s*art", "fig_image", 0),
    (r"^t(able)?\s*num", "table_label", 0),
    (r"^t(able)?\s*(title|caption)", "table_caption", 0),
    (r"^t(able)?\s*(fn|foot|source|note)", "table_note", 0),
    (r"dispeq|^equation|^eqn", "equation", 0),
    (r"code|source\s*code|program|html\s*pre|monospace|verbatim", "code", 0),
    (r"^(\d)\s*hd\b", "heading", None),            # "1 hd" -> level from digit
    (r"^heading\s*(\d)", "heading", None),
    (r"^level\s*(\d)\s*title", "heading", None),
    (r"list|bullet|^bl\b|^nl\b", "list", 0),
    (r"start$|end$|^division|^abstract-", "marker", 0),
    (r"^(text|normal|body|para|default)", "text", 0),
]


def classify_style(style: str, overrides: Optional[dict] = None) -> tuple:
    """Return (role, level) for a paragraph style name."""
    s = (style or "").strip()
    if overrides and s in overrides:
        v = overrides[s]
        if isinstance(v, (list, tuple)):
            return v[0], int(v[1])
        return v, 0
    low = s.lower()
    for pat, role, level in DEFAULT_ROLE_MAP:
        m = re.search(pat, low)
        if m:
            if level is None:
                try:
                    level = int(m.group(1))
                except (IndexError, ValueError, TypeError):
                    level = 1
            return role, level
    return "text", 0


def finalize_roles(snap: Snapshot) -> None:
    """Context-dependent role fixes: references after a 'References' heading, table cells,
    abstract heading, the line after an equation, etc."""
    in_refs = False
    for p in snap.paras:
        t = p.text.strip()
        if p.in_table and p.role in ("text", "other", "list"):
            p.role = "table_cell"
        if p.role == "ref_title":
            in_refs = True
            continue
        if p.role == "heading" and re.fullmatch(r"(references|bibliography|literature cited)", t, re.I):
            p.role = "ref_title"
            in_refs = True
            continue
        if p.role in ("heading", "chapter_title", "chapter_number"):
            in_refs = False
        if in_refs and p.role in ("text", "list", "other"):
            p.role = "reference"
        if p.role == "heading" and p.level == 1 and re.fullmatch(r"abstract", t, re.I):
            p.role = "abstract_title"


# ---------------------------------------------------------------------------
# Context passed to rules
# ---------------------------------------------------------------------------
class Ctx:
    def __init__(self, snapshot: Snapshot, profile: dict, lex, font: Optional[Callable] = None,
                 formatted: Optional[Callable] = None, equations: Optional[Callable] = None,
                 long_equations: Optional[Callable] = None):
        self.snap = snapshot
        self.profile = profile
        self.lex = lex
        self._font = font
        self._formatted = formatted
        self._equations = equations
        self._long_equations = long_equations
        self.cache: dict = {}

    def equations(self) -> list:
        """Word equations (OMML) with their text runs; [] when not reading from Word."""
        if self._equations is None:
            return []
        if "equations" not in self.cache:
            self.cache["equations"] = self._equations()
        return self.cache["equations"]

    def long_equations(self) -> list:
        """Displayed equations that run over more than one line and could break at a better place (Word only)."""
        return self._long_equations() if self._long_equations else []

    def formatted(self, prop: str) -> list:
        """All spans with a given character property set: [(para_idx, start, end, props)].
        prop is one of 'subscript', 'superscript', 'italic', 'bold'."""
        if self._formatted is None:
            return []
        key = "fmt:" + prop
        if key not in self.cache:
            self.cache[key] = self._formatted(prop) or []
        return self.cache[key]

    def font(self, para: int, start: int, end: int) -> dict:
        """Formatting of a visible-text span: {'italic','bold','subscript','superscript'} -> True/False/None(mixed)."""
        if self._font is None or end <= start:
            return {}
        return self._font(para, start, end) or {}

    def p(self, key, default=None):
        """Dotted profile lookup: ctx.p('refs.style')."""
        cur = self.profile
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


# ---------------------------------------------------------------------------
# Protected spans (never edited by text rules): URLs, DOIs, e-mails, ORCID, ISBN
# ---------------------------------------------------------------------------
_PROTECT_RE = re.compile(
    r"(https?://\S+|www\.\S+|\b10\.\d{4,9}/\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+"
    r"|\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b|\bISBN[\s:]*[\d-]{10,17}"
    r"|\bdoi:\s*\S+)",
    re.I,
)


def protected_spans(text: str) -> list:
    spans = []
    for m in _PROTECT_RE.finditer(text):
        s, e = m.span()
        # don't swallow trailing sentence punctuation
        while e > s and text[e - 1] in ".,;)":
            e -= 1
        spans.append((s, e))
    return spans


def overlaps(spans, s, e) -> bool:
    return any(a < e and s < b for a, b in spans)


def minimal_diff(old: str, new: str) -> tuple:
    """Trim common prefix/suffix. Returns (prefix_len, old_mid, new_mid)."""
    i = 0
    while i < len(old) and i < len(new) and old[i] == new[i]:
        i += 1
    j = 0
    while j < len(old) - i and j < len(new) - i and old[-1 - j] == new[-1 - j]:
        j += 1
    return i, old[i:len(old) - j], new[i:len(new) - j]


def apply_hits_to_text(text: str, hits: list) -> str:
    """Apply non-overlapping edit hits (paragraph offsets) to a string. Used by tests/simulation."""
    out = text
    taken = []
    for h in sorted([h for h in hits if h.is_edit], key=lambda h: (h.start, h.end)):
        if overlaps(taken, h.start, max(h.end, h.start + 1)):
            continue
        taken.append((h.start, max(h.end, h.start + 1)))
    edits = [h for h in hits if h.is_edit and (h.start, max(h.end, h.start + 1)) in taken]
    for h in sorted(edits, key=lambda h: h.start, reverse=True):
        out = out[:h.start] + h.new + out[h.end:]
    return out


def preserve_case(src: str, repl: str) -> str:
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl

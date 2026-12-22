"""Word COM bridge: reads the open document into a Snapshot and applies Hits back as tracked changes,
tracked formatting and comments.

Visible text = paragraph Range.Text with the revisions view set to "Final": Word omits tracked deletions
(and shows field results only). A visible offset is turned into a document position by binary search on
len(doc.Range(paraStart, p).Text) – a handful of cheap calls – so no per-revision or per-character COM
loops are needed. Lengths are counted in UTF-16 units, as Word counts them.

All methods must be called from the single COM worker thread (pythoncom.CoInitialize() done there)."""
from __future__ import annotations

import bisect
import contextlib
import difflib
import os
import re
import shutil
import sys
import unicodedata
from typing import Optional

import pythoncom  # noqa: F401
import win32com


def _wrapper_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Margo", "gen_py",
                        "%d.%d" % sys.version_info[:2])


def _own_wrapper_cache(reset=False):
    """Keep pywin32's generated Word wrappers in Margo's own folder. The default is %TEMP%, where Windows'
    clean-up deletes some of the files after a while; Word then looks as if it were not running."""
    try:
        p = _wrapper_dir()
        if reset:
            shutil.rmtree(p, ignore_errors=True)
            for m in [m for m in sys.modules if m.startswith("win32com.gen_py.")]:
                del sys.modules[m]
        os.makedirs(p, exist_ok=True)
        import win32com.gen_py
        win32com.__gen_path__ = p
        win32com.gen_py.__path__ = [p]
        g = sys.modules.get("win32com.client.gencache")
        if g:                                  # already loaded: read the new folder's index
            g.versionRedirectMap.clear()
            g.clsidToTypelib.clear()
            g.__init__()
    except Exception:
        pass                                   # keep the default folder


_own_wrapper_cache()
import win32com.client  # noqa: E402

from console import con
from core import Para, Snapshot, classify_style, finalize_roles, minimal_diff

WD_UNDEFINED = 9999999
WD_FIELD_HYPERLINK = 88
WD_REVISIONS_VIEW_FINAL = 0
WD_MARKUP_NONE, WD_MARKUP_SIMPLE = 0, 1
FMT_PROPS = {"italic": "Italic", "bold": "Bold", "subscript": "Subscript", "superscript": "Superscript"}


class WordNotRunning(Exception):
    pass


class DocumentLocked(Exception):
    pass


def u16(s: str) -> int:
    return len((s or "").encode("utf-16-le", "surrogatepass")) // 2


BUSY_HRESULTS = (-2147418111, -2147417846)   # RPC_E_CALL_REJECTED, RPC_E_SERVERCALL_RETRYLATER


def is_busy(e) -> bool:
    """Word refuses COM calls while busy (saving, repaginating, converting an old .doc)."""
    return getattr(e, "hresult", None) in BUSY_HRESULTS or (getattr(e, "args", None) or [None])[0] in BUSY_HRESULTS


def retry_busy(fn, *a, tries=60, delay=0.25, **k):
    """Run a COM read (safe to repeat) again while Word reports it is busy."""
    import time
    for n in range(tries):
        try:
            return fn(*a, **k)
        except Exception as e:
            if not is_busy(e) or n == tries - 1:
                raise
            time.sleep(delay)


def _busy_safe(method):
    import functools

    @functools.wraps(method)
    def wrapper(*a, **k):
        return retry_busy(method, *a, **k)
    return wrapper


def _is_math_letter(ch):
    cp = ord(ch)
    return 0x1D400 <= cp <= 0x1D7FF or ch in "\u210e\u212c\u2130\u2131\u210b\u2110\u2112\u2133\u211b"


def _is_italic_char(ch):
    import unicodedata
    if ch == "\u210e":                    # PLANCK CONSTANT = math italic h
        return True
    return _is_math_letter(ch) and "ITALIC" in unicodedata.name(ch, "")


def _restore_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Margo", "word_restore.json")


def _save_restore_file(orig):
    import json
    p = _restore_path()
    if os.path.exists(p):                      # a stale file holds the real originals: keep it
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(orig, f)


def _drop_restore_file():
    try:
        os.remove(_restore_path())
    except OSError:
        pass


def recover_word_options(app):
    """Put back Word's options if an earlier run was killed before it could restore them.
    Returns the restored values, or None."""
    import json
    p = _restore_path()
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            orig = json.load(f)
        if "local" in orig and app.Options.UseLocalUserInfo != orig["local"]:
            app.Options.UseLocalUserInfo = orig["local"]          # first: it reloads Word's options
        if "smart" in orig:
            app.Options.SmartCutPaste = orig["smart"]
        if orig.get("user"):
            app.UserName = orig["user"]
            app.UserInitials = orig.get("initials") or initials(orig["user"])
    except Exception:
        return None
    _drop_restore_file()
    return orig


def initials(author: str) -> str:
    """'CE' -> 'CE', 'Sample Editor' -> 'SE'."""
    a = (author or "").strip()
    if re.fullmatch(r"[A-Z]{1,4}", a):
        return a
    return "".join(w[0].upper() for w in re.findall(r"[A-Za-z]+", a))[:4] or "CE"


def get_word():
    try:
        try:
            app = win32com.client.GetActiveObject("Word.Application")
            _ = app.Documents
        except AttributeError:                 # damaged wrapper cache: rebuild it once
            _own_wrapper_cache(reset=True)
            app = win32com.client.GetActiveObject("Word.Application")
    except Exception as e:
        raise WordNotRunning("Microsoft Word is not running. Open the chapter in Word first.") from e
    return _early(app)


_EARLY = {"ok": None}


def _early(app):
    """Early-bound (typed) COM wrappers: late binding re-reads Word's type information for every new Range,
    which was over half of the run time. Generated on demand per interface, so the first use is quick.
    Falls back to late binding if the wrappers can't be generated (e.g. no writable cache folder)."""
    if _EARLY["ok"] is False:
        return app
    try:
        from win32com.client import gencache
        typed = gencache.EnsureDispatch(app)
        _EARLY["ok"] = True
        return typed
    except Exception:
        _EARLY["ok"] = False
        return app


def list_documents():
    app = get_word()
    out = []
    for d in app.Documents:
        out.append({"name": d.Name, "full": d.FullName})
    try:
        active = app.ActiveDocument.FullName
    except Exception:
        active = None
    return out, active


def _strip_marks(t: str) -> str:
    t = t or ""
    while t and t[-1] in "\r\x07":
        t = t[:-1]
    return t


class ParaMap:
    __slots__ = ("start", "end", "text", "cache")

    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text          # visible text without paragraph/cell mark
        self.cache = {}           # python index -> document position


def norm_text(t):
    """Letters and digits only; Word's math letters become plain ones."""
    return re.sub(r"\W|_", "", unicodedata.normalize("NFKC", t or ""))


def find_paragraph(pieces, number, versions):
    """Index in `pieces` of paragraph `number`: the same text (the k-th copy for the k-th copy), else the most similar."""
    for texts in versions:
        want = texts[number]
        if not want:
            continue
        same = [i for i, t in enumerate(pieces) if t == want]
        if same:
            return same[min(sum(1 for t in texts[:number] if t == want), len(same) - 1)]
    best, score = None, 0.6
    for want in {texts[number] for texts in versions if texts[number]}:
        for i, t in enumerate(pieces):
            if not t or min(len(t), len(want)) < 0.5 * max(len(t), len(want)):
                continue
            m = difflib.SequenceMatcher(None, want, t, autojunk=False)
            if m.real_quick_ratio() > score and m.quick_ratio() > score and (q := m.ratio()) > score:
                best, score = i, q
    return best


class WordBridge:
    def __init__(self, full_name: Optional[str] = None):
        self.app = get_word()
        try:
            recover_word_options(self.app)
        except Exception:
            pass
        self.doc = None
        if full_name:
            for d in self.app.Documents:
                if d.FullName == full_name or d.Name == full_name:
                    self.doc = d
                    break
        if self.doc is None:
            self.doc = self.app.ActiveDocument
        self.maps: list = []
        self.snap: Optional[Snapshot] = None
        self._saved_user = None
        self._saved_smart = None
        self._saved_local = None
        self._saved_view = None
        self.author = None

    @property
    def name(self):
        return self.doc.Name

    # ------------------------------------------------------------------ session
    def check_editable(self):
        """Raise a clear error if Word won't let Margo edit the document."""
        try:
            prot = self.doc.ProtectionType
        except Exception:
            prot = -1
        if prot not in (-1, 0):    # wdNoProtection, wdAllowOnlyRevisions (tracked changes only – fine)
            kind = {1: "comments only", 2: "filling in forms only", 3: "read-only"}.get(prot, "restricted editing")
            raise DocumentLocked(f"“{self.doc.Name}” is protected ({kind}). Turn off the protection in Word "
                                 f"(Review › Restrict Editing › Stop Protection), then run again.")

    @_busy_safe
    def begin(self, author: Optional[str] = None):
        self.check_editable()
        recover_word_options(self.app)
        try:                                   # originals, saved to disk too: a killed run is undone next start
            orig = {"local": self.app.Options.UseLocalUserInfo, "smart": self.app.Options.SmartCutPaste,
                    "user": self.app.UserName, "initials": self.app.UserInitials}
            _save_restore_file(orig)
        except Exception:
            pass
        self.doc.TrackRevisions = True
        try:
            self.doc.TrackFormatting = True
        except Exception:
            pass
        if author:
            self.author = author
            # When signed in to Office, Word ignores UserName unless "use these values regardless of sign-in" is on.
            # NB: changing UseLocalUserInfo makes Word reload its options (SmartCutPaste flips back on), so it
            # must be set before SmartCutPaste and restored before it.
            try:
                if self._saved_local is None:
                    self._saved_local = self.app.Options.UseLocalUserInfo
                if not self.app.Options.UseLocalUserInfo:
                    self.app.Options.UseLocalUserInfo = True
            except Exception:
                pass
        # Word's "smart cut and paste" silently swallows or adds neighbouring spaces when text is deleted.
        try:
            if self._saved_smart is None:
                self._saved_smart = self.app.Options.SmartCutPaste
            self.app.Options.SmartCutPaste = False
        except Exception:
            pass
        if author:
            self._saved_user = (self.app.UserName, self.app.UserInitials)
            self.app.UserName = author
            self.app.UserInitials = initials(author)

    @_busy_safe
    def end(self):
        self.screen(True)
        self._restore_view()
        if self._saved_local is not None:      # first: it reloads Word's options (see begin)
            try:
                if self.app.Options.UseLocalUserInfo != self._saved_local:
                    self.app.Options.UseLocalUserInfo = self._saved_local
            except Exception:
                pass
            self._saved_local = None
        if self._saved_smart is not None:
            try:
                self.app.Options.SmartCutPaste = self._saved_smart
            except Exception:
                pass
            self._saved_smart = None
        if self._saved_user:
            try:
                self.app.UserName, self.app.UserInitials = self._saved_user
            except Exception:
                pass
            self._saved_user = None
        _drop_restore_file()

    def screen(self, on: bool):
        try:
            self.app.ScreenUpdating = bool(on)
        except Exception:
            pass

    @_busy_safe
    def undo_start(self, label):
        # all Word windows share one user name: another Word or Margo may have changed it since begin()
        if self._saved_user and self.author:
            try:
                if self.app.UserName != self.author:
                    if not self.app.Options.UseLocalUserInfo:
                        self.app.Options.UseLocalUserInfo = True
                        self.app.Options.SmartCutPaste = False
                    self.app.UserName, self.app.UserInitials = self.author, initials(self.author)
            except Exception:
                pass
        try:
            self.app.UndoRecord.StartCustomRecord(label[:60])
        except Exception:
            pass

    @_busy_safe
    def undo_end(self):
        try:
            if self.app.UndoRecord.IsRecordingCustomRecord:
                self.app.UndoRecord.EndCustomRecord()
        except Exception:
            pass

    def _final_view(self):
        """Range.Text must reflect the final text. Word hides tracked deletions from Range.Text only in the
        Final view with Simple or No markup – with "All Markup" deleted text is returned as if it were live.
        The user's view is restored in end()."""
        try:
            f = self.doc.ActiveWindow.View.RevisionsFilter
            if self._saved_view is None:
                self._saved_view = (f.View, f.Markup)
            if f.View != WD_REVISIONS_VIEW_FINAL:
                f.View = WD_REVISIONS_VIEW_FINAL
            if f.Markup not in (WD_MARKUP_NONE, WD_MARKUP_SIMPLE):
                f.Markup = WD_MARKUP_SIMPLE
        except Exception:
            pass

    @_busy_safe
    def _restore_view(self):
        if self._saved_view is None:
            return
        try:
            f = self.doc.ActiveWindow.View.RevisionsFilter
            view, markup = self._saved_view
            if f.Markup != markup:
                f.Markup = markup
            if f.View != view:
                f.View = view
        except Exception:
            pass
        self._saved_view = None

    # ------------------------------------------------------------------ reading
    @_busy_safe
    def snapshot(self, style_overrides=None, progress=None) -> Snapshot:
        self._final_view()
        self.screen(False)
        try:
            paras, self.maps = [], []
            n = self.doc.Paragraphs.Count
            tno, prev_in = 0, False
            for i, p in enumerate(self.doc.Paragraphs):
                r = p.Range
                raw = r.Text or ""
                m = ParaMap(r.Start, r.End, _strip_marks(raw))
                try:
                    style = p.Style.NameLocal
                except Exception:
                    style = ""
                in_table = raw.endswith("\x07")
                table = ()
                if in_table:
                    if not prev_in:
                        tno += 1
                    try:
                        c = r.Cells(1)
                        table = (tno, int(c.RowIndex), int(c.ColumnIndex))
                    except Exception:
                        table = (tno, 0, 0)
                prev_in = in_table
                try:
                    is_list = r.ListFormat.ListType != 0
                except Exception:
                    is_list = False
                role, level = classify_style(style, style_overrides)
                paras.append(Para(idx=i, text=m.text, style=style, role=role, level=level,
                                  in_table=in_table, table=table, is_list=is_list))
                self.maps.append(m)
                if progress and (i + 1) % 25 == 0:
                    progress(i + 1, n)
            self.snap = Snapshot(paras)
            finalize_roles(self.snap)
            self._mark_locked(paras)
            self.snap.notes = self._notes()
            return self.snap
        finally:
            self.screen(True)

    def _notes(self):
        """Footnote and endnote reference marks that are visible (not deleted), in document order."""
        from core import Note
        out = []
        starts = [m.start for m in self.maps]
        for kind, coll in (("endnote", "Endnotes"), ("footnote", "Footnotes")):
            try:
                notes = list(getattr(self.doc, coll))
            except Exception:
                continue
            k = 0
            for n in notes:
                try:
                    a = n.Reference.Start
                    i = bisect.bisect_right(starts, a) - 1
                    if i < 0:
                        continue
                    off = self._vis_index(i, a)
                    if off >= len(self.maps[i].text) or self.maps[i].text[off] != "\x02" or self.pos(i, off) != a:
                        continue                         # deleted (tracked) or not in the main text
                    k += 1
                    out.append(Note(kind, i, off, k, (n.Range.Text or "").strip()))
                except Exception:
                    continue
        return out

    def append_paras(self, i, items, before=False):
        """Add paragraphs [(style, text[, (length, props)])] after (or before) paragraph i as a tracked insertion
        and shift later positions."""
        r = self._para_range(i)
        size = self.doc.Content.End
        if before:
            at = r.Start
            self.doc.Range(at, at).InsertBefore("".join(x[1] + "\r" for x in items))
            pos = at
        else:
            at = r.End - 1                               # just before paragraph i's mark
            self.doc.Range(at, at).InsertAfter("".join("\r" + x[1] for x in items))
            pos = at + 1
        grown = self.doc.Content.End - size
        for style, t, *fmt in items:
            p = self.doc.Range(pos, pos).Paragraphs(1)
            if style:
                try:
                    p.Style = style
                except Exception:
                    pass                                 # the template has no such style: keep the text style
            if fmt:
                a, z = p.Range.Start, p.Range.End
                n, props = fmt[0]
                for prop, v in props.items():
                    setattr(self.doc.Range(a + n, z).Font, FMT_PROPS[prop], False)      # it may inherit the mark before it
                    setattr(self.doc.Range(a, a + n).Font, FMT_PROPS[prop], v)
            pos = p.Range.End
        for m in self.maps[i if before else i + 1:]:
            m.start += grown
            m.end += grown
            m.cache = {}

    def _mark_locked(self, paras):
        """Field results, equations and locked content controls must not be edited by text rules: Word
        regenerates field results (citations, cross-references, dates, SEQ numbers, TOC), and a hyperlink's
        display text is the author's link label."""
        spans = []
        try:
            for f in self.doc.Fields:
                try:
                    spans.append((f.Code.Start - 1, f.Result.End + 1))
                except Exception:
                    continue
        except Exception:
            pass
        try:
            for m in self.doc.OMaths:
                spans.append((m.Range.Start, m.Range.End))
        except Exception:
            pass
        try:
            for c in self.doc.ContentControls:
                if c.LockContents:
                    spans.append((c.Range.Start - 1, c.Range.End + 1))
        except Exception:
            pass
        try:
            for s in self.doc.InlineShapes:              # Word's text has a "/" for a picture in the line
                spans.append((s.Range.Start, s.Range.End))
        except Exception:
            pass
        if not spans:
            return
        starts = [m.start for m in self.maps]
        for a, b in spans:
            i = max(0, bisect.bisect_right(starts, a) - 1)
            while i < len(self.maps) and self.maps[i].start < b:
                m = self.maps[i]
                if m.end > a:
                    s = self._vis_index(i, max(a, m.start))
                    e = self._vis_index(i, min(b, m.end))
                    if e > s:
                        paras[i].locked.append((s, e))
                i += 1

    def _para_range(self, i):
        m = self.maps[i]
        return self.doc.Range(m.start, m.start).Paragraphs(1).Range

    @_busy_safe
    def refresh_para(self, i: int) -> str:
        """Re-read paragraph i after an edit; shift cached positions of later paragraphs."""
        old = self.maps[i]
        r = self._para_range(i)
        if r.Start != old.start:
            r = self.doc.Paragraphs(i + 1).Range
        m = ParaMap(r.Start, r.End, _strip_marks(r.Text))
        delta = m.end - old.end
        self.maps[i] = m
        if delta:
            for j in range(i + 1, len(self.maps)):
                mj = self.maps[j]
                mj.start += delta
                mj.end += delta
                mj.cache = {}
        if self.snap:
            self.snap.paras[i].text = m.text
        return m.text

    def verify_para(self, i: int) -> bool:
        """True if the cached paragraph still matches Word (the user may have typed during a pause)."""
        m = self.maps[i]
        try:
            r = self._para_range(i)
            return r.Start == m.start and r.End == m.end and _strip_marks(r.Text) == m.text
        except Exception:
            return False

    def current_text(self, i):
        return self.maps[i].text

    # ------------------------------------------------------------------ positions
    @_busy_safe
    def _vis_len(self, a, b):
        return u16(self.doc.Range(a, b).Text) if b > a else 0

    def pos(self, i, k):
        """Document position of visible character k (python index) of paragraph i.
        k == len(text) gives the position just after the last visible character."""
        m = self.maps[i]
        if k in m.cache:
            return m.cache[k]
        if k >= len(m.text):
            if not m.text:
                p = m.start
            else:
                last = len(m.text) - 1
                p = self.pos(i, last) + u16(m.text[last])
            m.cache[k] = p
            return p
        k16 = u16(m.text[:k])
        # fast path: guess from the hidden-character offset of the nearest cached lookup at or before k
        prev = [(kk, pp) for kk, pp in m.cache.items() if kk <= k and kk < len(m.text)]
        hidden = 0
        if prev:
            kk, pp = max(prev)
            hidden = pp - m.start - u16(m.text[:kk])
        guess = m.start + k16 + hidden
        if m.start <= guess < m.end and self._vis_len(m.start, guess) == k16 and \
                self._vis_len(m.start, guess + 1) == k16 + 1:
            m.cache[k] = guess
            return guess
        lo, hi = m.start, m.end
        while lo < hi:
            mid = (lo + hi) // 2
            if self._vis_len(m.start, mid) < k16 + 1:
                lo = mid + 1
            else:
                hi = mid
        p = lo - 1
        m.cache[k] = p
        return p

    def _rng(self, i, s, e):
        a = self.pos(i, s)
        if e <= s:                                       # an insertion point
            a = self._beside_field(i, a)
            return self.doc.Range(a, a)
        return self.doc.Range(a, self.pos(i, e - 1) + u16(self.maps[i].text[e - 1]))

    def _vis_index(self, i, dp):
        """Visible python index of document position dp inside paragraph i."""
        m = self.maps[i]
        k16 = self._vis_len(m.start, dp)
        # utf-16 offset -> python index
        acc = 0
        for idx, ch in enumerate(m.text):
            if acc >= k16:
                return idx
            acc += u16(ch)
        return len(m.text)

    # ------------------------------------------------------------------ formatting queries
    @_busy_safe
    def font(self, i, s, e):
        if e <= s:
            return {}
        r = self._rng(i, s, e)
        f = r.Font
        out = {}
        for prop, com in FMT_PROPS.items():
            v = getattr(f, com)
            out[prop] = None if v == WD_UNDEFINED else bool(v)
        return out

    @_busy_safe
    def formatted(self, prop):
        """All visible spans with a character property, using Word's Find with formatting."""
        com = FMT_PROPS[prop]
        starts = [m.start for m in self.maps]
        res = []
        rng = self.doc.Content
        f = rng.Find
        f.ClearFormatting()
        f.Text = ""
        f.Replacement.Text = ""
        f.Forward = True
        f.Wrap = 0
        f.Format = True
        f.MatchWildcards = False
        setattr(f.Font, com, True)
        last, guard = -1, 0
        while f.Execute() and guard < 20000:
            guard += 1
            a, b = rng.Start, rng.End
            if a <= last or b <= a:
                break
            last = a
            i = bisect.bisect_right(starts, a) - 1
            while i >= 0 and i < len(self.maps):
                m = self.maps[i]
                s = self._vis_index(i, max(a, m.start))
                e = self._vis_index(i, min(b, m.end))
                if e > s:
                    res.append((i, s, e, {prop: True}))
                if b <= m.end:
                    break
                i += 1
            rng.Collapse(0)
        return res

    # ------------------------------------------------------------------ equations (OMML)
    @_busy_safe
    def equations(self):
        """Every equation in the main text: [{n, para, s, e, start, end, leaves:[{role, row, start, end, disp}]}].
        role is 'sub' / 'sup' for script arguments, else 'base'; row is the line of an equation array."""
        out = []
        starts = [m.start for m in self.maps]
        try:
            oms = self.doc.OMaths
            count = oms.Count
        except Exception:
            return out
        for n in range(1, count + 1):
            try:
                om = oms(n)
                a, z = om.Range.Start, om.Range.End
            except Exception:
                continue
            i = max(0, bisect.bisect_right(starts, a) - 1)
            if i >= len(self.maps):
                continue
            leaves = []
            self._walk_math(om, "base", 0, leaves, 0)
            out.append({"n": n, "para": i, "start": a, "end": z,
                        "s": self._vis_index(i, max(a, self.maps[i].start)),
                        "e": self._vis_index(i, min(z, self.maps[i].end)), "leaves": leaves})
        return out

    # ---- line breaks in long displayed equations (which break is wrong is decided in rules/equations.next_break)
    @contextlib.contextmanager
    def _positions(self):
        """Gives at(p) -> (from the left edge, from the top of the page). Word answers this about ten times faster for
        the cursor than for a Range, so the cursor is borrowed and put back."""
        sel = self.doc.ActiveWindow.Selection
        was, on = sel.Range, self.app.ScreenUpdating
        self.screen(False)
        try:
            self.doc.Range(0, 0).Select()                  # the main text, also if the cursor was in a note

            def at(p):
                sel.SetRange(p, p)
                return sel.Information(5), sel.Information(6)
            yield at
        finally:
            try:
                was.Select()
            finally:
                self.screen(on)

    def _eq_points(self, om, at):
        """The operation symbols outside brackets, fractions and matrices, and where they are on the page."""
        from rules.equations import OPERATORS
        out, prev = [], ""
        a, z = om.Range.Start, om.Range.End
        x, y = at(a)
        out.append({"pos": a, "x": x, "y": y, "op": "", "bracket": False, "unary": False, "starts": True})
        for k in range(1, om.Functions.Count + 1):
            f = om.Functions(k)
            t, r = f.Type, f.Range
            if t in (20, 21, 22):
                p = r.Start
                for ch in r.Text or "":
                    if ch in OPERATORS:
                        x, y = at(p)
                        px, py = at(p - 1) if p > a else (x, y)
                        out.append({"pos": p, "x": x, "y": y, "op": ch, "bracket": prev in ")]}",
                                    "unary": not prev or prev in OPERATORS, "starts": px > x or abs(py - y) > 5})
                    if not ch.isspace():
                        prev = ch
                    p += u16(ch)
                continue
            base = f
            while base.Type in (17, 18, 19) and base.Args(1).Functions.Count:      # (a + b)^2 also ends with a bracket
                base = base.Args(1).Functions(base.Args(1).Functions.Count)
            prev = ")" if base.Type == 5 or base.Type in (20, 21, 22) and (base.Range.Text or "")[-1:] in ")]}" else "x"
        x, y = at(max(a, z - 1))
        out.append({"pos": z, "x": x, "y": y, "op": "", "bracket": False, "unary": False, "starts": False})
        return out

    def long_equations(self):
        starts = [m.start for m in self.maps]
        self._final_view()
        try:
            count = self.doc.OMaths.Count
        except Exception:
            count = 0
        if not count:
            return []
        with self._positions() as at:
            return self._long_equations(count, starts, at)

    def _long_equations(self, count, starts, at):
        from rules.equations import ARROWS, next_break
        out = []
        for n in range(1, count + 1):
            try:
                om = self.doc.OMaths(n)
                a, z = om.Range.Start, om.Range.End
                i = max(0, bisect.bisect_right(starts, a) - 1)
                inline = om.Type == 1
                if i >= len(self.maps) or inline and self.snap.paras[i].role != "equation":
                    continue
                # in a table cell the column decides; a reaction has its own places to break (its arrow)
                if self.snap.paras[i].role == "table_cell" or any(c in ARROWS for c in om.Range.Text or ""):
                    continue
                q, r = at(a), at(max(a, z - 1))
                if q[1] == r[1] and r[0] >= q[0]:
                    continue                                    # one line
                best = next_break(self._eq_points(om, at))
                if not best:
                    continue
                old, new = self._eq_label(om, [best["pos"]])
            except Exception as e:
                con.warn(f"The line breaks of an equation could not be read: {e}", "Word")
                continue
            out.append({"para": i, "start": a, "end": z, "s": self._vis_index(i, max(a, self.maps[i].start)),
                        "e": self._vis_index(i, min(z, self.maps[i].end)), "disp": om.Range.Text or "",
                        "label": old, "new_label": new, "breaks": True, "inline": inline})
        return out

    def _eq_label(self, om, at):
        """(text around the first break, the same with the break shown)"""
        import unicodedata

        def text(a, b):
            """Word leaves out the brackets, and puts \\r between the parts of a function"""
            out = ""
            for k in range(1, om.Functions.Count + 1):
                f = om.Functions(k)
                s, e = max(a, f.Range.Start), min(b, f.Range.End)
                if s >= e:
                    continue
                raw = unicodedata.normalize("NFKC", self.doc.Range(s, e).Text or "")
                parts = [x for x in re.split(r"[\r\x07\x0b]+", raw) if x.strip()]
                if f.Type == 7 and len(parts) == 2:
                    out += "/".join(x if len(x) == 1 else f"({x})" for x in parts)
                else:
                    t = "".join(parts)
                    out += f"({t})" if f.Type == 5 else t
            return out
        p = at[0]
        le, ri = text(om.Range.Start, p), text(p, om.Range.End)
        le, ri = ("\u2026" if len(le) > 40 else "") + le[-40:], ri[:40] + ("\u2026" if len(ri) > 40 else "")
        more = f"  (+{len(at) - 1} more)" if len(at) > 1 else ""
        return le + ri, le + " \u21b5 " + ri + more

    def _math_at(self, a, z):
        """The equation at [a, z). A Range over a part of it would give only that part, so ask for the whole."""
        oms = self.doc.Range(a, z).OMaths
        return oms(1) if oms.Count else None

    def break_eq(self, a, z, eq):
        """Set the line breaks of the equation that starts at a. Returns their distances from a, None if it changed."""
        from rules.equations import next_break
        om = self._math_at(a, z)
        if om is None or (om.Range.Text or "") != eq["disp"]:
            return None
        done = []
        for _ in range(12):
            with self._positions() as at:
                q = next_break(self._eq_points(om, at))
            if not q or q["pos"] - om.Range.Start in done:
                break
            om.Breaks.Add(self.doc.Range(q["pos"], q["pos"] + u16(q["op"])))
            done.append(q["pos"] - om.Range.Start)
            om = self._math_at(a, z)
        if done:
            eq["label"], eq["new_label"] = self._eq_label(om, [om.Range.Start + d for d in sorted(done)])
        return done

    def set_eq_breaks(self, a, z, places, on):
        """Take Margo's breaks away again, or put them back. Returns how many were changed."""
        om, n = self._math_at(a, z), 0
        if om is None:
            return 0
        s = om.Range.Start
        if on:
            for d in sorted(places):
                r = self.doc.Range(s + d, s + d + 1)
                om.Breaks.Add(r)
                n += 1
            return n
        for k in range(om.Breaks.Count, 0, -1):
            if om.Breaks(k).Range.Start - s in places:
                om.Breaks(k).Delete()
                n += 1
        return n

    def _walk_math(self, om, role, row, leaves, depth):
        if depth > 40:
            return
        try:
            nf = om.Functions.Count
        except Exception:
            return
        for k in range(1, nf + 1):
            f = om.Functions(k)
            t = f.Type
            if t in (20, 21, 22):            # text, normal text, literal text
                if t == 20:
                    r = f.Range
                    leaves.append({"role": role, "row": row, "start": r.Start, "end": r.End, "disp": r.Text or ""})
                continue
            nargs = f.Args.Count
            for j in range(1, nargs + 1):
                sub_role, sub_row = role, row
                if t == 17 and j == 2 or t == 18 and j == 2 or t == 15 and j == 1:
                    sub_role = "sub"
                elif t == 19 and j == 2 or t == 18 and j == 3 or t == 15 and j == 2:
                    sub_role = "sup"
                if t == 6:                     # equation array: one row per argument
                    sub_row = row * 100 + j
                self._walk_math(f.Args(j), sub_role, sub_row, leaves, depth + 1)

    @_busy_safe
    def select_range(self, a, b):
        try:
            self.screen(True)
            r = self.doc.Range(a, b)
            r.Select()
            self.app.ActiveWindow.ScrollIntoView(r, True)
        except Exception:
            pass

    def apply_eq(self, a, z, eq):
        """Tracked change of one equation text run: delete it and insert the same run with corrected characters
        (e.g. '.' -> '·') and roman/italic per character. Word doesn't track formatting inside equations, so a
        tracked replacement is what keeps the edit reviewable. Returns the change in document length, or None if
        the run is no longer there."""
        import unicodedata
        r = self.doc.Range(a, z)
        if (r.Text or "") != eq["disp"]:
            return None
        before = self.doc.Content.End
        plain = eq["plain"]
        r.Text = plain
        # the inserted run starts at a; read its displayed characters (math italic letters are 2 UTF-16 units)
        probe = self.doc.Range(a, min(a + 2 * u16(plain) + 4, self.doc.Content.End)).Text or ""
        chars, acc = [], ""
        for ch in probe:
            if len(chars) == len(plain):
                break
            chars.append(ch)
        if "".join(unicodedata.normalize("NFKC", c) if _is_math_letter(c) else c for c in chars) != plain:
            return self.doc.Content.End - before
        want = eq["italic"]
        for idx in range(len(plain) - 1, -1, -1):
            w = want[idx] if idx < len(want) else None
            if w is None or not plain[idx].isalpha():
                continue
            if _is_italic_char(chars[idx]) != w:
                s = a + u16("".join(chars[:idx]))
                self.doc.Range(s, s + u16(chars[idx])).Italic = bool(w)
        return self.doc.Content.End - before

    # ------------------------------------------------------------------ edits
    @_busy_safe
    def flat_xml(self):
        """The document as it is on screen (unsaved edits included), read-only."""
        return self.doc.Content.WordOpenXML

    @_busy_safe
    def show_paragraph(self, number, versions):
        """Select paragraph `number` (from 0) of a revision reading. `versions` holds, for each way Word may show
        tracked text (after / all / before), the normalized text of every paragraph."""
        for fresh in (False, True):
            end = self.doc.Content.End
            cached = getattr(self, "_shown", None)
            if fresh or not cached or cached[0] != end:         # about 2.5 s for a chapter, then kept
                cached = self._shown = (end, [norm_text(p.Range.Text) for p in self.doc.Paragraphs])
            n = find_paragraph(cached[1], number, versions)
            if n is None:
                continue
            r = self.doc.Paragraphs(n + 1).Range
            if norm_text(r.Text) == cached[1][n]:
                break
        else:
            return False
        self.screen(True)
        r.Select()
        self.app.ActiveWindow.ScrollIntoView(r, True)
        return True

    @_busy_safe
    def select(self, i, s, e):
        try:
            self.screen(True)
            r = self._rng(i, s, max(e, s))
            r.Select()
            self.app.ActiveWindow.ScrollIntoView(r, True)
        except Exception:
            pass

    def apply_format(self, i, s, e, props):
        if e <= s:
            return
        r = self._rng(i, s, e)
        for prop, val in props.items():
            com = FMT_PROPS.get(prop)
            if com:
                setattr(r.Font, com, bool(val))

    def _beside_field(self, i, dp):
        """An insertion point at the edge of a field's result, moved out of the field: text inside it is lost when
        Word updates the field."""
        if not (self.snap and self.snap.paras[i].locked):
            return dp
        try:
            for f in self._para_range(i).Fields:
                first, last = f.Code.Start - 1, f.Result.End + 1
                if first < dp < last:
                    if dp <= f.Result.Start:
                        dp = first
                    elif dp >= f.Result.End:
                        dp = last
        except Exception:
            pass
        return dp

    def replace(self, i, s, e, old, new):
        """Tracked minimal replacement of visible span [s, e) (text old) by new."""
        pre, omid, nmid = minimal_diff(old, new)
        a, b = s + pre, s + pre + len(omid)
        if omid and not nmid:
            self._rng(i, a, b).Delete()
        elif not omid:
            r = self._rng(i, a, a)
            dp = r.Start
            r.InsertAfter(nmid)
            # inherit formatting from the preceding visible character (not hidden deleted text)
            if a > 0:
                try:
                    src = self._rng(i, a - 1, a).Font
                    ins = self.doc.Range(dp, dp + u16(nmid)).Font
                    for com in FMT_PROPS.values():
                        v = getattr(src, com)
                        if v != WD_UNDEFINED and getattr(ins, com) != v:
                            setattr(ins, com, v)
                except Exception:
                    pass
        else:
            self._rng(i, a, b).Text = nmid

    def apply_hit(self, hit, start, new_text=None):
        """Apply a hit whose old text now sits at visible offset `start`. new_text overrides hit.new."""
        i = hit.para
        shift = start - hit.start
        for fs, fe, props in hit.fmt or []:
            self.apply_format(i, fs + shift, fe + shift, props)
        new = hit.new if new_text is None else new_text
        fresh = False
        if new is not None and new != hit.old:
            self.replace(i, start, start + len(hit.old), hit.old, new)
            self.refresh_para(i)
            fresh = True
            if new_text is None:
                for off, ln, props in hit.new_fmt or []:
                    fresh = False
                    self.apply_format(i, start + off, start + off + ln, props)
        if getattr(hit, "append", None):
            self.append_paras(i, hit.append, hit.before)
            fresh = False
        if not fresh:
            self.refresh_para(i)
        return self.maps[i].text

    def has_comment(self, i, text):
        """True if paragraph i already carries a comment with this text (e.g. from an earlier run)."""
        want = " ".join((text or "").split()).casefold()
        try:
            for c in self._para_range(i).Comments:
                if " ".join((c.Range.Text or "").split()).casefold() == want:
                    return True
        except Exception:
            pass
        return False

    def add_comment(self, i, s, e, text):
        m = self.maps[i]
        if e <= s:
            e = min(s + 1, len(m.text))
            s = max(0, e - 1)
        self.comment_at(self._rng(i, s, e), text)

    def comment_at(self, rng, text):
        c = self.doc.Comments.Add(rng, text)
        if self.author:
            try:
                c.Author = self.author
                c.Initial = initials(self.author)
            except Exception:
                pass

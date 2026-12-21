"""Build a Snapshot directly from a .docx (no Word). Used for offline testing / simulation and as a fast
fallback reader. Visible text = accepted view (tracked insertions kept, tracked deletions dropped)."""
from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree as ET

from core import Note, Para, Snapshot, classify_style, finalize_roles

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def _on(el):
    if el is None:
        return False
    v = el.get(W + "val")
    return v not in ("0", "false", "off", "none")


class DocxParagraph:
    def __init__(self):
        self.chars = []   # list of (char, props)
        self.style = ""
        self.in_table = False
        self.table = ()
        self.is_list = False
        self.locked = []  # [(start, end)] spans that must not be edited (equations), as in live Word
        self.notes = []   # [(offset, kind, id)] footnote/endnote reference marks

    @property
    def text(self):
        return "".join(c for c, _ in self.chars)


def _run_props(rpr):
    props = {"bold": False, "italic": False, "subscript": False, "superscript": False}
    if rpr is None:
        return props
    props["bold"] = _on(rpr.find(W + "b"))
    props["italic"] = _on(rpr.find(W + "i"))
    va = rpr.find(W + "vertAlign")
    if va is not None:
        v = va.get(W + "val")
        props["subscript"] = v == "subscript"
        props["superscript"] = v == "superscript"
    return props


def _collect(el, out: DocxParagraph, props=None):
    for ch in el:
        tag = ch.tag
        if tag == W + "r":
            p = _run_props(ch.find(W + "rPr"))
            for x in ch:
                t = x.tag
                if t == W + "t":
                    out.chars.extend((c, p) for c in (x.text or ""))
                elif t == W + "tab":
                    out.chars.append(("\t", p))
                elif t in (W + "br", W + "cr"):
                    out.chars.append(("\x0b", p))
                elif t == W + "noBreakHyphen":
                    out.chars.append(("‑", p))
                elif t == W + "softHyphen":
                    pass
                elif t == W + "sym":
                    out.chars.append(("□", p))
                elif t in (W + "drawing", W + "pict", W + "object"):
                    out.chars.append(("\x01", p))
                elif t in (W + "footnoteReference", W + "endnoteReference"):
                    if hasattr(out, "notes"):
                        out.notes.append((len(out.chars), "footnote" if t == W + "footnoteReference" else "endnote",
                                          x.get(W + "id")))
                    out.chars.append(("\x02", p))
        elif tag == W + "del" or tag == W + "moveFrom":
            continue
        elif tag in (W + "ins", W + "moveTo", W + "hyperlink", W + "smartTag", W + "fldSimple", W + "sdt",
                     W + "sdtContent", W + "customXml"):
            _collect(ch, out, props)
        elif tag in (M + "oMath", M + "oMathPara"):
            p = {"bold": False, "italic": True, "subscript": False, "superscript": False}
            a = len(out.chars)
            for t in ch.iter(M + "t"):
                out.chars.extend((c, p) for c in (t.text or ""))
            out.locked.append((max(0, a - 1), len(out.chars) + 1))


def read_docx(path: str, style_overrides=None) -> tuple:
    """Return (Snapshot, list[DocxParagraph]) for the main document body."""
    z = zipfile.ZipFile(path)
    smap = {}
    if "word/styles.xml" in z.namelist():
        for s in ET.fromstring(z.read("word/styles.xml")).iter(W + "style"):
            n = s.find(W + "name")
            smap[s.get(W + "styleId")] = n.get(W + "val") if n is not None else s.get(W + "styleId")
    root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    paras = []
    tno = [0]

    def walk(el, table=None):
        for ch in el:
            if ch.tag == W + "p":
                dp = DocxParagraph()
                ppr = ch.find(W + "pPr")
                if ppr is not None:
                    ps = ppr.find(W + "pStyle")
                    if ps is not None:
                        dp.style = smap.get(ps.get(W + "val"), ps.get(W + "val"))
                    dp.is_list = ppr.find(W + "numPr") is not None
                _collect(ch, dp)
                if table:
                    dp.in_table = True
                    dp.table = table
                paras.append(dp)
            elif ch.tag == W + "tbl":
                tno[0] += 1
                t = tno[0]
                for ri, tr in enumerate(ch.findall(W + "tr"), 1):
                    for ci, tc in enumerate(tr.findall(W + "tc"), 1):
                        walk(tc, (t, ri, ci))
            elif ch.tag in (W + "sdt", W + "sdtContent", W + "customXml"):
                walk(ch, table)

    walk(body)
    snap_paras = []
    for i, dp in enumerate(paras):
        role, level = classify_style(dp.style, style_overrides)
        snap_paras.append(Para(idx=i, text=dp.text, style=dp.style, role=role, level=level,
                               in_table=dp.in_table, table=dp.table, is_list=dp.is_list,
                               locked=list(dp.locked)))
    snap = Snapshot(snap_paras)
    finalize_roles(snap)
    texts = {}
    for kind in ("endnote", "footnote"):
        part = f"word/{kind}s.xml"
        if part in z.namelist():
            for n in ET.fromstring(z.read(part)).iter(W + kind):
                bits = []
                for p in n.iter(W + "p"):
                    dp = DocxParagraph()
                    _collect(p, dp)
                    bits.append(dp.text)
                texts[(kind, n.get(W + "id"))] = " ".join(b for b in bits if b.strip()).strip()
    count = {"endnote": 0, "footnote": 0}
    for i, dp in enumerate(paras):
        for off, kind, nid in dp.notes:
            count[kind] += 1
            snap.notes.append(Note(kind, i, off, count[kind], texts.get((kind, nid), "")))
    return snap, paras


class OfflineDoc:
    """Mutable offline document: text + per-character formatting, supports applying hits."""

    def __init__(self, path, style_overrides=None):
        self.snap, self.dparas = read_docx(path, style_overrides)

    def font(self, pi, s, e):
        chars = self.dparas[pi].chars[s:e]
        if not chars:
            return {}
        out = {}
        for k in ("bold", "italic", "subscript", "superscript"):
            vals = {c[1].get(k, False) for c in chars}
            out[k] = vals.pop() if len(vals) == 1 else None
        return out

    def formatted(self, prop):
        res = []
        for pi, dp in enumerate(self.dparas):
            i = 0
            n = len(dp.chars)
            while i < n:
                if dp.chars[i][1].get(prop):
                    j = i
                    while j < n and dp.chars[j][1].get(prop):
                        j += 1
                    res.append((pi, i, j, self.font(pi, i, j)))
                    i = j
                else:
                    i += 1
        return res

    def apply(self, hit, delta=0):
        """Apply one hit (positions shifted by delta). Returns the change in paragraph length."""
        dp = self.dparas[hit.para]
        s, e = hit.start + delta, hit.end + delta
        if hit.new is not None and hit.new != hit.old:
            base = dict(dp.chars[s - 1][1]) if s > 0 and s - 1 < len(dp.chars) else (
                dict(dp.chars[s][1]) if s < len(dp.chars) else {"bold": False, "italic": False,
                                                               "subscript": False, "superscript": False})
            if s < len(dp.chars) and e > s:
                base = dict(dp.chars[s][1])
            new_chars = [(c, dict(base)) for c in hit.new]
            for off, ln, props in hit.new_fmt:
                for k in range(off, min(off + ln, len(new_chars))):
                    new_chars[k][1].update(props)
            dp.chars[s:e] = new_chars
            d = len(hit.new) - (e - s)
        else:
            d = 0
        for fs, fe, props in hit.fmt:
            for k in range(fs + delta, fe + delta):
                if 0 <= k < len(dp.chars):
                    c, pr = dp.chars[k]
                    pr = dict(pr)
                    pr.update(props)
                    dp.chars[k] = (c, pr)
        self.snap.paras[hit.para].text = dp.text
        return d

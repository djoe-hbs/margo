"""Both sides of a copyedit, read from a .docx (or Word's flat XML): the text before and after the tracked changes
of the chosen author(s), character by character. Nothing is written to the document.

Every character is (char, before_props, after_props, state) with state "keep", "ins" or "del".
Changes by other authors are taken as already accepted: they are part of the Before text.
"""
from __future__ import annotations

import difflib
import re
import zipfile
from collections import Counter
from xml.etree import ElementTree as ET

from core import Para, Snapshot, classify_style, finalize_roles
from docx_snapshot import M, W, _on

PROPS = ("bold", "italic", "subscript", "superscript")
PLAIN = dict.fromkeys(PROPS, False)
PKG = "{http://schemas.microsoft.com/office/2006/xmlPackage}"
KEEP, INS, DEL = "keep", "ins", "del"


def load_parts(path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: ET.fromstring(z.read(n)) for n in z.namelist()
                if n in ("word/document.xml", "word/styles.xml", "word/comments.xml")}


def parts_from_flat(xml: str) -> dict:
    """Parts of Range.WordOpenXML (flat OPC), so unsaved edits in the open document count too."""
    out = {}
    for part in ET.fromstring(xml).iter(PKG + "part"):
        name = (part.get(PKG + "name") or "").lstrip("/")
        data = part.find(PKG + "xmlData")
        if data is not None and len(data) and name in ("word/document.xml", "word/styles.xml", "word/comments.xml"):
            out[name] = data[0]
    if "word/document.xml" not in out:
        raise ValueError("Word did not return the document text.")
    return out


def authors(parts) -> list:
    """[(author, number of tracked changes)], most active first."""
    c = Counter()
    for el in parts["word/document.xml"].iter():
        if el.tag in (W + "ins", W + "del", W + "rPrChange", W + "moveFrom", W + "moveTo"):
            c[el.get(W + "author") or "Unknown"] += 1
    return c.most_common()


class _Styles:
    def __init__(self, root):
        self.names, self.props = {}, {}
        for s in (root.iter(W + "style") if root is not None else ()):
            sid, n = s.get(W + "styleId"), s.find(W + "name")
            self.names[sid] = n.get(W + "val") if n is not None else sid
            if s.get(W + "type") == "character":
                self.props[sid] = _direct(s.find(W + "rPr"))

    def run(self, rpr):
        p = dict(PLAIN)
        if rpr is not None:
            rs = rpr.find(W + "rStyle")
            if rs is not None:
                p.update(self.props.get(rs.get(W + "val"), {}))
            p.update(_direct(rpr))
        return p


def _direct(rpr):
    out = {}
    if rpr is None:
        return out
    for tag, key in (("b", "bold"), ("i", "italic")):
        el = rpr.find(W + tag)
        if el is not None:
            out[key] = _on(el)
    va = rpr.find(W + "vertAlign")
    if va is not None:
        out["subscript"] = va.get(W + "val") == "subscript"
        out["superscript"] = va.get(W + "val") == "superscript"
    return out


class RevPara:
    def __init__(self, idx):
        self.idx = idx
        self.chars = []              # (char, before_props, after_props, state)
        self.style = ""
        self.table = ()
        self.is_list = False
        self.math = []               # spans in self.chars that are equations
        self.comments = []           # (start, end, text) of comments by the chosen author(s), positions in self.chars

    def side(self, after: bool):
        """(text, props, map) of one side; map[k] = index in self.chars."""
        skip = DEL if after else INS
        idx = [i for i, c in enumerate(self.chars) if c[3] != skip]
        return "".join(self.chars[i][0] for i in idx), [self.chars[i][2 if after else 1] for i in idx], idx

    def locked(self, idx):
        out = []
        for a, b in self.math:
            ks = [k for k, i in enumerate(idx) if a <= i < b]
            if ks:
                out.append((max(0, ks[0] - 1), ks[-1] + 2))
        return out


class RevDoc:
    """before / after snapshots with matching paragraph numbers."""

    def __init__(self, rparas, style_overrides=None):
        self.paras = rparas
        self.sides = [[p.side(False) for p in rparas], [p.side(True) for p in rparas]]
        self.snaps = []
        for side in self.sides:
            ps = []
            for p, (text, _props, idx) in zip(rparas, side):
                role, level = classify_style(p.style, style_overrides)
                ps.append(Para(idx=p.idx, text=text, style=p.style, role=role, level=level, in_table=bool(p.table),
                               table=p.table, is_list=p.is_list, locked=p.locked(idx)))
            snap = Snapshot(ps)
            finalize_roles(snap)
            self.snaps.append(snap)
        # a heading emptied or retyped on one side must not change the role on the other
        for b, a in zip(self.snaps[0].paras, self.snaps[1].paras):
            if a.text.strip() and not b.text.strip():
                b.role, b.level = a.role, a.level
            else:
                a.role, a.level = b.role, b.level

    def font(self, after):
        side = self.sides[1 if after else 0]

        def f(pi, s, e):
            props = side[pi][1][s:e]
            if not props:
                return {}
            out = {}
            for k in PROPS:
                v = {x[k] for x in props}
                out[k] = v.pop() if len(v) == 1 else None
            return out
        return f

    def formatted(self, after):
        side, font = self.sides[1 if after else 0], self.font(after)

        def f(prop):
            res = []
            for pi, (_t, props, _i) in enumerate(side):
                k = 0
                while k < len(props):
                    if props[k][prop]:
                        j = k
                        while j < len(props) and props[j][prop]:
                            j += 1
                        res.append((pi, k, j, font(pi, k, j)))
                        k = j
                    else:
                        k += 1
            return res
        return f


def from_revisions(parts, chosen, style_overrides=None, all_comments=False) -> RevDoc:
    """chosen: set of author names whose tracked changes (and comments) are the copyedit."""
    chosen = set(chosen)
    styles = _Styles(parts.get("word/styles.xml"))
    notes = {}
    if parts.get("word/comments.xml") is not None:
        for c in parts["word/comments.xml"].iter(W + "comment"):
            notes[c.get(W + "id")] = (c.get(W + "author") or "", "".join(t.text or "" for t in c.iter(W + "t")))
    out, tno, anchors, ends = [], [0], {}, {}

    def collect(el, rp, ins, dele):
        for ch in el:
            tag = ch.tag
            if tag == W + "r":
                run(ch, rp, ins, dele)
            elif tag in (W + "ins", W + "moveTo"):
                collect(ch, rp, ch.get(W + "author") or "Unknown", dele)
            elif tag in (W + "del", W + "moveFrom"):
                collect(ch, rp, ins, ch.get(W + "author") or "Unknown")
            elif tag in (W + "hyperlink", W + "smartTag", W + "fldSimple", W + "sdt", W + "sdtContent", W + "customXml"):
                collect(ch, rp, ins, dele)
            elif tag == W + "commentRangeStart":
                anchors[ch.get(W + "id")] = (rp.idx, len(rp.chars))
            elif tag == W + "commentRangeEnd":
                ends[ch.get(W + "id")] = (rp.idx, len(rp.chars))
            elif tag in (M + "oMath", M + "oMathPara"):
                a = len(rp.chars)
                p = dict(PLAIN, italic=True)
                math(ch, rp, p, ins, dele)
                rp.math.append((a, len(rp.chars)))

    def math(el, rp, p, ins, dele):
        for ch in el:
            if ch.tag == W + "ins":
                math(ch, rp, p, ch.get(W + "author") or "Unknown", dele)
            elif ch.tag == W + "del":
                math(ch, rp, p, ins, ch.get(W + "author") or "Unknown")
            elif ch.tag == M + "t":
                add(rp, ch.text or "", p, p, ins, dele)
            else:
                math(ch, rp, p, ins, dele)

    def add(rp, text, before, after, ins, dele):
        if dele and dele not in chosen:
            return                                         # gone before the copyedit
        st = INS if ins in chosen else KEEP
        if dele:
            if st == INS:
                return                                     # typed and removed again by the copyeditor
            st = DEL
        rp.chars.extend((c, before, after, st) for c in text)

    def run(r, rp, ins, dele):
        rpr = r.find(W + "rPr")
        after = styles.run(rpr)
        before = after
        ch = rpr.find(W + "rPrChange") if rpr is not None else None
        if ch is not None and (ch.get(W + "author") or "Unknown") in chosen:
            before = styles.run(ch.find(W + "rPr"))
        for x in r:
            t = x.tag
            if t in (W + "t", W + "delText"):
                add(rp, x.text or "", before, after, ins, dele)
            elif t == W + "tab":
                add(rp, "\t", before, after, ins, dele)
            elif t in (W + "br", W + "cr"):
                add(rp, "\x0b", before, after, ins, dele)
            elif t == W + "noBreakHyphen":
                add(rp, "‑", before, after, ins, dele)
            elif t == W + "sym":
                add(rp, "□", before, after, ins, dele)
            elif t in (W + "drawing", W + "pict", W + "object"):
                add(rp, "\x01", before, after, ins, dele)
            elif t in (W + "footnoteReference", W + "endnoteReference"):
                add(rp, "\x02", before, after, ins, dele)

    def walk(el, table=()):
        for ch in el:
            if ch.tag == W + "p":
                rp = RevPara(len(out))
                ppr = ch.find(W + "pPr")
                if ppr is not None:
                    ps = ppr.find(W + "pStyle")
                    if ps is not None:
                        rp.style = styles.names.get(ps.get(W + "val"), ps.get(W + "val"))
                    rp.is_list = ppr.find(W + "numPr") is not None
                rp.table = table
                collect(ch, rp, None, None)
                for c in ch.iter(W + "commentReference"):
                    a, t = notes.get(c.get(W + "id"), ("", ""))
                    if a in chosen or all_comments:
                        cid = c.get(W + "id")
                        s, e = anchors.get(cid, (None, 0)), ends.get(cid, (None, 0))
                        e = e[1] if e[0] == rp.idx else len(rp.chars)
                        rp.comments.append((s[1] if s[0] == rp.idx else 0, e, t))
                out.append(rp)
            elif ch.tag == W + "tbl":
                tno[0] += 1
                t = tno[0]
                for ri, tr in enumerate(ch.findall(W + "tr"), 1):
                    for ci, tc in enumerate(tr.findall(W + "tc"), 1):
                        walk(tc, (t, ri, ci))
            elif ch.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins", W + "moveTo"):
                walk(ch, table)

    walk(parts["word/document.xml"].find(W + "body"))
    return RevDoc(out, style_overrides)


def from_two_files(before_parts, after_parts, style_overrides=None) -> RevDoc:
    """The original and the edited file (changes already accepted, or never tracked)."""
    b = from_revisions(before_parts, (), style_overrides, True)      # every tracked change accepted
    a = from_revisions(after_parts, (), style_overrides, True)
    old_comments = Counter(t for p in b.paras for _s, _e, t in p.comments)
    tb, ta = [p.side(True)[0] for p in b.paras], [p.side(True)[0] for p in a.paras]
    out = []

    def pair(i, j):
        src = a.paras[j] if j is not None else b.paras[i]
        rp = RevPara(len(out))
        rp.style, rp.table, rp.is_list = src.style, src.table, src.is_list
        x = b.paras[i].chars if i is not None else []
        y = a.paras[j].chars if j is not None else []
        sx, sy = "".join(c[0] for c in x), "".join(c[0] for c in y)
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, _words(sx), _words(sy), autojunk=False).get_opcodes():
            i1, i2, j1, j2 = _off(sx, i1), _off(sx, i2), _off(sy, j1), _off(sy, j2)
            if op == "equal":
                rp.chars += [(c[0], c[1], d[2], KEEP) for c, d in zip(x[i1:i2], y[j1:j2])]
                continue
            for o2, a1, a2, b1, b2 in difflib.SequenceMatcher(None, sx[i1:i2], sy[j1:j2], autojunk=False).get_opcodes():
                if o2 == "equal":
                    rp.chars += [(c[0], c[1], d[2], KEEP) for c, d in zip(x[i1 + a1:i1 + a2], y[j1 + b1:j1 + b2])]
                else:
                    rp.chars += [(c[0], c[1], c[1], DEL) for c in x[i1 + a1:i1 + a2]]
                    rp.chars += [(d[0], d[2], d[2], INS) for d in y[j1 + b1:j1 + b2]]
        if j is not None:
            ax = a.paras[j].side(True)[2]
            inv = [k for k, c in enumerate(rp.chars) if c[3] != DEL]
            for s, e, t in a.paras[j].comments:
                if old_comments[t]:
                    old_comments[t] -= 1                             # the original had it already
                    continue
                ks = [inv[n] for n, o in enumerate(ax) if s <= o < e and n < len(inv)]
                rp.comments.append((ks[0], ks[-1] + 1, t) if ks else (0, len(rp.chars), t))
            for s, e in a.paras[j].math:
                ks = [inv[n] for n, o in enumerate(ax) if s <= o < e and n < len(inv)]
                if ks:
                    rp.math.append((ks[0], ks[-1] + 1))
        out.append(rp)

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, tb, ta, autojunk=False).get_opcodes():
        if op == "equal" or i2 - i1 == j2 - j1:
            for i, j in zip(range(i1, i2), range(j1, j2)):
                pair(i, j)
            continue
        js = list(range(j1, j2))
        for i in range(i1, i2):
            best = max(js, key=lambda j: difflib.SequenceMatcher(None, tb[i], ta[j]).quick_ratio(), default=None)
            if best is not None and difflib.SequenceMatcher(None, tb[i], ta[best]).ratio() > 0.5:
                for j in js[:js.index(best)]:
                    pair(None, j)
                pair(i, best)
                js = js[js.index(best) + 1:]
            else:
                pair(i, None)
        for j in js:
            pair(None, j)
    return RevDoc(out, style_overrides)


def _words(s):
    return re.findall(r"\w+|\W", s)


def _off(s, n):
    ws = _words(s)[:n]
    return sum(map(len, ws))

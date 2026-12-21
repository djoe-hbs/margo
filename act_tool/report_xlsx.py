"""Write the validation report: the tabs, columns and look of the manual style-rule sheet, filled with the findings
of one chapter, plus a Summary and an All findings tab."""
from __future__ import annotations

import io
import os
import re
from functools import lru_cache

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.drawing.image import Image as XlImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image, ImageDraw, ImageFont

from validate import CORRECT, MISSED, REVIEW, STATUSES, WRONG

COLUMNS = ["Item", "What to do", "Before", "After", "Track changes", "Status", "Paragraph"]
WIDTHS = [20, 38, 30, 30, 72, 16, 11]
NAVY, BLUE = "FF1F3864", "FF2F5496"
# a different colour for each status: green fixed, red missed, orange wrong change, yellow query pending
STATUS_FILL = {CORRECT: ("FFC6EFCE", "FF006100"), MISSED: ("FFFFC7CE", "FF9C0006"), WRONG: ("FFF8CBAD", "FF833C0B"),
               REVIEW: ("FFFFEB9C", "FF7F6000")}
_thin = Side(style="thin", color="FFBFBFBF")
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
PIC_W, SCALE = 450, 2                     # shown at 450 px like the sample, drawn at twice that
RED, GREY = (192, 0, 0), (110, 110, 110)


def clean(s):
    return _BAD.sub(" ", s.replace("\x0b", " ").replace("\x01", "").replace("\x02", "")).replace("\t", " ")


# ------------------------------------------------------------------ pictures of the tracked change
_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
_FACES = {(False, False): "times.ttf", (True, False): "timesbd.ttf", (False, True): "timesi.ttf", (True, True): "timesbi.ttf"}


@lru_cache(maxsize=None)
def _font(name, size):
    try:
        return ImageFont.truetype(os.path.join(_FONTS, name), size)
    except OSError:
        return None


@lru_cache(maxsize=None)
def _has(name, ch):
    f = _font(name, 40)
    if f is None:
        return False
    if ch.isspace():
        return True
    return bytes(f.getmask(ch)) != bytes(f.getmask("\U0010fffd")) and f.getmask(ch).getbbox() is not None


@lru_cache(maxsize=None)
def _face(ch, bold, italic, size):
    for name in (_FACES[(bold, italic)], "cambria.ttc", "seguisym.ttf", "arial.ttf"):
        if _has(name, ch):
            return _font(name, size)
    return _font(_FACES[(bold, italic)], size) or ImageFont.load_default()


def picture(track, note="") -> bytes:
    """PNG: deletions red and struck out, insertions and format changes red and underlined."""
    size, small = 17 * SCALE, 11 * SCALE
    pad, line_h, width = 8 * SCALE, 26 * SCALE, PIC_W * SCALE
    glyphs = []
    for text, props, state in track:
        for ch in clean(text):
            sub, sup = props.get("subscript"), props.get("superscript")
            f = _face(ch, bool(props.get("bold")), bool(props.get("italic")), int(size * 0.68) if sub or sup else size)
            glyphs.append((ch, f, f.getlength(ch), state, 4 * SCALE if sub else (-5 * SCALE if sup else 0)))
    lines, cur, w, brk = [], [], 0.0, -1
    for g in glyphs:
        cur.append(g)
        w += g[2]
        if g[0] == " ":
            brk = len(cur)
        if w > width - 2 * pad:
            cut = brk if brk > 0 else len(cur) - 1
            lines.append(cur[:cut])
            cur = cur[cut:]
            w, brk = sum(x[2] for x in cur), max((i + 1 for i, x in enumerate(cur) if x[0] == " "), default=-1)
    lines.append(cur)
    fmt = any(s == "fmt" for _t, _p, s in track)
    extra = 16 * SCALE if fmt and note else 0
    height = 2 * pad + len(lines) * line_h + extra
    im = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, width - 1, height - 1], outline=(191, 191, 191), width=SCALE)
    for li, line in enumerate(lines):
        x, base = float(pad), pad + li * line_h + int(line_h * 0.72)
        for ch, f, cw, state, dy in line:
            colour = (0, 0, 0) if state == "keep" else RED
            d.text((x, base + dy), ch, font=f, fill=colour, anchor="ls")
            if state in ("ins", "fmt"):
                d.line([x, base + 5 * SCALE, x + cw, base + 5 * SCALE], fill=RED, width=SCALE)
            elif state == "del":
                y = base + dy - int(5 * SCALE)
                d.line([x, y, x + cw, y], fill=RED, width=SCALE)
            x += cw
    if extra:
        f = _font("arial.ttf", small) or ImageFont.load_default()
        d.text((pad, height - pad), note, font=f, fill=GREY, anchor="ls")
    out = io.BytesIO()
    im.quantize(32).save(out, "PNG", optimize=True)
    return out.getvalue()


def format_note(f):
    """Word's margin text for a formatting change: 'Formatted: Font: Italic'."""
    names = {"bold": "Bold", "italic": "Italic", "subscript": "Subscript", "superscript": "Superscript"}
    told, done = [], set()
    b = [(c, p) for t, p in f.before for c in t]
    a = [(c, p) for t, p in f.after for c in t]
    i = j = 0
    for text, _p, state in f.track:
        for _c in text:
            if state == "fmt" and i < len(b) and j < len(a):
                for k, n in names.items():
                    if b[i][1].get(k) != a[j][1].get(k):
                        s = n if a[j][1].get(k) else "Not " + n
                        if s not in done:
                            done.add(s)
                            told.append(s)
            i += state != "ins"
            j += state != "del"
    return "Formatted: Font: " + ", ".join(told) if told else ""


# ------------------------------------------------------------------ cells
def rich(runs, colour):
    """Text with real italics, bold, sub- and superscripts."""
    joined = []                           # Excel rejects a file with a run that holds only spaces
    for text, p in runs:
        text = clean(text)
        if not text:
            continue
        if joined and (not text.strip() or not joined[-1][0].strip()):
            t0, p0 = joined[-1]
            joined[-1] = (t0 + text, p0 if t0.strip() else p)
        else:
            joined.append((text, p))
    parts = []
    for text, p in joined:
        if text.strip():
            va = "subscript" if p.get("subscript") else ("superscript" if p.get("superscript") else None)
            parts.append(TextBlock(InlineFont(rFont="Arial", sz=10, color=colour, b=bool(p.get("bold")) or None,
                                              i=bool(p.get("italic")) or None, vertAlign=va), text))
    return CellRichText(parts) if parts else None


def _cell(ws, r, c, value, fill="FFFFFFFF", colour="FF000000", bold=False, wrap=True, horizontal=None):
    x = ws.cell(r, c)
    x.value = value
    if isinstance(value, str) and value[:1] in "=+-@" and not value.startswith("=COUNTIF") and \
            not value.startswith("=SUM"):
        x.data_type = "s"                 # text from the chapter is never a formula
    x.font = Font(name="Arial", size=10, bold=bold, color=colour)
    x.fill = PatternFill("solid", fgColor=fill)
    x.alignment = Alignment(wrap_text=wrap, vertical="center", horizontal=horizontal)
    x.border = BORDER
    return x


def _head(ws, title, columns, widths):
    ws.append([title])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columns))
    ws["A1"].font = Font(name="Arial", size=14, bold=True, color="FFFFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor=NAVY)
    ws["A1"].alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 26
    for c, (name, w) in enumerate(zip(columns, widths), 1):
        x = ws.cell(2, c, name)
        x.font = Font(name="Arial", size=10, bold=True, color="FFFFFFFF")
        x.fill = PatternFill("solid", fgColor=BLUE)
        x.alignment = Alignment(vertical="center")
        ws.column_dimensions[x.column_letter].width = w
    ws.freeze_panes = "A3"


def _lines(text, width):
    return sum(max(1, -(-len(p) // max(int(width * 1.02), 1))) for p in (text or " ").split("\n"))


def _tab(wb, t, findings):
    ws = wb.create_sheet(t["tab"])
    _head(ws, t["title"], COLUMNS, WIDTHS)
    r = 3
    for f in findings:
        before, after = clean(f.text("before")), clean(f.text("after"))
        _cell(ws, r, 1, f.item, "FFF2F2F2", bold=True)
        _cell(ws, r, 2, f.what)
        _cell(ws, r, 3, rich(f.before, "FF9C0006"), "FFFDE9E7", "FF9C0006")
        _cell(ws, r, 4, rich(f.after, "FF006100"), "FFE6F4EA", "FF006100")
        _cell(ws, r, 5, None)
        fill, colour = STATUS_FILL[f.status]
        _cell(ws, r, 6, f.status, fill, colour, bold=True, horizontal="center")
        _cell(ws, r, 7, f.para, horizontal="center")
        png = picture(f.track, format_note(f))
        img = XlImage(io.BytesIO(png))
        h = round(img.height / SCALE)
        img.width, img.height = PIC_W, h
        img.anchor = OneCellAnchor(_from=AnchorMarker(col=4, row=r - 1, colOff=pixels_to_EMU(5), rowOff=pixels_to_EMU(4)),
                                   ext=XDRPositiveSize2D(pixels_to_EMU(PIC_W), pixels_to_EMU(h)))
        ws.add_image(img)
        text_h = 13.5 * max(_lines(f.what, 38), _lines(before, 30), _lines(after, 30), _lines(f.item, 20))
        ws.row_dimensions[r].height = min(409, max(text_h + 6, (h + 14) * 0.75))
        r += 1
    if not findings:
        _cell(ws, 3, 1, "No findings in this chapter.", wrap=False)
    else:
        _status_list(ws, "F", len(findings))
    _print(ws)


def _status_list(ws, col, n):
    """The Status cells offer only the four statuses, so the team can change one without mistyping it."""
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=False, showErrorMessage=True,
                        errorTitle="Status", error="Choose " + ", ".join(STATUSES[:-1]) + " or " + STATUSES[-1] + ".")
    ws.add_data_validation(dv)
    dv.add(f"{col}3:{col}{n + 2}")


def _print(ws):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:2"


ALL = "All findings"


def _summary(ws, info, tabs):
    cols = ["Tab", *STATUSES, "Total"]
    _head(ws, f"Copyediting validation: {info.get('document', '')}", cols, [34, 15, 15, 15, 15, 12])
    r = 3
    first = r
    for c, st in enumerate(STATUSES, 2):            # each status heading in its own colour
        fill, colour = STATUS_FILL[st]
        _cell(ws, 2, c, st, fill, colour, bold=True, horizontal="center")
    for t in tabs:
        _cell(ws, r, 1, t["tab"], "FFF2F2F2", bold=True)
        for c, st in enumerate(STATUSES, 2):
            _cell(ws, r, c, f"=COUNTIFS('{ALL}'!$B:$B,$A{r},'{ALL}'!$F:$F,{ws.cell(2, c).column_letter}$2)", horizontal="center")
        _cell(ws, r, 6, f"=SUM(B{r}:E{r})", horizontal="center", bold=True)
        r += 1
    _cell(ws, r, 1, "Total", "FFD9E2F3", bold=True)
    for c in range(2, 7):
        L = ws.cell(2, c).column_letter
        _cell(ws, r, c, f"=SUM({L}{first}:{L}{r - 1})", "FFD9E2F3", bold=True, horizontal="center")
    r += 2

    def block(title, rows):
        nonlocal r
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
        x = ws.cell(r, 1, title)
        x.font = Font(name="Arial", size=10, bold=True, color="FFFFFFFF")
        x.fill = PatternFill("solid", fgColor=BLUE)
        r += 1
        for a, b in rows:
            _cell(ws, r, 1, a, "FFF2F2F2", bold=True)
            for c in range(2, 7):
                _cell(ws, r, c, b if c == 2 else None)
            ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
            ws.row_dimensions[r].height = max(15, 13.5 * _lines(str(b), 58) + 3)
            r += 1
        r += 1

    block("About this report", [(k, v) for k, v in info.get("about", [])])
    block("What the statuses mean", [
        (CORRECT, "Fixed correctly: the edit gives the result the rule asks for, or the needed query was raised."),
        (MISSED, "Not fixed: the error is still in the edited text. Before shows the text as it stands, After the "
                 "correction."),
        (WRONG, "Changed, but wrongly: the place was edited and still breaks the rule, or the edit introduced the error."),
        (REVIEW, "Waiting for a decision: an author query that may be needed, an edit no style rule covers, or a case "
                 "Margo is not sure about. Change it to another status once checked.")])
    for k in range(r - 5, r - 1):                   # colour the status names like the Status column
        st = ws.cell(k, 1).value
        if st in STATUS_FILL:
            fill, colour = STATUS_FILL[st]
            _cell(ws, k, 1, st, fill, colour, bold=True)
    by_hand = [f"{t['tab']}: {row['item']} – {row['what']}" for t in tabs for row in t["rows"]
               if not row.get("rules") and not row.get("see") and not row.get("extra") and row["what"]]
    if by_hand:
        block("Rules Margo cannot check (check by hand)",
              [(x.split(": ", 1)[0], x.split(": ", 1)[1]) for x in by_hand])
    _print(ws)


def write_report(path, findings, tabs, info):
    """tabs: the rulebook's tabs; info: {"document": name, "about": [(label, text), …]}. Never overwrites a file."""
    if os.path.exists(path):
        raise FileExistsError(path)
    findings = [f for f in findings if f.include]
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    _summary(summary, info, tabs)
    for t in tabs:
        _tab(wb, t, [f for f in findings if f.tab == t["tab"]])
    ws = wb.create_sheet(ALL)
    _head(ws, "All findings", ["No.", "Tab", "Item", "Paragraph", "Rule", "Status", "Before", "After", "Note"],
          [7, 18, 24, 11, 16, 16, 44, 44, 60])
    for r, f in enumerate(findings, 3):
        fill, colour = STATUS_FILL[f.status]
        _cell(ws, r, 1, r - 2, horizontal="center")
        _cell(ws, r, 2, f.tab)
        _cell(ws, r, 3, f.item)
        _cell(ws, r, 4, f.para, horizontal="center")
        _cell(ws, r, 5, f.rule or "–")
        _cell(ws, r, 6, f.status, fill, colour, bold=True, horizontal="center")
        _cell(ws, r, 7, rich(f.before, "FF000000"))
        _cell(ws, r, 8, rich(f.after, "FF000000"))
        _cell(ws, r, 9, clean(". ".join(x for x in (f.reason, f.note) if x)))
        ws.row_dimensions[r].height = min(409, 13.5 * max(_lines(f.text("before"), 44), _lines(f.text("after"), 44),
                                                          _lines(f.reason + f.note, 58)) + 4)
    if findings:
        ws.auto_filter.ref = f"A2:I{len(findings) + 2}"
        _status_list(ws, "F", len(findings))
    _print(ws)
    wb.calculation.fullCalcOnLoad = True
    tmp = path + ".tmp"
    wb.save(tmp)
    os.rename(tmp, path)                  # fails rather than overwriting
    return path


def free_name(folder, stem):
    name, k = os.path.join(folder, stem + ".xlsx"), 2
    while os.path.exists(name):
        name, k = os.path.join(folder, f"{stem} ({k}).xlsx"), k + 1
    return name

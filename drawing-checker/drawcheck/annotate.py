"""Find conversions on each page and draw the mark-up.

Everything is added as PDF *annotations* (a separate layer on top). The page
content itself, i.e. the drawing, is not touched. In Acrobat / Bluebeam /
Foxit you can hide or delete all mark-up from the comments list; each item is
authored "Drawing Checker".
"""

from __future__ import annotations

import pymupdf

from .units import Conversion, find_conversions, sheet_says_inches
from .welds import CHECK_COLOUR, TYPE_GROUPS, Weld, type_group

AUTHOR = "Drawing Checker"
FONT = "helv"

CONV_COLOUR = (0.70, 0.0, 0.55)      # converted value
ASSUMED_COLOUR = (0.80, 0.42, 0.0)   # converted, but had no unit mark
NOMINAL_COLOUR = (0.40, 0.40, 0.40)  # trade size, not converted
WHITE = (1, 1, 1)


def _lines(page: pymupdf.Page):
    """Yield (text, char_rects, direction) per text line, in the page's displayed (rotated) coordinates."""
    rot = page.rotation_matrix
    turn = pymupdf.Matrix(rot.a, rot.b, rot.c, rot.d, 0, 0)  # rotation only, for direction vectors
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
    for block in raw.get("blocks", []):
        for line in block.get("lines", []):
            chars, rects = [], []
            for span in line.get("spans", []):
                for ch in span.get("chars", []):
                    chars.append(ch["c"])
                    rects.append(pymupdf.Rect(ch["bbox"]) * rot)
            if chars:
                d = pymupdf.Point(line.get("dir", (1.0, 0.0))) * turn
                yield "".join(chars), rects, (d.x, d.y)


def find_page_conversions(doc: pymupdf.Document) -> tuple[list[Conversion], bool]:
    full = "\n".join(doc[i].get_text() for i in range(doc.page_count))
    inches = sheet_says_inches(full)
    found: list[Conversion] = []
    for pno in range(doc.page_count):
        for text, rects, direction in _lines(doc[pno]):
            for c in find_conversions(text, sheet_in_inches=inches):
                r = pymupdf.Rect()
                for cr in rects[c.start:c.end]:
                    if not cr.is_empty:
                        r |= cr
                if r.is_empty:
                    continue
                c.page = pno
                c.rect = tuple(r)
                c.direction = direction
                found.append(c)
    return found, inches


def has_text_layer(doc: pymupdf.Document) -> bool:
    return any(doc[i].get_text().strip() for i in range(doc.page_count))


class _Placer:
    """Keeps labels on one page from sitting on top of each other."""

    def __init__(self):
        self.used: dict[int, list[pymupdf.Rect]] = {}

    def place(self, pno: int, candidates: list[pymupdf.Rect]) -> pymupdf.Rect:
        used = self.used.setdefault(pno, [])
        for r in candidates:
            if not any(r.intersects(u) for u in used):
                used.append(r)
                return r
        used.append(candidates[0])
        return candidates[0]


def _label(page: pymupdf.Page, placer: _Placer, anchor: pymupdf.Rect, text: str, colour, direction,
           fill=WHITE, text_colour=None, size: float | None = None, title: str = AUTHOR) -> None:
    """Add a small text label next to anchor. anchor and direction are in displayed page coordinates."""
    vertical = abs(direction[1]) > abs(direction[0])
    h = anchor.width if vertical else anchor.height
    fs = size or max(4.0, min(10.0, h * 0.7))
    w = pymupdf.get_text_length(text, FONT, fs) * 1.08 + fs * 1.2
    lh = fs * 1.35
    gap = fs * 0.15
    if not vertical:
        rot = 0
        cands = [pymupdf.Rect(anchor.x0, anchor.y0 - gap - lh * (k + 1), anchor.x0 + w, anchor.y0 - gap - lh * k)
                 for k in range(3)]
        cands += [pymupdf.Rect(anchor.x0, anchor.y1 + gap + lh * k, anchor.x0 + w, anchor.y1 + gap + lh * (k + 1))
                  for k in range(2)]
    elif direction[1] < 0:  # text reads bottom-to-top
        rot = 90
        cands = [pymupdf.Rect(anchor.x0 - gap - lh * (k + 1), anchor.y1 - w, anchor.x0 - gap - lh * k, anchor.y1)
                 for k in range(3)]
    else:                   # text reads top-to-bottom
        rot = 270
        cands = [pymupdf.Rect(anchor.x1 + gap + lh * k, anchor.y0, anchor.x1 + gap + lh * (k + 1), anchor.y0 + w)
                 for k in range(3)]
    pr = page.rect
    fixed = []
    for r in cands:  # keep it on the page
        dx = max(0, pr.x0 - r.x0) - max(0, r.x1 - pr.x1)
        dy = max(0, pr.y0 - r.y0) - max(0, r.y1 - pr.y1)
        fixed.append(r + (dx, dy, dx, dy))
    r = placer.place(page.number, fixed)
    # annotations are stored in unrotated page space; the text turns with the page
    a = page.add_freetext_annot(r * page.derotation_matrix, text, fontsize=fs, fontname=FONT,
                                text_color=text_colour or colour, fill_color=fill,
                                rotate=(rot + page.rotation) % 360, align=0)
    a.set_info(title=title)
    a.set_opacity(0.92)
    a.update()


def mark_conversions(doc: pymupdf.Document, conversions: list[Conversion], placer: _Placer | None = None) -> None:
    placer = placer or _Placer()
    for c in conversions:
        page = doc[c.page]
        r = pymupdf.Rect(c.rect)
        if c.nominal:
            colour, text = NOMINAL_COLOUR, "nominal"
        elif c.assumed:
            colour, text = ASSUMED_COLOUR, c.metric + " ?"
        else:
            colour, text = CONV_COLOUR, c.metric
        box = page.add_rect_annot((r + (-0.6, -0.4, 0.6, 0.4)) * page.derotation_matrix)
        box.set_colors(stroke=colour)
        box.set_border(width=0.5)
        box.set_info(title=AUTHOR, content=f"{c.original} = {c.metric}. {c.note}".strip())
        box.update()
        _label(page, placer, r, text, colour, c.direction)


def weld_colour(w: Weld):
    return CHECK_COLOUR if w.needs_check else TYPE_GROUPS[type_group(w.data.get("weld_type", ""))][1]


def weld_summary(w: Weld) -> str:
    d = w.data
    parts = [d.get("description", "").strip()]
    if w.size_metric:
        parts.append(f"Size: {d.get('size_as_written')} in = {w.size_metric}")
    if w.length_metric:
        parts.append(f"Length/pitch: {d.get('length_pitch_as_written')} in = {w.length_metric}")
    if d.get("process_tail"):
        parts.append(f"Process/tail: {d['process_tail']}")
    if d.get("ndt"):
        parts.append(f"NDT: {d['ndt']}")
    if d.get("concerns"):
        parts.append(f"CHECK: {d['concerns']}")
    parts.append(f"AI reading, confidence {d.get('confidence', '?')}. Must be checked by a qualified person.")
    return "\n".join(p for p in parts if p)


def mark_welds(doc: pymupdf.Document, welds: list[Weld], placer: _Placer | None = None) -> None:
    placer = placer or _Placer()
    for w in welds:
        page = doc[w.page]
        r = pymupdf.Rect(w.rect)  # displayed coordinates
        colour = weld_colour(w)
        box = page.add_rect_annot((r + (-2, -2, 2, 2)) * page.derotation_matrix)
        box.set_colors(stroke=colour)
        box.set_border(width=1.4, dashes=[3, 2] if w.needs_check else None)
        box.set_info(title=f"{AUTHOR}: Weld {w.number}", content=weld_summary(w))
        box.update()
        tag = f"W{w.number}" + (" CHECK" if w.needs_check else "") + (" FIELD" if w.data.get("field_weld") else "")
        _label(page, placer, r + (-2, -2, 2, 2), tag, colour, (1.0, 0.0), fill=colour, text_colour=WHITE, size=7,
               title=f"{AUTHOR}: Weld {w.number}")

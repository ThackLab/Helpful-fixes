"""Build the summary report PDF (a separate file; the drawing is not touched)."""

from __future__ import annotations

import html
from collections import Counter
from datetime import datetime
from pathlib import Path

import pymupdf

from .annotate import ASSUMED_COLOUR, CONV_COLOUR, NOMINAL_COLOUR, weld_colour
from .integrity import IntegrityReport
from .units import Conversion
from .welds import CHECK_COLOUR, TYPE_GROUPS, Weld

CSS = """
* { font-family: sans-serif; }
body { font-size: 9pt; color: #222; }
h1 { font-size: 16pt; margin: 0 0 4pt 0; }
h2 { font-size: 12pt; margin: 12pt 0 4pt 0; border-bottom: 1px solid #999; }
p { margin: 2pt 0; }
table { border-collapse: collapse; width: 100%; }
th { background: #333; color: #fff; text-align: left; padding: 3pt; font-size: 8pt; }
td { border-bottom: 1px solid #ccc; padding: 3pt; vertical-align: top; font-size: 8pt; }
.ok { color: #0a7a2a; font-weight: bold; }
.bad { color: #c00000; font-weight: bold; }
.warn { background: #fff3cd; padding: 4pt; border: 1px solid #e0b000; }
.chip { color: #fff; font-weight: bold; padding: 1pt 3pt; }
"""


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(c * 255) for c in rgb)


def _e(s) -> str:
    return html.escape(str(s or ""))


def build_report(path: Path, source_name: str, conversions: list[Conversion], welds: list[Weld] | None,
                 integrity: IntegrityReport, warnings: list[str], settings: dict) -> Path:
    h = [f"<h1>Drawing check: {_e(source_name)}</h1>",
         f"<p>Made {datetime.now():%d %b %Y %H:%M}. Settings: {_e(', '.join(f'{k}: {v}' for k, v in settings.items()))}</p>"]

    h.append('<p class="warn"><b>Read this first.</b> Unit conversions are plain maths and exact. '
             "Weld explanations are an AI reading of the symbols: useful as a guide, but they must be checked "
             "against the drawing by a qualified person before anything is cut or welded. The drawing itself "
             "is the authority.</p>")

    # integrity
    h.append("<h2>Drawing unchanged?</h2>")
    h.append(f'<p class="{"ok" if integrity.ok else "bad"}">'
             + ("VERIFIED: the drawing is exactly as received. Only a mark-up layer was added."
                if integrity.ok else "NOT VERIFIED: see problems below. Use the original file.") + "</p>")
    for line in integrity.lines():
        h.append(f"<p>{_e(line)}</p>")

    for wmsg in warnings:
        h.append(f'<p class="warn">{_e(wmsg)}</p>')

    # welds summary
    if welds is not None:
        h.append("<h2>Weld summary</h2>")
        if not welds:
            h.append("<p>No weld symbols found.</p>")
        else:
            types = Counter(w.data.get("weld_type", "unclear").replace("_", " ") for w in welds)
            field = sum(1 for w in welds if w.data.get("field_weld"))
            check = sum(1 for w in welds if w.needs_check)
            procs = Counter(w.data["process_tail"] for w in welds if w.data.get("process_tail"))
            ndt = Counter(w.data["ndt"] for w in welds if w.data.get("ndt"))
            h.append(f"<p><b>{len(welds)}</b> weld symbols: " + ", ".join(f"{n} {t}" for t, n in types.most_common()) + "</p>")
            h.append(f"<p><b>{field}</b> field welds. <b>{sum(1 for w in welds if w.data.get('all_around'))}</b> all-around.</p>")
            h.append(f"<p>Processes in tails: {_e(', '.join(f'{p} ({n})' for p, n in procs.most_common()) or 'none shown')}</p>")
            h.append(f"<p>NDT callouts: {_e(', '.join(f'{p} ({n})' for p, n in ndt.most_common()) or 'none shown')}</p>")
            h.append(f'<p class="{"bad" if check else "ok"}">{check} need checking (marked red, dashed box).</p>')

            legend = " ".join(f'<span class="chip" style="background:{_hex(c)}">{_e(name)}</span>'
                              for name, c in TYPE_GROUPS.values())
            legend += f' <span class="chip" style="background:{_hex(CHECK_COLOUR)}">Check this one</span>'
            h.append(f"<p>Colours: {legend}</p>")

            h.append("<table><tr><th>#</th><th>Pg</th><th>Type / side</th><th>Size</th><th>Length / pitch</th>"
                     "<th>Process / NDT</th><th>What it means</th><th>Check</th></tr>")
            for w in welds:
                d = w.data
                tags = []
                if d.get("all_around"):
                    tags.append("all around")
                if d.get("field_weld"):
                    tags.append("FIELD")
                if d.get("staggered"):
                    tags.append("staggered")
                size = _e(d.get("size_as_written")) + (f"<br/>= {_e(w.size_metric)}" if w.size_metric else "")
                length = _e(d.get("length_pitch_as_written")) + (f"<br/>= {_e(w.length_metric)}" if w.length_metric else "")
                proc = " / ".join(x for x in (d.get("process_tail"), d.get("ndt")) if x)
                check_txt = d.get("concerns") or ""
                check_txt = (f"[{d.get('confidence')}] " + check_txt).strip()
                h.append(
                    f'<tr><td><span class="chip" style="background:{_hex(weld_colour(w))}">W{w.number}</span></td>'
                    f"<td>{w.page + 1}</td>"
                    f"<td>{_e(d.get('weld_type', '').replace('_', ' '))}<br/>{_e(d.get('side', '').replace('_', ' '))}"
                    f"{'<br/>' + _e(', '.join(tags)) if tags else ''}</td>"
                    f"<td>{size}</td><td>{length}</td><td>{_e(proc)}</td>"
                    f"<td>{_e(d.get('description'))}</td><td>{_e(check_txt)}</td></tr>")
            h.append("</table>")

    # conversions
    h.append("<h2>Unit conversions</h2>")
    real = [c for c in conversions if not c.nominal]
    nominal = [c for c in conversions if c.nominal]
    h.append(f"<p>{len(real)} values converted, {len(nominal)} trade sizes labelled (not converted). "
             f'Colours: <span class="chip" style="background:{_hex(CONV_COLOUR)}">converted</span> '
             f'<span class="chip" style="background:{_hex(ASSUMED_COLOUR)}">no unit mark, assumed inches</span> '
             f'<span class="chip" style="background:{_hex(NOMINAL_COLOUR)}">trade size</span></p>')
    h.append("<p>1 inch = 25.4 mm exactly. Values are not rounded to standard sizes. "
             "Values under 1 mm are shown to 3 decimals, others to 2.</p>")
    if conversions:
        h.append("<table><tr><th>Pg</th><th>On drawing</th><th>Metric</th><th>Note</th></tr>")
        for c in conversions:
            h.append(f"<tr><td>{c.page + 1}</td><td>{_e(c.original)}</td><td>{_e(c.metric)}</td><td>{_e(c.note)}</td></tr>")
        h.append("</table>")

    story = pymupdf.Story(html="".join(h), user_css=CSS)
    writer = pymupdf.DocumentWriter(str(path))
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return path

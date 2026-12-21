"""Run a full check: convert to PDF if needed, find conversions, read welds, mark up, verify, report."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from . import annotate
from .integrity import IntegrityReport, sha256, verify
from .report import build_report
from .to_pdf import convert_to_pdf
from .units import Conversion
from .welds import Weld, WeldReader


@dataclass
class Options:
    read_welds: bool = True
    standard: str = "auto"      # auto | aws | iso
    detail: str = "trade"       # trade | explain
    convert_units: bool = True
    dpi: int = 200
    api_key: str | None = None


@dataclass
class Result:
    source_pdf: Path
    marked_pdf: Path
    report_pdf: Path
    converted_from: Path | None
    conversions: list[Conversion]
    welds: list[Weld] | None
    integrity: IntegrityReport
    warnings: list[str] = field(default_factory=list)


def process(src: str | Path, out_dir: str | Path | None = None, options: Options | None = None,
            progress=None, weld_client=None) -> Result:
    opts = options or Options()
    src = Path(src)
    out_dir = Path(out_dir) if out_dir else src.parent / "checked"
    out_dir.mkdir(parents=True, exist_ok=True)
    say = progress or (lambda msg: None)
    warnings: list[str] = []

    converted_from = None
    if src.suffix.lower() != ".pdf":
        say(f"Converting {src.name} to PDF")
        pdf = convert_to_pdf(src, out_dir)
        converted_from = src
        warnings.append(f"This drawing was converted to PDF from {src.suffix} ({pdf.name}). "
                        "Compare the PDF against the source before relying on it.")
    else:
        pdf = src

    hash_before = sha256(pdf)
    marked = out_dir / f"{pdf.stem} - CHECKED.pdf"
    report = out_dir / f"{pdf.stem} - REPORT.pdf"

    # Work on a byte-for-byte copy: the original is opened read-only and never saved.
    shutil.copyfile(pdf, marked)
    doc = pymupdf.open(marked)
    if doc.needs_pass:
        doc.close()
        marked.unlink(missing_ok=True)
        raise ValueError("This PDF is password protected. Open it, remove the password (or ask the sender), and try again.")

    try:
        if not annotate.has_text_layer(doc):
            warnings.append("This PDF has no text layer (it looks like a scan or photo), so dimensions could not be "
                            "read for conversion. Ask for a PDF exported from CAD if you can. Weld symbols can still be read.")

        welds = None
        if opts.read_welds:
            say("Reading weld symbols with AI (this can take a few minutes)")
            reader = WeldReader(standard=opts.standard, detail=opts.detail, dpi=opts.dpi,
                                api_key=opts.api_key, client=weld_client)
            welds = reader.read(doc, progress=lambda d, t: say(f"Reading weld symbols: part {d} of {t}"))
            warnings += reader.problems

        conversions: list[Conversion] = []
        if opts.convert_units:
            say("Finding imperial measurements")
            conversions, inches_note = annotate.find_page_conversions(doc)
            if welds:
                # bare numbers inside a weld symbol are weld sizes; the weld note already gives them in mm
                conversions = [c for c in conversions if not (c.assumed and _inside_weld(c, welds))]
            if inches_note and any(c.assumed for c in conversions):
                warnings.append("The sheet says dimensions are in inches, so bare numbers with a decimal point or fraction "
                                "were also converted (marked with '?'). Check those are dimensions.")

        placer = annotate._Placer()
        if welds:
            annotate.mark_welds(doc, welds, placer)
        annotate.mark_conversions(doc, conversions, placer)

        say("Saving mark-up")
        incremental = bool(doc.can_save_incrementally())
        if incremental:
            doc.saveIncr()
            doc.close()
        else:
            tmp = marked.with_suffix(".tmp.pdf")
            doc.save(tmp, garbage=0, deflate=False)
            doc.close()
            tmp.replace(marked)

    except BaseException:
        if not doc.is_closed:
            doc.close()
        marked.unlink(missing_ok=True)
        raise

    say("Checking the drawing is unchanged")
    integ = verify(pdf, marked, hash_before, incremental)

    say("Writing report")
    settings = {"weld symbols": opts.standard.upper() if opts.read_welds else "off", "notes": opts.detail,
                "units": "on" if opts.convert_units else "off"}
    build_report(report, src.name, conversions, welds, integ, warnings, settings)
    return Result(pdf, marked, report, converted_from, conversions, welds, integ, warnings)


def _inside_weld(c: Conversion, welds: list[Weld]) -> bool:
    r = pymupdf.Rect(c.rect)
    mid = (r.tl + r.br) / 2
    return any(w.page == c.page and mid in pymupdf.Rect(w.rect) for w in welds)

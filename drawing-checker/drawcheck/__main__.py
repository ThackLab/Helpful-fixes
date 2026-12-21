"""Run with:  python -m drawcheck            (opens the app in your browser)
          python -m drawcheck FILE ...   (checks files from the command line)"""

from __future__ import annotations

import argparse
import sys

from .pipeline import Options, process
from .to_pdf import ConversionError, convert_to_pdf


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="drawcheck", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="drawings to check (PDF, or images / Office files to convert first)")
    ap.add_argument("--out", help="folder for results (default: a 'checked' folder next to each drawing)")
    ap.add_argument("--no-welds", action="store_true", help="skip weld symbol reading (no AI, nothing sent anywhere)")
    ap.add_argument("--no-units", action="store_true", help="skip unit conversion")
    ap.add_argument("--standard", choices=["auto", "aws", "iso"], default="auto", help="weld symbol standard")
    ap.add_argument("--explain", action="store_true", help="write weld notes for apprentices")
    ap.add_argument("--dpi", type=int, default=200, help="detail for weld reading (default 200)")
    ap.add_argument("--convert-only", action="store_true", help="just convert the files to PDF")
    ap.add_argument("--no-browser", action="store_true", help="start the app without opening a browser")
    a = ap.parse_args(argv)

    if not a.files:
        from .webapp import serve
        serve(open_browser=not a.no_browser)
        return 0

    failed = 0
    for f in a.files:
        try:
            if a.convert_only:
                print(f"{f} -> {convert_to_pdf(f, a.out)}")
                continue
            opts = Options(read_welds=not a.no_welds, convert_units=not a.no_units, standard=a.standard,
                           detail="explain" if a.explain else "trade", dpi=a.dpi)
            r = process(f, a.out, opts, progress=lambda m: print("  " + m))
            print("\n".join("  " + line for line in r.integrity.lines()))
            for w in r.warnings:
                print("  Note: " + w)
            print(f"  Marked-up drawing: {r.marked_pdf}\n  Report: {r.report_pdf}")
            if not r.integrity.ok:
                failed += 1
        except (ConversionError, ValueError, OSError) as e:
            print(f"{f}: {e}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

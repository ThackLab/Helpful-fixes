"""Turn other file types into PDF so they can be checked.

- Images (PNG, JPG, TIFF incl. multi-page, BMP, GIF, WEBP): embedded at full
  resolution, no re-compression, page sized from the image's DPI.
- SVG, XPS, EPUB, TXT: converted with PyMuPDF.
- Word / Excel / PowerPoint / RTF / ODF: converted with LibreOffice, if installed.

The source file is only ever read, never changed.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".jxr", ".pnm", ".pgm", ".ppm"}
PYMUPDF_DOC_EXT = {".svg", ".xps", ".oxps", ".epub", ".txt", ".cbz", ".fb2"}
OFFICE_EXT = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf", ".odt", ".ods", ".odp", ".odg", ".vsd", ".vsdx"}
CAD_EXT = {".dwg", ".dxf", ".dwf", ".step", ".stp", ".iges", ".igs", ".sldprt", ".sldasm", ".slddrw", ".ipt", ".idw"}

SUPPORTED = IMAGE_EXT | PYMUPDF_DOC_EXT | OFFICE_EXT | {".pdf"}


class ConversionError(Exception):
    pass


def find_libreoffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for p in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ):
        if Path(p).exists():
            return p
    return None


def _image_to_pdf(src: Path, dst: Path) -> None:
    img = pymupdf.open(src)  # multi-page TIFFs open as several pages
    # convert_to_pdf embeds the original pixels and sizes pages from the image DPI
    out = pymupdf.open("pdf", img.convert_to_pdf())
    img.close()
    out.set_metadata({"title": src.stem, "creator": f"Drawing Checker (converted from {src.suffix})"})
    out.save(dst, deflate=True)
    out.close()


def _pymupdf_doc_to_pdf(src: Path, dst: Path) -> None:
    doc = pymupdf.open(src)
    pdf = pymupdf.open("pdf", doc.convert_to_pdf())
    pdf.save(dst, deflate=True)
    pdf.close()
    doc.close()


def _office_to_pdf(src: Path, dst: Path) -> None:
    soffice = find_libreoffice()
    if not soffice:
        raise ConversionError(
            f"{src.suffix} files need LibreOffice (free) to convert. Install it from "
            "libreoffice.org, or save the file as PDF from the program that made it."
        )
    with tempfile.TemporaryDirectory() as tmp:
        # A private profile dir stops clashes with an already-open LibreOffice window.
        profile = Path(tmp, "profile").as_uri()
        cmd = [soffice, f"-env:UserInstallation={profile}", "--headless", "--convert-to", "pdf",
               "--outdir", tmp, str(src)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        made = Path(tmp, src.stem + ".pdf")
        if r.returncode != 0 or not made.exists():
            raise ConversionError(f"LibreOffice could not convert {src.name}: {r.stderr.strip() or r.stdout.strip()}")
        shutil.move(str(made), dst)


def convert_to_pdf(src: str | Path, out_dir: str | Path | None = None) -> Path:
    """Convert src to PDF. Returns the PDF path (src itself if it is already a PDF)."""
    src = Path(src)
    ext = src.suffix.lower()
    if ext == ".pdf":
        return src
    out_dir = Path(out_dir) if out_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / (src.stem + ".pdf")
    if dst.exists() and dst.resolve() == src.resolve():
        raise ConversionError("Output would overwrite the source file.")
    n = 1
    while dst.exists():
        dst = out_dir / f"{src.stem} ({n}).pdf"
        n += 1

    if ext in IMAGE_EXT:
        _image_to_pdf(src, dst)
    elif ext in PYMUPDF_DOC_EXT:
        _pymupdf_doc_to_pdf(src, dst)
    elif ext in OFFICE_EXT:
        _office_to_pdf(src, dst)
    elif ext in CAD_EXT:
        raise ConversionError(
            f"{ext} is a CAD file. Converting CAD to PDF accurately needs the CAD program itself "
            "(or a free viewer such as Autodesk DWG TrueView / eDrawings): use Print or Export to PDF there. "
            "That keeps the text as real text, which this app needs to convert dimensions exactly."
        )
    else:
        raise ConversionError(f"Don't know how to convert {ext} files.")
    return dst

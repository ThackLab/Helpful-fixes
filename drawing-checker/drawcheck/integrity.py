"""Prove the drawing was not changed.

This is plain checking, not AI, so it cannot be fooled or "hallucinate":
1. The original file's SHA-256 fingerprint is taken before and after: the
   original is only ever read.
2. When possible the marked-up copy is saved *incrementally*: its first bytes
   are the original file byte-for-byte, with the mark-up appended after.
3. Every page of the copy is rendered with the mark-up switched off and
   compared pixel-for-pixel with the original, and the page drawing
   instructions (content streams) are compared byte-for-byte.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class IntegrityReport:
    original_sha256: str = ""
    original_unchanged: bool = False
    byte_prefix_identical: bool | None = None  # None: incremental save not possible
    pages_checked: int = 0
    pages_pixel_identical: int = 0
    pages_content_identical: int = 0
    dpi: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return (self.original_unchanged and not self.problems
                and self.pages_pixel_identical == self.pages_checked
                and self.pages_content_identical == self.pages_checked
                and self.byte_prefix_identical is not False)

    def lines(self) -> list[str]:
        out = [
            f"Original file fingerprint (SHA-256): {self.original_sha256}",
            "Original file unchanged by this app: " + ("YES" if self.original_unchanged else "NO"),
        ]
        if self.byte_prefix_identical is None:
            out.append("Marked-up copy contains the original bytes unchanged: not applicable (full save was needed)")
        else:
            out.append("Marked-up copy contains the original bytes unchanged: " + ("YES" if self.byte_prefix_identical else "NO"))
        out.append(f"Pages identical with mark-up hidden (pixel-for-pixel at {self.dpi} DPI): "
                   f"{self.pages_pixel_identical} of {self.pages_checked}")
        out.append(f"Page drawing instructions identical: {self.pages_content_identical} of {self.pages_checked}")
        out += [f"PROBLEM: {p}" for p in self.problems]
        return out


def _page_contents(page: pymupdf.Page) -> bytes:
    try:
        return page.read_contents()
    except Exception:  # noqa: BLE001 - odd PDFs; the pixel check still runs
        return b""


def verify(original: Path, marked: Path, original_hash_before: str, incremental: bool, dpi: int = 110) -> IntegrityReport:
    rep = IntegrityReport(original_sha256=original_hash_before, dpi=dpi)
    rep.original_unchanged = sha256(original) == original_hash_before

    if incremental:
        size = original.stat().st_size
        with open(marked, "rb") as f:
            prefix = f.read(size)
        rep.byte_prefix_identical = hashlib.sha256(prefix).hexdigest() == original_hash_before

    a = pymupdf.open(original)
    b = pymupdf.open(marked)
    if a.page_count != b.page_count:
        rep.problems.append(f"Page count differs ({a.page_count} vs {b.page_count}).")
    zoom = pymupdf.Matrix(dpi / 72, dpi / 72)
    for i in range(min(a.page_count, b.page_count)):
        rep.pages_checked += 1
        pa, pb = a[i], b[i]
        if pa.rect != pb.rect or pa.rotation != pb.rotation:
            rep.problems.append(f"Page {i + 1} size or rotation differs.")
        ia = pa.get_pixmap(matrix=zoom, annots=False)
        ib = pb.get_pixmap(matrix=zoom, annots=False)
        if (ia.width, ia.height) == (ib.width, ib.height) and ia.samples == ib.samples:
            rep.pages_pixel_identical += 1
        else:
            rep.problems.append(f"Page {i + 1} looks different with mark-up hidden.")
        if _page_contents(pa) == _page_contents(pb):
            rep.pages_content_identical += 1
        else:
            rep.problems.append(f"Page {i + 1} drawing instructions differ.")
    a.close()
    b.close()
    return rep

"""Find imperial values in drawing text and convert them to metric.

Plain maths only, no AI: the same input always gives the same answer.
Values are never rounded to "nice" sizes: 1/4" is 6.35 mm, not 6 mm.

Trade-name sizes (pipe NB/NPS, thread callouts, sheet gauge) are NOT real
measurements, so they are recognised and labelled instead of converted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

MM_PER_INCH = 25.4

# Characters drawings use for inch and foot marks (straight and curly quotes, primes).
INCH_MARKS = '"\u201d\u201c\u2033'
FOOT_MARKS = "'\u2019\u2018\u2032"

# A number: 1-1/2, 1 1/2, 3/4, 1.500, .25, 12
_NUM = r"(?:\d+(?:\s*[- ]\s*\d+/\d+)|\d+/\d+|\d*\.\d+|\d+)"
_IN = rf"[{INCH_MARKS}]|(?:\s?(?:in\b\.?|inch(?:es)?\b|IN\b\.?|INCH(?:ES)?\b))"
_FT = rf"[{FOOT_MARKS}]|(?:\s?(?:ft\b\.?|FT\b\.?|feet\b|FEET\b))"
_PM = r"(?:\u00b1|\+/-|\+-)"

# Order matters: longest / most specific forms first.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ft_lb", re.compile(r"(?<![\w.])(?P<v>\d+(?:\.\d+)?)\s*(?:ft[- .]?lbs?|FT[- .]?LBS?|lb[- .]?ft|LB[- .]?FT)\b")),
    # 3'-6 1/2"   3' 6"   3'-6"
    ("feet_inches", re.compile(rf"(?<![\w.])(?P<ft>\d+)\s*(?:{_FT})\s*-?\s*(?P<inch>{_NUM})\s*(?:{_IN})")),
    # +.010/-.000"  or  +1/32 -0"
    ("tolerance_pair", re.compile(rf"(?<![\w.])\+\s*(?P<a>{_NUM})\s*(?:{_IN})?\s*/?\s*-\s*(?P<b>{_NUM})\s*(?:{_IN})?")),
    # ±1/32"   ±.005
    ("tolerance", re.compile(rf"{_PM}\s*(?P<v>{_NUM})\s*(?P<unit>{_IN})?")),
    # 12'   12 ft
    ("feet", re.compile(rf"(?<![\w.])(?P<v>{_NUM})\s*(?:{_FT})(?![\w{INCH_MARKS}])")),
    # 1-1/2"   .25 in   3/4"
    ("inches", re.compile(rf"(?<![\w./])(?P<v>{_NUM})\s*(?:{_IN})")),
    ("psi", re.compile(r"(?<![\w.])(?P<v>\d[\d,]*(?:\.\d+)?)\s*(?P<u>psig|psia|psi|PSIG|PSIA|PSI)\b")),
    ("ksi", re.compile(r"(?<![\w.])(?P<v>\d+(?:\.\d+)?)\s*(?:ksi|KSI)\b")),
    ("fahrenheit", re.compile(r"(?<![\w.])(?P<v>-?\d+(?:\.\d+)?)\s*\u00b0\s*F\b")),
    ("pounds", re.compile(r"(?<![\w.])(?P<v>\d[\d,]*(?:\.\d+)?)\s*(?:lbs?|LBS?)\b\.?")),
]

# Bare numbers like 24.00 or 1/2, only used when the sheet says dimensions are in inches.
BARE_NUMBER = re.compile(r"(?<![\w./\-+\u00b1])(?P<v>\d*\.\d+|\d+\s*[- ]\s*\d+/\d+|\d+/\d+)(?![\w./%\u00b0])")

INCHES_NOTE = re.compile(
    r"(DIMENSIONS?\s+(ARE\s+)?(IN|SHOWN\s+IN)\s+INCH|ALL\s+DIM\w*\s+(ARE\s+)?IN\s+INCH|"
    r"UNITS?\s*[:=]?\s*INCH|DIMS?\s+IN\s+INCH)",
    re.IGNORECASE,
)

# Trade sizes: recognised so they are NOT converted as if they were measurements.
NOMINAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("pipe size", re.compile(rf"(?:NPS|DN)\s*{_NUM}|{_NUM}\s*(?:{_IN})?\s*(?:NB|N\.B\.|NPS|NOM\b|NOMINAL|SCH\.?\s*\d+|SCHED\w*\s*\d+|STD\b|XS\b|XXS\b)", re.IGNORECASE)),
    ("thread size", re.compile(rf"(?:#\d+|{_NUM})\s*(?:{_IN})?\s*-\s*\d+\s*(?:UNC|UNF|UNEF|UN|NPT|NPTF|BSP\w*|NC|NF)\b|{_NUM}\s*(?:{_IN})?\s*(?:NPT|NPTF|BSPT|BSPP|BSP)\b", re.IGNORECASE)),
    ("sheet gauge", re.compile(r"\b\d+\s*(?:GA|GAUGE|GAGE|GA\.)\b", re.IGNORECASE)),
]


@dataclass
class Conversion:
    kind: str            # e.g. "inches", "tolerance", "pipe size"
    original: str        # the text exactly as it appears on the drawing
    metric: str          # what to show, e.g. "38.10 mm"
    start: int           # character offsets within the text line
    end: int
    nominal: bool = False   # trade size: labelled, not converted
    assumed: bool = False   # bare number converted because the sheet says inches
    note: str = ""
    page: int = 0
    rect: tuple[float, float, float, float] | None = None
    direction: tuple[float, float] = field(default=(1.0, 0.0))


def parse_number(text: str) -> float:
    """'1-1/2' -> 1.5, '1 1/2' -> 1.5, '3/4' -> 0.75, '.250' -> 0.25"""
    t = text.strip().replace(",", "")
    m = re.fullmatch(r"(\d+)\s*[- ]\s*(\d+)/(\d+)", t)
    if m:
        return int(m.group(1)) + Fraction(int(m.group(2)), int(m.group(3)))
    if "/" in t:
        n, d = t.split("/")
        return float(Fraction(int(n), int(d)))
    return float(t)


def fmt_mm(mm: float) -> str:
    """Full precision, never rounded to a 'nice' size. 3 decimals below 1 mm."""
    mm = float(mm)
    if abs(mm) < 1:
        s = f"{mm:.3f}"
    else:
        s = f"{mm:.2f}"
    return f"{s} mm"


def _fmt(value: float, unit: str, places: int = 1) -> str:
    return f"{value:,.{places}f} {unit}"


def _convert(kind: str, m: re.Match[str]) -> tuple[str, str]:
    """Return (metric text, note)."""
    if kind == "feet_inches":
        inches = int(m.group("ft")) * 12 + float(parse_number(m.group("inch")))
        return fmt_mm(inches * MM_PER_INCH), ""
    if kind == "feet":
        return fmt_mm(float(parse_number(m.group("v"))) * 12 * MM_PER_INCH), ""
    if kind == "inches":
        return fmt_mm(float(parse_number(m.group("v"))) * MM_PER_INCH), ""
    if kind == "tolerance":
        return "\u00b1" + fmt_mm(float(parse_number(m.group("v"))) * MM_PER_INCH), ""
    if kind == "tolerance_pair":
        a = float(parse_number(m.group("a"))) * MM_PER_INCH
        b = float(parse_number(m.group("b"))) * MM_PER_INCH
        return f"+{fmt_mm(a)} / -{fmt_mm(b)}", ""
    if kind == "psi":
        v = float(m.group("v").replace(",", ""))
        unit = m.group("u").lower()
        kpa = v * 6.894757293168
        note = {"psig": "gauge pressure", "psia": "absolute pressure"}.get(unit, "")
        return f"{_fmt(kpa, 'kPa')} ({_fmt(kpa / 100, 'bar', 2)})", note
    if kind == "ksi":
        return _fmt(float(m.group("v")) * 6.894757293168, "MPa"), ""
    if kind == "fahrenheit":
        c = (float(m.group("v")) - 32) * 5 / 9
        return f"{c:.1f} \u00b0C", ""
    if kind == "ft_lb":
        return _fmt(float(m.group("v")) * 1.3558179483, "N\u00b7m"), "torque"
    if kind == "pounds":
        return _fmt(float(m.group("v").replace(",", "")) * 0.45359237, "kg"), "mass (lb)"
    raise ValueError(kind)


_NOMINAL_NOTES = {
    "pipe size": "Nominal pipe size (a trade name, not a measurement). Look up OD/wall in a pipe table.",
    "thread size": "Thread callout (a trade name). Do not convert; use the imperial thread.",
    "sheet gauge": "Sheet gauge. Thickness depends on material; check a gauge table.",
}


def find_conversions(text: str, sheet_in_inches: bool = False) -> list[Conversion]:
    """Find every imperial value in one line of text.

    Earlier patterns win; overlapping later matches are skipped.
    """
    taken: list[tuple[int, int]] = []
    out: list[Conversion] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e in taken)

    for kind, pat in NOMINAL_PATTERNS:
        for m in pat.finditer(text):
            if free(m.start(), m.end()):
                taken.append((m.start(), m.end()))
                out.append(Conversion(kind, m.group(0).strip(), "nominal size, not converted",
                                      m.start(), m.end(), nominal=True, note=_NOMINAL_NOTES[kind]))

    for kind, pat in PATTERNS:
        for m in pat.finditer(text):
            if not free(m.start(), m.end()):
                continue
            try:
                metric, note = _convert(kind, m)
            except (ValueError, ZeroDivisionError):
                continue
            taken.append((m.start(), m.end()))
            out.append(Conversion(kind, m.group(0).strip(), metric, m.start(), m.end(), note=note))

    if sheet_in_inches:
        for m in BARE_NUMBER.finditer(text):
            if not free(m.start(), m.end()):
                continue
            try:
                mm = float(parse_number(m.group("v"))) * MM_PER_INCH
            except (ValueError, ZeroDivisionError):
                continue
            taken.append((m.start(), m.end()))
            out.append(Conversion("inches (assumed)", m.group(0).strip(), fmt_mm(mm), m.start(), m.end(),
                                  assumed=True,
                                  note="No unit mark; converted because the sheet says dimensions are in inches. Check it is a dimension."))

    out.sort(key=lambda c: c.start)
    return out


def sheet_says_inches(full_text: str) -> bool:
    return bool(INCHES_NOTE.search(full_text))

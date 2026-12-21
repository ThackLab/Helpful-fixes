import pytest

from drawcheck.units import find_conversions, fmt_mm, parse_number, sheet_says_inches


def conv(text, **kw):
    return [(c.kind, c.original, c.metric) for c in find_conversions(text, **kw)]


@pytest.mark.parametrize("text,mm", [
    ('1-1/2"', "38.10 mm"), ('1 1/2"', "38.10 mm"), ('3/4"', "19.05 mm"), ('.250"', "6.35 mm"),
    ('2"', "50.80 mm"), ('1.5 in', "38.10 mm"), ('13/16"', "20.64 mm"), ('1/16"', "1.59 mm"), ('1/64"', "0.397 mm"),
    ("3'-6 1/2\"", "1079.50 mm"), ("12'", "3657.60 mm"), ('3\u20326\u2033', "1066.80 mm"),
])
def test_lengths_exact(text, mm):
    assert conv(text)[0][2] == mm


def test_never_rounds_to_nice_sizes():
    assert fmt_mm(0.25 * 25.4) == "6.35 mm"  # not 6 mm


def test_tolerances():
    assert conv('\u00b11/32"')[0][2] == "\u00b10.794 mm"
    assert conv("\u00b1.005")[0][2] == "\u00b10.127 mm"
    assert conv("+.010/-.000")[0][2] == "+0.254 mm / -0.000 mm"


@pytest.mark.parametrize("text", ['2" NB', "NPS 4", '2" SCH 40', '3/4"-10 UNC', "1/2 NPT", "10 GA", "#10-24 UNC"])
def test_trade_sizes_not_converted(text):
    found = find_conversions(text)
    assert found and found[0].nominal


def test_other_units():
    assert conv("150 PSIG")[0][2] == "1,034.2 kPa (10.34 bar)"
    assert conv("350\u00b0F")[0][2] == "176.7 \u00b0C"
    assert conv("75 FT-LBS")[0][2] == "101.7 N\u00b7m"
    assert conv("1,200 LBS")[0][2] == "544.3 kg"


def test_several_in_one_line():
    assert [c[2] for c in conv('PL 3/4" X 6" X 3\'-0" LG')] == ["19.05 mm", "152.40 mm", "914.40 mm"]


def test_bare_numbers_only_when_sheet_says_inches():
    assert conv("24.00") == []
    assert conv("24.00", sheet_in_inches=True)[0][2] == "609.60 mm"
    assert conv("ITEM 12", sheet_in_inches=True) == []  # whole numbers are left alone
    assert sheet_says_inches("UNLESS OTHERWISE SPECIFIED DIMENSIONS ARE IN INCHES")


def test_metric_left_alone():
    assert conv("PL 10 mm THK, 6 mm FILLET") == []


def test_parse_number():
    assert parse_number("1-1/2") == 1.5 and parse_number("3/4") == 0.75 and parse_number(".25") == 0.25

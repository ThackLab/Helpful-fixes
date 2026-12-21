import json
import types

import pymupdf

from drawcheck.integrity import sha256
from drawcheck.pipeline import Options, process


def _drawing(path, rotation=0):
    doc = pymupdf.open()
    p = doc.new_page(width=1190, height=842)
    p.insert_text((60, 80), 'PL 3/4" X 6"', fontsize=10)
    p.draw_line((560, 460), (680, 460))
    p.insert_text((585, 474), "1/4", fontsize=7)
    p.set_rotation(rotation)
    doc.save(path)


class _FakeClient:
    """Stands in for the AI: reports one fillet weld wherever the text '1/4' is."""

    def __init__(self):
        self.beta = types.SimpleNamespace(messages=self)

    def create(self, **kw):
        text = kw["messages"][0]["content"][1]["text"]
        welds = []
        for line in text.splitlines():
            if line.endswith(" 1/4"):
                x0, y0, x1, y1 = map(int, line.split()[0].split(","))
                welds.append(dict(x0=x0 - 50, y0=y0 - 30, x1=x1 + 200, y1=y1 + 20, partial=False,
                                  convention_seen="AWS_or_AS_single_line", weld_type="fillet", side="arrow_side",
                                  size_as_written="1/4", size_units="inch", length_pitch_as_written="",
                                  staggered=False, all_around=False, field_weld=True, groove_details="",
                                  contour_finish="", process_tail="", ndt="", symbol_text_as_seen="1/4",
                                  description="1/4 fillet", confidence="high", concerns=""))
        return types.SimpleNamespace(stop_reason="end_turn",
                                     content=[types.SimpleNamespace(type="text", text=json.dumps({"welds": welds}))])


def test_drawing_unchanged_and_marked(tmp_path):
    for rot in (0, 90):
        src = tmp_path / f"d{rot}.pdf"
        _drawing(src, rot)
        before = sha256(src)
        r = process(src, tmp_path / f"out{rot}", Options(), weld_client=_FakeClient())
        assert sha256(src) == before
        assert r.integrity.ok, r.integrity.lines()
        assert r.integrity.byte_prefix_identical
        assert [c.metric for c in r.conversions if not c.nominal] == ["19.05 mm", "152.40 mm"]
        assert len(r.welds) == 1 and r.welds[0].size_metric == "6.35 mm"
        assert r.report_pdf.exists()
        assert len(list(pymupdf.open(r.marked_pdf)[0].annots())) > 0


def test_no_ai_mode(tmp_path):
    src = tmp_path / "d.pdf"
    _drawing(src)
    r = process(src, tmp_path / "out", Options(read_welds=False))
    assert r.welds is None and r.integrity.ok

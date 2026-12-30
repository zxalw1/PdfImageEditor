# -*- coding: utf-8 -*-
"""추가한 텍스트 객체: 이동·크기조절·수정 후 PDF 에 진짜 글자로 들어가는지"""
import pytest

from app.core import overlay as ov, page_deco, pdf_ops, text_edit
from app.core.utils import fitz, korean_font

needs_korean = pytest.mark.skipif(korean_font() is None, reason="한글 글꼴 없음")


def _word_rect(page, word):
    """화면(회전 후) 좌표에서 단어 위치"""
    return page.search_for(word)[0] * page.rotation_matrix


def test_add_move_edit(sample_pdf):
    doc = fitz.open(sample_pdf)
    x = doc[0].xref
    layer = ov.ObjectLayer()
    o = layer.add_text(x, (100, 300), "moved text", 20, (1, 0, 0))
    w = o.frect().width
    layer.move(o.id, 50, 80, bounds=doc[0].rect)
    assert o.rect[:2] == (150, 380) and o.frect().width == pytest.approx(w)
    assert o.aspect == pytest.approx(w / o.frect().height) and o.resizable
    layer.set_text(o.id, text="moved text\nsecond")
    assert o.frect().height == pytest.approx(ov.text_metrics()[1] * 40)
    layer.flatten(doc)
    assert len(layer) == 0
    assert "moved text" in doc[0].get_text() and "second" in doc[0].get_text()
    spans = [s for b in doc[0].get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]
    s = next(s for s in spans if s["text"].startswith("moved"))
    assert s["size"] == pytest.approx(20) and s["color"] == 0xFF0000


@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_position_on_rotated_page(rot):
    doc = fitz.open()
    page = doc.new_page(width=400, height=600)
    page.set_rotation(rot)
    layer = ov.ObjectLayer()
    o = layer.add_text(page.xref, (60, 120), "Hello", 24)
    r = o.frect()
    layer.flatten(doc)
    got = _word_rect(doc[0], "Hello")
    assert got.x0 == pytest.approx(r.x0, abs=1.5) and got.x1 == pytest.approx(r.x1, abs=1.5)
    assert r.y0 - 2 <= got.y0 and got.y1 <= r.y1 + 2 and got.width > got.height     # 바로 선 글자


@pytest.mark.parametrize("handle,fixed", [("br", (0, 1)), ("tl", (2, 3)), ("tr", (0, 3)), ("bl", (2, 1))])
def test_resize_scales_font(handle, fixed):
    layer = ov.ObjectLayer()
    o = layer.add_text(1, (100, 100), "크기 test", 10)
    r = o.frect()
    k = 2.0
    x0 = r.x1 - r.width * k if "l" in handle else r.x0
    y0 = r.y1 - r.height * k if "t" in handle else r.y0
    layer.fit_text(o.id, (x0, y0, x0 + r.width * k, y0 + r.height * k))
    assert o.size == pytest.approx(20)
    for i in fixed:                                      # 반대쪽 모서리는 그대로
        assert o.rect[i] == pytest.approx(tuple(r)[i], abs=0.1)


def test_size_limits():
    layer = ov.ObjectLayer()
    o = layer.add_text(1, (0, 0), "a", 10)
    layer.set_text(o.id, size=9999)
    assert o.size == ov.FONT_MAX
    layer.set_text(o.id, size=0.1)
    assert o.size == ov.FONT_MIN


@needs_korean
@pytest.mark.parametrize("how", ["object", "insert", "deco", "edit"])
def test_new_letters_after_reopen(how):
    """저장(서브셋) → 다시 열기 → 처음 쓰는 글자 추가: 글자가 빠지면 안 됨"""
    def put(doc, text):
        page = doc[0]
        if how == "object":
            layer = ov.ObjectLayer()
            layer.add_text(page.xref, (50, 200), text, 14)
            layer.flatten(doc)
        elif how == "insert":
            pdf_ops.insert_text(page, (50, 200), text, 14, (0, 0, 0), korean_font())
        elif how == "deco":
            page_deco.place_text(page, text, "top", "left", 14, (0, 0, 0), 40)
        else:
            u = text_edit.text_units(page, text_edit.LINE)[0]
            text_edit.replace_unit(doc, page, u, text, korean_font())
    doc = fitz.open()
    pdf_ops.insert_text(doc.new_page(), (50, 100), "가나다", 14, (0, 0, 0), korean_font())
    if how != "insert":
        put(doc, "라마바")
    doc = pdf_ops.doc_from_bytes(pdf_ops.doc_to_bytes(doc))
    put(doc, "하늘호수")
    doc = pdf_ops.doc_from_bytes(pdf_ops.doc_to_bytes(doc))
    assert "하늘호수" in doc[0].get_text()

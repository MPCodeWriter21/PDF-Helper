from pathlib import Path

import pytest
from PIL import Image
from pypdfium2 import PdfDocument

from pdf_helper import watermark_pdf
from pdf_helper.utils import parse_position


def _texts(doc_path: Path) -> list[str]:
    reader = PdfDocument(str(doc_path))
    try:
        return [
            reader.get_page(i).get_textpage().get_text_bounded()
            for i in range(len(reader))
        ]
    finally:
        reader.close()


def test_watermark_text_selectable(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "CONFIDENTIAL")
    assert count == 5
    texts = _texts(out)
    assert all("CONFIDENTIAL" in t for t in texts)


def test_watermark_text_pages_subset(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "DRAFT", pages=[1, 3])
    assert count == 2
    texts = _texts(out)
    assert "DRAFT" in texts[0]
    assert "DRAFT" not in texts[1]
    assert "DRAFT" in texts[2]


def test_watermark_image_overlay(test_pdf: Path, tmp_path: Path) -> None:
    logo = tmp_path / "logo.png"
    Image.new("RGBA", (200, 80), (255, 0, 0, 255)).save(logo)
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(
        test_pdf,
        out,
        watermark_image=logo,
        position="bottom-right",
        image_scale=0.5,
    )
    assert count == 5
    reader = PdfDocument(str(out))
    try:
        assert len(reader) == 5
        assert any(obj.type == 3 for obj in reader.get_page(0).get_objects())
    finally:
        reader.close()


def test_watermark_requires_exactly_one_source(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    with pytest.raises(ValueError, match="exactly one"):
        watermark_pdf(test_pdf, out)
    with pytest.raises(ValueError, match="exactly one"):
        watermark_pdf(test_pdf, out, "A", watermark_image="b.png")


def test_watermark_validates_options(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    with pytest.raises(ValueError, match="Opacity"):
        watermark_pdf(test_pdf, out, "A", opacity=1.5)
    with pytest.raises(ValueError, match="position"):
        watermark_pdf(test_pdf, out, "A", position="nowhere")
    with pytest.raises(ValueError, match=">= 1"):
        watermark_pdf(test_pdf, out, "A", pages=[0])
    with pytest.raises(ValueError, match="does not exist"):
        watermark_pdf(test_pdf, out, "A", pages=[99])


def test_watermark_centered(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    watermark_pdf(
        test_pdf,
        out,
        "CENTER",
        position="center",
        font_size=72,
        opacity=1.0,
        rotation=45,
    )
    reader = PdfDocument(str(out))
    try:
        page = reader.get_page(0)
        page_w, page_h = page.get_size()
        pixels = page.render(scale=1).to_pil().convert("L")
        gray = pixels.load()
        xs, ys = [], []
        for yy in range(0, pixels.size[1], 2):
            for xx in range(0, pixels.size[0], 2):
                if gray[xx, yy] < 128:
                    xs.append(xx)
                    ys.append(yy)
        assert xs, "watermark should render visible pixels"
        # Rendered rows run top-down; convert back to PDF coordinates.
        center_x = sum(xs) / len(xs)
        center_y = page_h - sum(ys) / len(ys)
        assert abs(center_x - page_w / 2) < 8
        assert abs(center_y - page_h / 2) < 8
    finally:
        reader.close()


def test_parse_position_single_and_pair() -> None:
    assert parse_position("center", 100, 100, 20, 20) == (40.0, 40.0)
    assert parse_position("top", 100, 100, 20, 20) == (40.0, 0.0)
    assert parse_position("bottom-right", 100, 100, 20, 20) == (80.0, 80.0)
    assert parse_position("50% 50%", 100, 100, 20, 20) == (40.0, 40.0)
    assert parse_position("10 20", 100, 100, 20, 20) == (10.0, 20.0)
    with pytest.raises(ValueError, match="Invalid"):
        parse_position("nowhere", 100, 100, 20, 20)
    with pytest.raises(ValueError, match="out of range"):
        parse_position("150% 50%", 100, 100, 20, 20)

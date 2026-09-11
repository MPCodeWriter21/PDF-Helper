from pathlib import Path

import pytest
from PIL import Image
from pypdfium2 import PdfDocument

from pdf_helper import watermark_pdf, clear_watermark_pdf, replace_watermark_pdf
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


def _system_font() -> Path:
    from pdf_helper import _installed_font_dirs

    for directory in _installed_font_dirs():
        for suffix in (".ttf", ".otf"):
            found = sorted(directory.rglob(f"*{suffix}"))
            if found:
                return found[0]
    pytest.skip("no system font available")


def test_watermark_custom_font_file(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(
        test_pdf, out, "Custom Type", font=_system_font(), opacity=1.0, rotation=0
    )
    assert count == 5
    texts = _texts(out)
    assert all("Custom Type" in t for t in texts)


def test_watermark_installed_font_name(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    import pdf_helper

    font_file = _system_font()
    fake_dir = tmp_path / "fonts"
    fake_dir.mkdir()
    shutil.copy(font_file, fake_dir / "Testface.ttf")
    monkeypatch.setattr(pdf_helper, "_installed_font_dirs", lambda: [fake_dir])
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(
        test_pdf, out, "Named Face", font="Testface", opacity=1.0, rotation=0
    )
    assert count == 5
    assert "Named Face" in _texts(out)[0]


def test_watermark_unknown_font(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    with pytest.raises(ValueError, match="not found"):
        watermark_pdf(test_pdf, out, "X", font="No Such Font XYZ")


def test_watermark_unsupported_font_format(test_pdf: Path, tmp_path: Path) -> None:
    fake = tmp_path / "font.png"
    fake.write_bytes(b"not a font")
    out = tmp_path / "wm.pdf"
    with pytest.raises(ValueError, match="Unsupported font format"):
        watermark_pdf(test_pdf, out, "X", font=fake)


def _fake_font_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    import pdf_helper

    fake_dir = tmp_path / "fonts"
    (fake_dir / "nested").mkdir(parents=True)
    (fake_dir / "Testface.ttf").write_bytes(b"fake font")
    (fake_dir / "nested" / "Other.otf").write_bytes(b"fake font")
    (fake_dir / "notes.txt").write_text("not a font")
    monkeypatch.setattr(pdf_helper, "_installed_font_dirs", lambda: [fake_dir])
    monkeypatch.setattr(pdf_helper, "_windows_font_name_map", dict)
    return fake_dir


def test_list_fonts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pdf_helper import list_fonts

    fake_dir = _fake_font_dir(tmp_path, monkeypatch)
    assert list_fonts() == [
        ("Other", str(fake_dir / "nested" / "Other.otf")),
        ("Testface", str(fake_dir / "Testface.ttf")),
    ]


def test_list_fonts_query(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pdf_helper import list_fonts

    _fake_font_dir(tmp_path, monkeypatch)
    assert [name for name, _ in list_fonts("test")] == ["Testface"]
    assert [name for name, _ in list_fonts("OTHER")] == ["Other"]
    assert list_fonts("no such font") == []


def _text_fixture(tmp_path: Path) -> Path:
    """PDF with real (unmarked) text content for filter tests."""
    import ctypes

    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    path = tmp_path / "text.pdf"
    doc = pdfium.PdfDocument.new()
    page = doc.new_page(612, 792)
    for index, line in enumerate(["keep this line", "remove TARGETWORD here"]):
        raw = pdfium_c.FPDFPageObj_NewTextObj(doc, b"Helvetica", 12.0)
        enc = (line + "\x00").encode("utf-16-le")
        pdfium_c.FPDFText_SetText(
            raw, ctypes.cast(enc, ctypes.POINTER(ctypes.c_ushort))
        )
        pdfium_c.FPDFPageObj_SetMatrix(
            raw, pdfium.PdfMatrix().translate(72, 700 - index * 20)
        )
        obj = pdfium.PdfObject(raw, page=None, pdf=doc)
        page.insert_obj(obj)
    page.gen_content()
    doc.save(str(path))
    page.close()
    doc.close()
    return path


def test_clear_watermark_round_trip(test_pdf: Path, tmp_path: Path) -> None:
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, "STAMPME")
    out = tmp_path / "cleared.pdf"
    assert clear_watermark_pdf(marked, out) == 5
    texts = _texts(out)
    assert all("STAMPME" not in text for text in texts)
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    reader.close()


def test_clear_watermark_preserves_content(tmp_path: Path) -> None:
    from pdf_helper import extract_text

    src = _text_fixture(tmp_path)
    marked = tmp_path / "marked.pdf"
    watermark_pdf(src, marked, "STAMPME")
    before = extract_text(marked)
    out = tmp_path / "cleared.pdf"
    clear_watermark_pdf(marked, out)
    after = extract_text(out)
    assert "STAMPME" not in after
    assert "keep this line" in after
    for line in before.splitlines():
        if "STAMPME" not in line and line.strip():
            assert line.strip() in after


def test_clear_watermark_text_filter(tmp_path: Path) -> None:
    src = _text_fixture(tmp_path)
    out = tmp_path / "cleared.pdf"
    assert clear_watermark_pdf(src, out, text="TARGETWORD") == 1
    texts = _texts(out)
    assert all("TARGETWORD" not in text for text in texts)
    assert any("keep this line" in text for text in texts)


def test_replace_watermark(test_pdf: Path, tmp_path: Path) -> None:
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, "OLDMARK")
    out = tmp_path / "replaced.pdf"
    count = replace_watermark_pdf(marked, out, "NEWMARK", remove_text="OLDMARK")
    assert count == 5
    texts = _texts(out)
    assert all("NEWMARK" in text for text in texts)
    assert all("OLDMARK" not in text for text in texts)


def test_clear_watermark_image(test_pdf: Path, tmp_path: Path) -> None:
    logo = tmp_path / "logo.png"
    Image.new("RGBA", (200, 80), (255, 0, 0, 255)).save(logo)
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, watermark_image=logo)
    assert clear_watermark_pdf(marked, tmp_path / "cleared.pdf") == 5

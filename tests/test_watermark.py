from pathlib import Path

import pytest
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
    pytest.importorskip("PIL.Image")
    from PIL import Image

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
    pytest.importorskip("PIL")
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
    assert parse_position("10-20", 100, 100, 20, 20) == (10.0, 20.0)
    with pytest.raises(ValueError, match="Invalid"):
        parse_position("nowhere", 100, 100, 20, 20)
    with pytest.raises(ValueError, match="out of range"):
        parse_position("150% 50%", 100, 100, 20, 20)


def test_parse_position_negative_counts_from_end() -> None:
    assert parse_position("0 -5%", 595, 842, 100, 20) == (0.0, (842 - 20) * 0.95)
    assert parse_position("-10 0", 100, 100, 20, 20) == (70.0, 0.0)
    assert parse_position("0 -10", 100, 100, 20, 20) == (0.0, 70.0)
    assert parse_position("-5%", 100, 100, 20, 20) == (76.0, 76.0)
    assert parse_position("-10", 100, 100, 20, 20) == (70.0, 70.0)
    assert parse_position("-100%", 100, 100, 20, 20) == (0.0, 0.0)
    assert parse_position("100% -100%", 100, 100, 20, 20) == (80.0, 0.0)
    with pytest.raises(ValueError, match="out of range"):
        parse_position("-150% 50%", 100, 100, 20, 20)


def test_watermark_negative_position(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "EDGE", position="0 -5%", rotation=0)
    assert count == 5
    assert all("EDGE" in text for text in _texts(out))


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
    pytest.importorskip("PIL.Image")
    from PIL import Image

    logo = tmp_path / "logo.png"
    Image.new("RGBA", (200, 80), (255, 0, 0, 255)).save(logo)
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, watermark_image=logo)
    assert clear_watermark_pdf(marked, tmp_path / "cleared.pdf") == 5


def test_shape_watermark_text() -> None:
    import arabic_reshaper
    from bidi.algorithm import get_display

    from pdf_helper import _shape_watermark_text

    assert _shape_watermark_text("Hello") == "Hello"
    assert _shape_watermark_text("") == ""
    assert _shape_watermark_text("سلام") == get_display(arabic_reshaper.reshape("سلام"))
    assert _shape_watermark_text("Hello سلام 123") == get_display(
        arabic_reshaper.reshape("Hello سلام 123")
    )
    assert _shape_watermark_text("שלום") == get_display(arabic_reshaper.reshape("שלום"))


def test_default_font_prefers_arial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pdf_helper

    fake_dir = tmp_path / "fonts"
    fake_dir.mkdir()
    (fake_dir / "tahoma.ttf").write_bytes(b"fake font")
    (fake_dir / "arial.ttf").write_bytes(b"fake font")
    monkeypatch.setattr(pdf_helper, "_installed_font_dirs", lambda: [fake_dir])
    monkeypatch.setattr(pdf_helper, "_windows_font_name_map", dict)
    assert pdf_helper._default_font() == fake_dir / "arial.ttf"


def test_default_font_none_when_nothing_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pdf_helper

    fake_dir = tmp_path / "fonts"
    fake_dir.mkdir()
    monkeypatch.setattr(pdf_helper, "_installed_font_dirs", lambda: [fake_dir])
    monkeypatch.setattr(pdf_helper, "_windows_font_name_map", dict)
    assert pdf_helper._default_font() is None


def test_watermark_uses_default_font(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    import pdf_helper

    font_file = _system_font()
    fake_dir = tmp_path / "fonts"
    fake_dir.mkdir()
    shutil.copy(font_file, fake_dir / "arial.ttf")
    monkeypatch.setattr(pdf_helper, "_installed_font_dirs", lambda: [fake_dir])
    monkeypatch.setattr(pdf_helper, "_windows_font_name_map", dict)
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "Default Face", opacity=1.0, rotation=0)
    assert count == 5
    assert "Default Face" in _texts(out)[0]


def _arabic_font_or_skip(tmp_path: Path) -> str | Path:
    """An installed font rendering Persian, or skip the RTL round-trip."""
    import pypdfium2 as pdfium

    from pdf_helper import list_fonts, extract_text, _default_font

    base = tmp_path / "rtl_base.pdf"
    doc = pdfium.PdfDocument.new()
    doc.new_page(595, 842)
    doc.save(base)
    doc.close()
    candidates: list[str | Path] = []
    default = _default_font()
    if default is not None:
        candidates.append(default)
    keywords = (
        "arab",
        "vazir",
        "amiri",
        "naskh",
        "nastaliq",
        "arial",
        "tahoma",
        "segoe",
    )
    seen = {str(c) for c in candidates}
    for name, path in list_fonts():
        lowered = f"{name} {path}".lower()
        if path not in seen and any(key in lowered for key in keywords):
            candidates.append(path)
            seen.add(path)
    for candidate in candidates[:10]:
        out = tmp_path / "rtl_probe.pdf"
        try:
            watermark_pdf(base, out, "سلام", font=candidate, opacity=1.0)
        except ValueError:
            continue
        if "سلام" in extract_text(out):
            return candidate
    pytest.skip("no installed font renders Persian")


def test_watermark_rtl_roundtrip(test_pdf: Path, tmp_path: Path) -> None:
    font = _arabic_font_or_skip(tmp_path)
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "سلام", font=font, opacity=1.0)
    assert count == 5
    assert all("سلام" in text for text in _texts(out))


def test_clear_watermark_rtl_filter(test_pdf: Path, tmp_path: Path) -> None:
    font = _arabic_font_or_skip(tmp_path)
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, "سلام", font=font)
    out = tmp_path / "cleared.pdf"
    assert clear_watermark_pdf(marked, out, text="سلام") == 5


def test_watermark_text_color_resolution() -> None:
    from log21.helper_types import Color

    from pdf_helper import _watermark_text_color

    assert _watermark_text_color(None) == (0, 0, 0)
    assert _watermark_text_color("red") == (255, 0, 0)
    assert _watermark_text_color("#0f0") == (0, 255, 0)
    assert _watermark_text_color("0000ff") == (0, 0, 255)
    assert _watermark_text_color("255,0,0") == (255, 0, 0)
    assert _watermark_text_color(Color("blue")) == (0, 0, 255)
    with pytest.raises(ValueError, match="Invalid color"):
        _watermark_text_color("puce")


def test_watermark_text_color_roundtrip(test_pdf: Path, tmp_path: Path) -> None:
    from log21.helper_types import Color

    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "RED", color="red", opacity=1.0)
    assert count == 5
    assert all("RED" in text for text in _texts(out))
    out2 = tmp_path / "wm2.pdf"
    count = watermark_pdf(test_pdf, out2, "BLUE", color=Color("blue"), opacity=1.0)
    assert count == 5
    assert all("BLUE" in text for text in _texts(out2))


def test_watermark_invalid_color_rejected(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    with pytest.raises(ValueError, match="Invalid color"):
        watermark_pdf(test_pdf, out, "X", color="puce")


def test_replace_watermark_color(test_pdf: Path, tmp_path: Path) -> None:
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, "OLDMARK")
    out = tmp_path / "replaced.pdf"
    count = replace_watermark_pdf(marked, out, "NEWMARK", color="#00ff00")
    assert count == 5
    assert all("NEWMARK" in text for text in _texts(out))


def test_parse_font_size_points_and_percent() -> None:
    from pdf_helper import _parse_font_size, _watermark_percent_extent

    assert _parse_font_size(36) == (36.0, False)
    assert _parse_font_size(36.5) == (36.5, False)
    assert _parse_font_size("50%") == (0.5, True)
    assert _parse_font_size("12.5 %") == (0.125, True)
    assert _parse_font_size("48") == (48.0, False)
    assert _watermark_percent_extent(595, 842, 0) == 595.0
    assert _watermark_percent_extent(595, 842, 90) == 842.0
    assert _watermark_percent_extent(595, 842, 180) == pytest.approx(595.0)


@pytest.mark.parametrize("bad", ["0%", "-5%", "0", "-3", "abc", "10px", ""])
def test_parse_font_size_invalid(bad: str) -> None:
    from pdf_helper import _parse_font_size

    with pytest.raises(ValueError):
        _parse_font_size(bad)


def _watermark_box(path: Path) -> tuple[float, float]:
    import ctypes

    import pypdfium2.raw as pdfium_c

    reader = PdfDocument(str(path))
    try:
        page = reader.get_page(0)
        try:
            (obj,) = list(page.get_objects())
            left, bottom, right, top = (ctypes.c_float() for _ in range(4))
            assert pdfium_c.FPDFPageObj_GetBounds(obj, left, bottom, right, top)
            return right.value - left.value, top.value - bottom.value
        finally:
            page.close()
    finally:
        reader.close()


def test_watermark_relative_font_size_half_page_width(
    tmp_path: Path,
) -> None:
    doc = PdfDocument.new()
    doc.new_page(595, 842)
    src = tmp_path / "src.pdf"
    doc.save(str(src))
    doc.close()
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(src, out, "DRAFT", font_size="50%", rotation=0)
    assert count == 1
    width, _ = _watermark_box(out)
    assert width == pytest.approx(595 * 0.5, rel=0.02)


def test_watermark_relative_font_size(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "wm.pdf"
    count = watermark_pdf(test_pdf, out, "RELATIVE", font_size="50%", rotation=0)
    assert count == 5
    assert all("RELATIVE" in text for text in _texts(out))


def test_watermark_relative_font_size_scales_with_page(
    tmp_path: Path,
) -> None:
    small = tmp_path / "small.pdf"
    big = tmp_path / "big.pdf"
    for path, width, height in ((small, 595, 842), (big, 1190, 1684)):
        doc = PdfDocument.new()
        doc.new_page(width, height)
        doc.save(str(path))
        doc.close()

    small_out = tmp_path / "small_wm.pdf"
    big_out = tmp_path / "big_wm.pdf"
    watermark_pdf(small, small_out, "X", font_size="50%", rotation=0)
    watermark_pdf(big, big_out, "X", font_size="50%", rotation=0)

    small_width, _ = _watermark_box(small_out)
    big_width, _ = _watermark_box(big_out)
    assert small_width == pytest.approx(595 * 0.5, rel=0.02)
    assert big_width / small_width == pytest.approx(2.0, rel=0.05)


def test_watermark_relative_font_size_vertical(tmp_path: Path) -> None:
    doc = PdfDocument.new()
    doc.new_page(595, 842)
    src = tmp_path / "src.pdf"
    doc.save(str(src))
    doc.close()
    out = tmp_path / "wm.pdf"
    watermark_pdf(src, out, "DRAFT", font_size="50%", rotation=90)
    _, height = _watermark_box(out)
    assert height == pytest.approx(842 * 0.5, rel=0.02)


@pytest.mark.parametrize("bad", ["0%", "nope", -5, 0])
def test_watermark_relative_font_size_invalid(
    test_pdf: Path, tmp_path: Path, bad: object
) -> None:
    out = tmp_path / "wm.pdf"
    with pytest.raises(ValueError):
        watermark_pdf(test_pdf, out, "X", font_size=bad)  # type: ignore[arg-type]


def test_replace_watermark_relative_font_size(test_pdf: Path, tmp_path: Path) -> None:
    marked = tmp_path / "marked.pdf"
    watermark_pdf(test_pdf, marked, "OLDMARK")
    out = tmp_path / "replaced.pdf"
    count = replace_watermark_pdf(marked, out, "NEWMARK", font_size="50%")
    assert count == 5
    assert all("NEWMARK" in text for text in _texts(out))

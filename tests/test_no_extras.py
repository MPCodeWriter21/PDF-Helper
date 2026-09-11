"""Behavior without the optional pikepdf/pillow dependencies.

These tests block the optional imports and also run in CI with the extras uninstalled,
proving pdf-helper works without them.
"""

import sys
from pathlib import Path

import pytest


@pytest.fixture
def no_pikepdf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pikepdf", None)


@pytest.fixture
def no_pillow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "PIL", None)
    monkeypatch.setitem(sys.modules, "PIL.Image", None)


def test_metadata_features_require_extra(
    test_pdf: Path, tmp_path: Path, no_pikepdf: None
) -> None:
    from pdf_helper import get_metadata, set_metadata, clear_metadata

    out = tmp_path / "out.pdf"
    for call in (
        lambda: set_metadata(test_pdf, out, {"title": "T"}),
        lambda: get_metadata(test_pdf),
        lambda: clear_metadata(test_pdf, out),
    ):
        with pytest.raises(ImportError, match=r"pdf-helper\[pikepdf\]"):
            call()


def test_encrypt_features_require_extra(
    test_pdf: Path, tmp_path: Path, no_pikepdf: None
) -> None:
    from pdf_helper import decrypt_pdf, encrypt_pdf

    out = tmp_path / "out.pdf"
    with pytest.raises(ImportError, match=r"pdf-helper\[pikepdf\]"):
        encrypt_pdf(test_pdf, out, "pw")
    with pytest.raises(ImportError, match=r"pdf-helper\[pikepdf\]"):
        decrypt_pdf(test_pdf, out, "pw")


def test_core_works_without_extra(
    test_pdf: Path, tmp_path: Path, no_pikepdf: None
) -> None:
    from pdf_helper import bundle, remove_pages, watermark_pdf

    out = tmp_path / "out.pdf"
    with open(str(out), "wb") as stream:
        assert bundle([test_pdf], stream) == 5
    assert remove_pages(test_pdf, [1], tmp_path / "r.pdf") == 1
    assert watermark_pdf(test_pdf, tmp_path / "w.pdf", "X") == 5


def test_image_features_require_extra(
    test_pdf: Path, tmp_path: Path, no_pillow: None
) -> None:
    from pdf_helper import bundle, image_to_pdf, pdf_to_image, watermark_pdf

    out = tmp_path / "out.pdf"
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"not a real image")
    for call in (
        lambda: image_to_pdf([logo], out),
        lambda: pdf_to_image(test_pdf, tmp_path / "images"),
        lambda: watermark_pdf(test_pdf, out, watermark_image=logo),
    ):
        with pytest.raises(ImportError, match=r"pdf-helper\[pillow\]"):
            call()
    with (
        open(str(out), "wb") as stream,
        pytest.raises(ImportError, match=r"pdf-helper\[pillow\]"),
    ):
        bundle([logo], stream)


def test_core_works_without_either_extra(
    test_pdf: Path, tmp_path: Path, no_pikepdf: None, no_pillow: None
) -> None:
    from pdf_helper import bundle, split_pdf, remove_pages, watermark_pdf

    out = tmp_path / "out.pdf"
    with open(str(out), "wb") as stream:
        assert bundle([test_pdf], stream) == 5
    assert remove_pages(test_pdf, [1], tmp_path / "r.pdf") == 1
    assert watermark_pdf(test_pdf, tmp_path / "w.pdf", "X") == 5
    assert split_pdf(test_pdf, tmp_path, [2]) == 2


def test_cli_reports_missing_extra(
    test_pdf: Path,
    tmp_path: Path,
    no_pikepdf: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pdf_helper import __main__ as cli

    messages: list[str] = []

    def fake_critical(message: str, *args: object) -> None:
        messages.append(str(message % args if args else message))
        raise SystemExit(1)

    monkeypatch.setattr(cli.log21, "critical", fake_critical)
    with pytest.raises(SystemExit):
        cli.edit_metadata_entry_point(test_pdf, tmp_path / "out.pdf", title="T")
    assert any("pdf-helper[pikepdf]" in message for message in messages)


def test_cli_reports_missing_pillow(
    test_pdf: Path,
    tmp_path: Path,
    no_pillow: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pdf_helper import __main__ as cli

    messages: list[str] = []

    def fake_critical(message: str, *args: object) -> None:
        messages.append(str(message % args if args else message))
        raise SystemExit(1)

    monkeypatch.setattr(cli.log21, "critical", fake_critical)
    with pytest.raises(SystemExit):
        cli.pdf_to_image_entry_point(test_pdf, tmp_path / "images")
    assert any("pdf-helper[pillow]" in message for message in messages)

from pathlib import Path
from datetime import datetime, timezone

import pytest

from pdf_helper import get_metadata, set_metadata, clear_metadata


def test_get_metadata_keys(test_pdf: Path) -> None:
    assert set(get_metadata(test_pdf)) == {
        "title",
        "author",
        "subject",
        "keywords",
        "creator",
        "producer",
        "creationdate",
        "moddate",
    }


def test_set_metadata_round_trip(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "meta.pdf"
    count = set_metadata(
        test_pdf,
        out,
        {
            "title": "Tïtle — €",
            "author": "Aüthor",
            "subject": "Subject",
            "keywords": ["alpha", "beta"],
            "creator": "Creator",
            "producer": "Producer",
            "creationdate": datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc),
            "moddate": "2026-09-04 12:00",
        },
    )
    assert count == 5
    got = get_metadata(out)
    assert got["title"] == "Tïtle — €"
    assert got["keywords"] == "alpha, beta"
    assert got["creator"] == "Creator"
    assert got["producer"] == "Producer"
    assert got["creationdate"] == datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
    assert got["moddate"] is not None and got["moddate"].isoformat().startswith(
        "2026-09-04T12:00"
    )


def test_set_metadata_partial_preserves_rest(test_pdf: Path, tmp_path: Path) -> None:
    first = tmp_path / "first.pdf"
    set_metadata(test_pdf, first, {"title": "Kept", "author": "Me"})
    second = tmp_path / "second.pdf"
    set_metadata(first, second, {"subject": "Added"})
    got = get_metadata(second)
    assert got["title"] == "Kept"
    assert got["subject"] == "Added"


def test_set_metadata_rejects_unknown_field(test_pdf: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown metadata field"):
        set_metadata(test_pdf, tmp_path / "out.pdf", {"nope": "x"})


def test_set_metadata_rejects_bad_date(test_pdf: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid date"):
        set_metadata(test_pdf, tmp_path / "out.pdf", {"moddate": "yesterday"})


def test_clear_metadata(test_pdf: Path, tmp_path: Path) -> None:
    src = tmp_path / "src.pdf"
    set_metadata(test_pdf, src, {"title": "T", "author": "A"})
    out = tmp_path / "clear.pdf"
    assert clear_metadata(src, out) == 5
    got = get_metadata(out)
    assert all(value in ("", None) for value in got.values())
    import pikepdf

    with pikepdf.open(out) as pdf:
        assert dict(pdf.docinfo) == {}
        assert {str(k) for k in pdf.Root} == {"/Type", "/Pages"}


def test_default_metadata_applied(test_pdf: Path, tmp_path: Path) -> None:
    from pdf_helper import bundle

    out = tmp_path / "bundled.pdf"
    bundle([test_pdf], out)
    got = get_metadata(out)
    assert got["producer"].startswith("PDF-Helper")
    assert isinstance(got["moddate"], datetime)
    assert isinstance(got["creationdate"], datetime)


def test_default_metadata_preserves_existing_producer(
    test_pdf: Path, tmp_path: Path
) -> None:
    from pdf_helper import bundle

    src = tmp_path / "src.pdf"
    set_metadata(test_pdf, src, {"producer": "Acme"})
    out = tmp_path / "out.pdf"
    bundle([src], out)
    assert get_metadata(out)["producer"] == "Acme"


def test_parse_pdf_date() -> None:
    from pdf_helper import parse_pdf_date

    parsed = parse_pdf_date("D:20260115120000+01'00'")
    assert parsed.isoformat() == "2026-01-15T12:00:00+01:00"
    assert parse_pdf_date("D:20260115").isoformat() == "2026-01-15T00:00:00+00:00"
    with pytest.raises(ValueError):
        parse_pdf_date("not a date")


def test_parse_metadata_date_formats() -> None:
    from pdf_helper import parse_metadata_date

    assert (
        parse_metadata_date("2026-09-04", "moddate")
        .isoformat()
        .startswith("2026-09-04")
    )
    assert (
        parse_metadata_date("2026-09-04 12:30", "moddate")
        .isoformat()
        .startswith("2026-09-04T12:30")
    )
    assert (
        parse_metadata_date("D:20260115120000+01'00'", "moddate").isoformat()
        == "2026-01-15T12:00:00+01:00"
    )
    with pytest.raises(ValueError, match="Invalid date"):
        parse_metadata_date("yesterday", "moddate")


def test_show_metadata_multiple_files(
    test_pdf: Path, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    from pdf_helper.__main__ import show_metadata_entry_point

    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    set_metadata(test_pdf, first, {"title": "First"})
    set_metadata(test_pdf, second, {"title": "Second"})
    show_metadata_entry_point([first, second])
    out = capsys.readouterr().out
    assert f"{first}:\n  title: First" in out
    assert f"{second}:\n  title: Second" in out
    assert "creationdate: 20" in out  # ISO formatted dates


def test_edit_metadata_entry_iso_date(test_pdf: Path, tmp_path: Path) -> None:
    from pdf_helper.__main__ import edit_metadata_entry_point

    out = tmp_path / "out.pdf"
    edit_metadata_entry_point(test_pdf, out, modification_date="2026-09-04", force=True)
    got = get_metadata(out)
    assert got["moddate"] is not None
    assert got["moddate"].isoformat().startswith("2026-09-04")

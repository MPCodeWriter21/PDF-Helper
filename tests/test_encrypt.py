from pathlib import Path

import pytest
from pypdfium2 import PdfDocument, PdfiumError

from pdf_helper import decrypt_pdf, encrypt_pdf, get_metadata


def test_encrypt_decrypt_round_trip(test_pdf: Path, tmp_path: Path) -> None:
    enc = tmp_path / "enc.pdf"
    assert encrypt_pdf(test_pdf, enc, "user-pw", owner_password="owner-pw") == 5
    with pytest.raises(PdfiumError):
        PdfDocument(str(enc))
    dec = tmp_path / "dec.pdf"
    assert decrypt_pdf(enc, dec, "owner-pw") == 5
    reader = PdfDocument(str(dec))
    assert len(reader) == 5
    reader.close()


def test_encrypt_owner_only_opens_freely(test_pdf: Path, tmp_path: Path) -> None:
    enc = tmp_path / "enc.pdf"
    assert encrypt_pdf(test_pdf, enc, "", owner_password="owner-pw") == 5
    reader = PdfDocument(str(enc))
    assert len(reader) == 5
    reader.close()


def test_encrypt_owner_only_disallows_modifying_by_default(
    test_pdf: Path, tmp_path: Path
) -> None:
    import pikepdf

    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "", owner_password="owner-pw")
    with pikepdf.open(enc) as pdf:
        assert pdf.allow.modify_other is False
        assert pdf.allow.extract is True


def test_decrypt_wrong_password(test_pdf: Path, tmp_path: Path) -> None:
    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "right")
    with pytest.raises(ValueError, match="incorrect password"):
        decrypt_pdf(enc, tmp_path / "out.pdf", "wrong")


def test_missing_password_message(test_pdf: Path, tmp_path: Path) -> None:
    from pdf_helper import remove_pages

    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "secret")
    with pytest.raises(ValueError, match="password protected"):
        remove_pages(enc, [1], tmp_path / "out.pdf")
    with pytest.raises(ValueError, match="incorrect password"):
        remove_pages(enc, [1], tmp_path / "out.pdf", "nope")
    with pytest.raises(ValueError, match="password protected"):
        get_metadata(enc)
    with pytest.raises(ValueError, match="incorrect password"):
        get_metadata(enc, "nope")


def test_encrypt_bad_algorithm(test_pdf: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown encryption algorithm"):
        encrypt_pdf(test_pdf, tmp_path / "out.pdf", "p", algorithm="DES")


def test_encrypt_bad_permissions(test_pdf: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown permission"):
        encrypt_pdf(test_pdf, tmp_path / "out.pdf", "p", permissions={"fly": True})


def test_encrypt_permissions_honored(test_pdf: Path, tmp_path: Path) -> None:
    import pikepdf

    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "p", permissions={"printing": False})
    with pikepdf.open(enc, password="p") as pdf:
        assert pdf.allow.print_lowres is False
        assert pdf.allow.print_highres is False
        assert pdf.allow.extract is True


@pytest.mark.parametrize("algorithm", ["AES-256", "AES-128", "RC4"])
def test_encrypt_algorithms(test_pdf: Path, tmp_path: Path, algorithm: str) -> None:
    enc = tmp_path / "enc.pdf"
    assert encrypt_pdf(test_pdf, enc, "p", algorithm=algorithm) == 5
    out = tmp_path / "dec.pdf"
    assert decrypt_pdf(enc, out, "p") == 5


def test_encrypt_preserves_metadata(test_pdf: Path, tmp_path: Path) -> None:
    from pdf_helper import set_metadata

    src = tmp_path / "src.pdf"
    set_metadata(test_pdf, src, {"title": "Secret Report"})
    enc = tmp_path / "enc.pdf"
    encrypt_pdf(src, enc, "p")
    out = tmp_path / "dec.pdf"
    decrypt_pdf(enc, out, "p")
    assert get_metadata(out)["title"] == "Secret Report"


@pytest.mark.parametrize(
    "reader",
    ["get_metadata", "extract_text", "remove_pages", "watermark_text", "bundle"],
)
def test_readers_handle_encrypted_input(
    test_pdf: Path, tmp_path: Path, reader: str
) -> None:
    import pdf_helper

    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "secret")
    out = tmp_path / "out.pdf"
    if reader == "get_metadata":
        assert pdf_helper.get_metadata(enc, "secret")["producer"].startswith(
            "PDF-Helper"
        )
    elif reader == "extract_text":
        pdf_helper.extract_text(enc, password="secret")
    elif reader == "remove_pages":
        assert pdf_helper.remove_pages(enc, [1], out, "secret") == 1
    elif reader == "watermark_text":
        assert pdf_helper.watermark_pdf(enc, out, "X", password="secret") == 5
    elif reader == "bundle":
        with open(str(out), "wb") as stream:
            assert pdf_helper.bundle([enc], stream, "secret") == 5
    with pytest.raises((PdfiumError, ValueError)):
        if reader == "get_metadata":
            pdf_helper.get_metadata(enc)
        elif reader == "extract_text":
            pdf_helper.extract_text(enc)
        elif reader == "remove_pages":
            pdf_helper.remove_pages(enc, [1], out)
        elif reader == "watermark_text":
            pdf_helper.watermark_pdf(enc, out, "X")
        elif reader == "bundle":
            with open(str(out), "wb") as stream:
                pdf_helper.bundle([enc], stream)


def test_cli_password_flag_and_env(test_pdf: Path, tmp_path: Path) -> None:
    from log21 import helper_types

    from pdf_helper.__main__ import decrypt_entry_point, encrypt_entry_point

    enc = tmp_path / "enc.pdf"
    encrypt_entry_point(
        test_pdf, enc, password=helper_types.Secret("cli-pw"), force=True
    )
    out = tmp_path / "dec.pdf"
    decrypt_entry_point(enc, out, password=helper_types.Secret("cli-pw"), force=True)
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    reader.close()


def test_cli_encrypt_owner_only_without_user_password(
    test_pdf: Path, tmp_path: Path
) -> None:
    from log21 import helper_types

    from pdf_helper.__main__ import encrypt_entry_point

    out = tmp_path / "enc.pdf"
    encrypt_entry_point(
        test_pdf,
        out,
        owner_password=helper_types.Secret("owner-pw"),
        force=True,
    )
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    reader.close()


def test_cli_encrypt_requires_some_password(test_pdf: Path, tmp_path: Path) -> None:
    from pdf_helper.__main__ import encrypt_entry_point

    with pytest.raises(SystemExit):
        encrypt_entry_point(test_pdf, tmp_path / "enc.pdf")


def test_cli_encrypted_input_clean_error(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # log21 handlers need a real fileno, so capture the message by patching
    # critical itself; real-terminal output was verified manually (no traceback).
    from pdf_helper import __main__ as cli

    messages: list[str] = []

    def fake_critical(message: str, *args: object) -> None:
        messages.append(str(message % args if args else message))
        raise SystemExit(1)

    monkeypatch.setattr(cli.log21, "critical", fake_critical)
    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "secret")
    with pytest.raises(SystemExit):
        cli.add_watermark_entry_point(enc, tmp_path / "out.pdf", "X")
    assert any("password protected" in message for message in messages)

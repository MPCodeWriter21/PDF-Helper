import pytest

from pdf_helper.utils import parse_pages, normalize_page_numbers


def test_parse_pages_basic() -> None:
    assert parse_pages("1:5,7,9:11") == [1, 2, 3, 4, 5, 7, 9, 10, 11]
    assert parse_pages("3") == [3]
    assert parse_pages("1:3, 5") == [1, 2, 3, 5]


def test_parse_pages_negative() -> None:
    assert parse_pages("-1") == [-1]
    assert parse_pages("1,-1") == [1, -1]
    assert parse_pages("-3,-1") == [-3, -1]


def test_parse_pages_colon_ranges_with_negatives_stay_deferred() -> None:
    assert parse_pages("5:-2") == [(5, -2)]
    assert parse_pages("-5:-1") == [(-5, -1)]
    assert parse_pages("1:3,8") == [1, 2, 3, 8]


def test_parse_pages_zero_rejected() -> None:
    for bad in ["0", "1,0", "0:5", "5:0", "-0"]:
        with pytest.raises(ValueError, match="1-indexed"):
            parse_pages(bad)


def test_parse_pages_invalid() -> None:
    for bad in ["", "abc", "1-2-3", "1-3", "5-", "5:", "-5--2", "1.5", "5:3"]:
        with pytest.raises(ValueError):
            parse_pages(bad)


def test_normalize_page_numbers() -> None:
    assert normalize_page_numbers([1, -1], 5) == [1, 5]
    assert normalize_page_numbers([-3, -1], 5) == [3, 5]
    assert normalize_page_numbers([2, 4], 5) == [2, 4]
    assert normalize_page_numbers([(5, -2)], 10) == [5, 6, 7, 8, 9]
    assert normalize_page_numbers([1, (2, -1)], 5) == [1, 2, 3, 4, 5]
    with pytest.raises(ValueError, match="after end"):
        normalize_page_numbers([(-2, 5)], 10)


def test_remove_pages_negative(test_pdf, tmp_path) -> None:
    from pdf_helper import remove_pages

    out = tmp_path / "out.pdf"
    with open(str(out), "wb") as stream:
        removed = remove_pages(test_pdf, [1, -1], stream)
    assert removed == 2
    from pypdfium2 import PdfDocument

    reader = PdfDocument(str(out))
    assert len(reader) == 3
    reader.close()

    out2 = tmp_path / "out2.pdf"
    with open(str(out2), "wb") as stream:
        removed = remove_pages(test_pdf, [(2, -1)], stream)
    assert removed == 4
    reader = PdfDocument(str(out2))
    assert len(reader) == 1
    reader.close()

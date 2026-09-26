# PDF-Helper

import io
import os
import re
import sys
import math
import ctypes
import contextlib
from types import ModuleType
from typing import TYPE_CHECKING
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections.abc import Sequence, Collection

import log21
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import arabic_reshaper
from pypdfium2 import PdfImage, PdfBitmap, PdfObject, PdfDocument
from bidi.algorithm import get_display
from log21.helper_types import Color

from .utils import normalize_page_numbers

if TYPE_CHECKING:
    import pikepdf
    from PIL import Image


def _require_pikepdf() -> ModuleType:
    """Import pikepdf, pointing at the extra when it is missing."""
    try:
        import pikepdf
    except ImportError as err:
        raise ImportError(
            "This feature requires pikepdf, which is not installed. "
            'Install it with: pip install "pdf-helper[pikepdf]"'
        ) from err
    return pikepdf


def _require_pillow() -> None:
    """Ensure Pillow is installed, pointing at the extra when it is missing."""
    try:
        import PIL  # noqa: F401 -- presence check only; callers import Image
    except ImportError as err:
        raise ImportError(
            "This feature requires Pillow, which is not installed. "
            'Install it with: pip install "pdf-helper[pillow]"'
        ) from err


__version__ = "0.9.0"

__all__ = [
    "bundle",
    "clear_metadata",
    "clear_watermark_pdf",
    "decrypt_pdf",
    "encrypt_pdf",
    "extract_text",
    "get_metadata",
    "image_to_pdf",
    "list_fonts",
    "merge_pdfs",
    "parse_metadata_date",
    "parse_pdf_date",
    "pdf_to_image",
    "remove_pages",
    "replace_watermark_pdf",
    "set_metadata",
    "split_pdf",
    "watermark_pdf",
]


def bundle(
    input_files: Sequence[str | bytes | Path | os.PathLike[str] | io.BytesIO],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
    password: str | None = None,
) -> int:
    """Bundle multiple files together.

    :param input_files: List of files to bundle together. Each file can be a PDF or an
        image. Supported image formats are those supported by Pillow, which image inputs
        require (see `pdf-helper[pillow]`).
    :param output_stream: Output stream to write to.
    :param password: Password for encrypted PDF inputs (same for all files).
    :return: Number of pages in the bundled PDF.
    """
    if not input_files:
        raise ValueError("Provide at least one input file to bundle.")
    writer = PdfDocument.new()
    for input_file in input_files:
        log21.info(f"Adding {input_file}...")
        if isinstance(input_file, (str, bytes, Path, os.PathLike)):
            if str(input_file).lower().endswith(".pdf"):
                reader = _open_pdfium(input_file, password)
                writer.import_pages(reader)
                reader.close()
            else:
                _require_pillow()
                from PIL import Image

                image = Image.open(input_file)
                bitmap = PdfBitmap.from_pil(image)
                pdf_image = PdfImage.new(writer)
                pdf_image.set_bitmap(bitmap)
                matrix = pdfium.PdfMatrix().scale(bitmap.width, bitmap.height)
                pdf_image.set_matrix(matrix)
                page = writer.new_page(bitmap.width, bitmap.height)
                page.insert_obj(pdf_image)
                page.gen_content()
                page.close()
                pdf_image.close()
                bitmap.close()
                image.close()
        elif isinstance(input_file, io.BytesIO):
            try:
                reader = _open_pdfium(input_file, password)
                writer.import_pages(reader)
            except Exception:  # noqa: BLE001 -- input may be image bytes, not a PDF
                _require_pillow()
                from PIL import Image

                image = Image.open(input_file)
                bitmap = PdfBitmap.from_pil(image)
                pdf_image = PdfImage.new(writer)
                pdf_image.set_bitmap(bitmap)
                matrix = pdfium.PdfMatrix().scale(bitmap.width, bitmap.height)
                pdf_image.set_matrix(matrix)
                page = writer.new_page(bitmap.width, bitmap.height)
                page.insert_obj(pdf_image)
                page.gen_content()
                page.close()
                pdf_image.close()
                bitmap.close()
                image.close()
        else:
            # Public API historically raises ValueError here; keep it.
            raise ValueError(f"Unsupported input file type: {type(input_file)}")  # noqa: TRY004
    writer.save(output_stream)
    _stamp_output_metadata(output_stream, _first_pdf_input(input_files), password)
    return len(writer)


def merge_pdfs(
    input_files: Sequence[str | Path | io.TextIOWrapper],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
    password: str | None = None,
) -> int:
    """Merge PDF files.

    :param input_files: List of PDF files to concatenate.
    :param output_stream: Output stream to write to.
    :param password: Password for encrypted PDF inputs (same for all files).
    :return: Number of pages of the merged PDF.
    """
    writer = PdfDocument.new()
    for input_file in input_files:
        log21.info(f"Adding {input_file}...")
        reader = _open_pdfium(input_file, password)
        writer.import_pages(reader)
    writer.save(output_stream)
    _stamp_output_metadata(output_stream, _first_pdf_input(input_files), password)
    return len(writer)


def image_to_pdf(
    input_files: Sequence[str | bytes | Path | os.PathLike[str] | io.BytesIO],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
) -> int:
    """Convert images to a PDF file.

    Requires Pillow (see `pdf-helper[pillow]`).

    :param input_files: List of images to convert.
    :param output_stream: Output stream to write to.
    :return: Number of pages in the output PDF
    """
    _require_pillow()
    from PIL import Image

    writer = PdfDocument.new()
    for input_file in input_files:
        log21.info(f"Adding {input_file}...")
        # Open the image file
        image = Image.open(input_file)
        # Create a bitmap from the image
        bitmap = PdfBitmap.from_pil(image)
        # Create a PdfImage object from the bitmap
        pdf_image = PdfImage.new(writer)
        pdf_image.set_bitmap(bitmap)
        matrix = pdfium.PdfMatrix().scale(bitmap.width, bitmap.height)
        pdf_image.set_matrix(matrix)
        # Create a new page and insert the PdfImage object
        page = writer.new_page(bitmap.width, bitmap.height)
        page.insert_obj(pdf_image)
        page.gen_content()
        # Close the objects
        page.close()
        pdf_image.close()
        bitmap.close()
        image.close()
    writer.save(output_stream)
    _stamp_output_metadata(output_stream)
    return len(writer)


def remove_pages(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    pages_to_remove: Collection[int],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
    password: str | None = None,
) -> int:
    """Remove pages from a PDF file.

    :param input_file: PDF file to remove pages from.
    :param pages_to_remove: List of pages to remove. A one based collection of indices;
        negative numbers count back from the last page.
    :param output_stream: Output stream to write to.
    :param password: Password if the input file is encrypted.
    :return: Number of pages removed.
    """
    writer = PdfDocument.new()
    reader = _open_pdfium(input_file, password)
    pages_to_remove = tuple(
        i - 1 for i in normalize_page_numbers(pages_to_remove, len(reader))
    )
    pages_to_add = [i for i in range(len(reader)) if i not in pages_to_remove]
    if not pages_to_add:
        writer.close()
        reader.close()
        raise ValueError("Cannot remove all pages: the output would be empty.")
    writer.import_pages(reader, pages_to_add)
    writer.save(output_stream, version=reader.get_version())
    writer.close()
    pages_removed = len(reader) - len(pages_to_add)
    reader.close()
    _stamp_output_metadata(output_stream, input_file, password)
    return pages_removed


def pdf_to_image(
    input_file: str | Path,
    output_directory: str | Path,
    pages_to_convert: Collection[int] | None = None,
    scale: int = 2,
    password: str | None = None,
) -> int:
    """Convert a PDF file to a series of images.

    Requires Pillow (see `pdf-helper[pillow]`).

    :param input_file: PDF file to convert.
    :param output_directory: Directory to write images to.
    :param scale: Scale of each image.
    :param password: Password if the input file is encrypted.
    :return: Number of pages converted to image
    """
    _require_pillow()
    if isinstance(input_file, str):
        input_file = Path(input_file)
    if isinstance(output_directory, str):
        output_directory = Path(output_directory)
    if not output_directory.exists():
        output_directory.mkdir(parents=True)

    pdf = _open_pdfium(input_file, password)
    name = input_file.name.rsplit(".", maxsplit=1)[0]
    # Number of digits each number in the filename should have
    length = len(str(len(pdf)))
    if pages_to_convert:
        pages_to_convert = normalize_page_numbers(pages_to_convert, len(pdf))
    try:
        if not pages_to_convert:
            for i, page in enumerate(pdf, start=1):
                log21.info(f"Converting page {i}...", end="\r")
                image = page.render(scale=scale).to_pil()
                image.save(output_directory / f"{name}-{i:0>{length}}.png")
            return len(pdf)
        for i, page in enumerate(pdf, start=1):
            if i not in pages_to_convert:
                continue
            log21.info(f"Converting page {i}...", end="\r")
            image = page.render(scale=scale).to_pil()
            image.save(output_directory / f"{name}-{i:0>{length}}.png")
        return len(pages_to_convert)
    finally:
        pdf.close()


def extract_text(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    pages_to_extract_from: Collection[int] | None = None,
    max_number_of_characters: int = -1,
    reverse_lines: bool = False,
    password: str | None = None,
) -> str:
    """Extract text from a PDF file.

    :param input_file: PDF file to extract text from.
    :param pages_to_extract_from: Pages to extract text from. Negative numbers count
        back from the last page.
    :param max_number_of_characters: Maximum number of characters to extract in total.
    :param reverse_lines: Reverse the characters in each line (Useful for Persian text)
    :param password: Password if the input file is encrypted.
    :return: Extracted text.
    """
    pdf = _open_pdfium(input_file, password)
    try:
        text = ""
        if pages_to_extract_from:
            pages_to_extract_from = sorted(
                normalize_page_numbers(pages_to_extract_from, len(pdf))
            )
            if pages_to_extract_from[0] < 1:
                raise ValueError("Pages must be >= 1")
            if pages_to_extract_from[-1] > len(pdf):
                raise ValueError(
                    f"Page {pages_to_extract_from[-1]} does not exist in `{input_file}`"
                )
            log21.info(
                f"Extracting text from {len(pages_to_extract_from)} page"
                + ("s" if len(pages_to_extract_from) > 1 else "")
                + f" from `{input_file}`..."
            )
            count = max_number_of_characters
            for i, page in enumerate(pdf):
                i = i + 1
                if i not in pages_to_extract_from:
                    continue
                log21.info(f"Extracting text from page {i}...", end="\r")
                text += page.get_textpage().get_text_range(count=count)
                if count == 0:
                    break
                if count > 0:
                    count = max_number_of_characters - len(text)
        else:
            count = max_number_of_characters
            for page in pdf:
                text += page.get_textpage().get_text_range(count=count)
                if count == 0:
                    break
                if count > 0:
                    count = max_number_of_characters - len(text)
                text += "\n"
        log21.info("\rDone!")

        if reverse_lines:
            reversed_text = ""
            log21.info("Reversing the lines...", end="\r")
            for i, line in enumerate(text.split(os.linesep), start=1):
                log21.info("Reversing line %d...", args=(i,), end="\r")
                reversed_text += "".join(reversed(line)) + os.linesep
            log21.info("\rReversed every line!")
            text = reversed_text

        return text
    finally:
        pdf.close()


def split_pdf(
    input_file: str | Path,
    output_directory: str | Path,
    split_points: Collection[int] | None = None,
    password: str | None = None,
) -> int:
    """Split a PDF file into multiple files.

    :param input_file: PDF file to split.
    :param output_directory: Directory to write split files to.
    :param split_points: Pages to split. If None, splits every page into a separate
        file.
    :param password: Password if the input file is encrypted.
    :return: Number of pages split.
    """
    if isinstance(input_file, str):
        input_file = Path(input_file)
    if isinstance(output_directory, str):
        output_directory = Path(output_directory)
    if not output_directory.exists():
        output_directory.mkdir(parents=True)

    pdf = _open_pdfium(input_file, password)
    if split_points:
        split_points = normalize_page_numbers(split_points, len(pdf))
    else:
        split_points = range(1, len(pdf))
    split_points = [0] + sorted(set(split_points)) + [len(pdf)]

    for i in range(len(split_points) - 1):
        start = split_points[i]
        end = split_points[i + 1]
        if start < 0 or end > len(pdf):
            log21.warning(
                f"Split points {start + 1} to {end} are out of bounds for "
                f"input file `{input_file}`."
            )
            continue

        log21.info(f"Splitting pages {start + 1} to {end}...")
        writer = PdfDocument.new()
        writer.import_pages(pdf, range(start, end))
        output_file = output_directory / f"{input_file.stem}_part_{i + 1}.pdf"
        try:
            writer.save(output_file)
            _stamp_output_metadata(output_file, input_file, password)
            log21.info(f"Saved split file to {output_file}")
        except PermissionError as err:
            raise PermissionError(
                f"Cannot write to output file `{output_file}`.\n"
                "Check the file permissions and close any applications that may be "
                "using the file, then try again."
            ) from err
        finally:
            writer.close()

    pdf.close()
    return len(split_points) - 1


def _watermark_set_text(obj: object, text: str) -> None:
    """Set the text of a raw PDFium text object (UTF-16LE)."""
    enc = (text + "\x00").encode("utf-16-le")
    ptr = ctypes.cast(enc, ctypes.POINTER(ctypes.c_ushort))
    if not pdfium_c.FPDFText_SetText(obj, ptr):
        raise ValueError(f"Could not set watermark text: {text!r}")


#: Unicode ranges triggering Arabic joining + bidi reordering for watermarks
#: (Arabic and its supplements, presentation forms).
_RTL_RE = re.compile(
    "[\u0590-\u05ff\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]"
)


def _shape_watermark_text(text: str) -> str:
    """Shape RTL watermark text into visual order.

    PDFium renders stored codepoints left-to-right without complex-text shaping, so
    Persian/Arabic text must be pre-shaped (joined presentation forms in visual order).
    Left-to-right text is returned unchanged. Extraction usually resolves back to
    logical order through the embedded font.
    """
    if not _RTL_RE.search(text):
        return text
    return get_display(arabic_reshaper.reshape(text))


def _watermark_text_color(color: str | Color | None) -> tuple[int, int, int]:
    """Resolve a watermark text color to an (r, g, b) tuple; None means black."""
    if color is None:
        return (0, 0, 0)
    if isinstance(color, Color):
        return color.rgb
    return Color(color).rgb


#: Page-object mark identifying watermarks placed by pdf-helper.
WATERMARK_MARK = "PDFHelperWatermark"


def _mark_watermark_object(raw: object) -> None:
    """Tag a raw page object as a pdf-helper watermark."""
    if not pdfium_c.FPDFPageObj_AddMark(raw, WATERMARK_MARK.encode("utf-8")):
        raise ValueError("Could not mark watermark object.")


def _watermark_object_marked(obj: PdfObject) -> bool:
    """Whether a page object carries the pdf-helper watermark mark."""
    count = pdfium_c.FPDFPageObj_CountMarks(obj)
    for index in range(count):
        mark = pdfium_c.FPDFPageObj_GetMark(obj, index)
        buffer = (ctypes.c_ushort * 64)()
        length = ctypes.c_ulong(0)
        if not pdfium_c.FPDFPageObjMark_GetName(
            mark, buffer, len(buffer), ctypes.byref(length)
        ):
            continue
        name = bytes(buffer)[: max((length.value - 1) * 2, 0)].decode(
            "utf-16-le", errors="ignore"
        )
        if name.rstrip("\x00") == WATERMARK_MARK:
            return True
    return False


def _estimate_text_size(text: str, font_size: float) -> tuple[float, float]:
    """Roughly estimate vector watermark dimensions in PDF points.

    Only a fallback for placement when the true bounds cannot be measured.
    """
    return font_size * 0.6 * max(len(text), 1), float(font_size)


#: Percent font sizes like '10%' or '12.5 %'.
_FONT_SIZE_PERCENT_PATTERN = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*%$")

#: Reference size used to measure percent-based watermarks before scaling.
_PERCENT_REFERENCE_SIZE = 100.0


def _parse_font_size(font_size: int | float | str) -> tuple[float, bool]:
    """Split a watermark font size into (value, is_percent).

    Plain numbers (and numeric strings) are points; percent strings (e.g. '50%') are
    fractions of the page extent along the watermark direction.
    """
    if isinstance(font_size, bool):
        raise ValueError("Font size must be positive.")
    if isinstance(font_size, (int, float)):
        if not font_size > 0:
            raise ValueError("Font size must be positive.")
        return float(font_size), False
    if isinstance(font_size, str):
        text = font_size.strip()
        match = _FONT_SIZE_PERCENT_PATTERN.match(text)
        if match:
            percent = float(match.group(1))
            if not percent > 0:
                raise ValueError("Font size must be positive.")
            return percent / 100.0, True
        try:
            points = float(text)
        except ValueError:
            raise ValueError(
                f"Invalid font_size {font_size!r}: expected points or a "
                "percent like '50%'."
            ) from None
        if not points > 0:
            raise ValueError("Font size must be positive.")
        return points, False
    raise ValueError(
        f"Invalid font_size {font_size!r}: expected points or a percent like '50%'."
    )


def _validate_font_size(font_size: int | float | str) -> None:
    """Fail fast on invalid font sizes before opening any document."""
    _parse_font_size(font_size)


def _watermark_percent_extent(
    page_width: float, page_height: float, rotation: float
) -> float:
    """Page extent along the watermark baseline for a rotation in degrees.

    *page_width*/*page_height* come from `get_size()`, which already accounts for page
    rotation. A horizontal watermark spans the page width, a vertical one the page
    height, and diagonal angles the projection in between.
    """
    angle = math.radians(rotation)
    return abs(math.cos(angle)) * page_width + abs(math.sin(angle)) * page_height


def _reference_text_width(
    writer: PdfDocument, custom_font: object | None, text: str
) -> float:
    """Measure *text* at the reference size without placing it on any page.

    The caller scales this width to the per-page target, so percent sizes adapt to each
    page while measuring only once per document.
    """
    if custom_font is not None:
        raw = pdfium_c.FPDFPageObj_CreateTextObj(
            writer, custom_font, _PERCENT_REFERENCE_SIZE
        )
    else:
        raw = pdfium_c.FPDFPageObj_NewTextObj(
            writer, b"Helvetica", _PERCENT_REFERENCE_SIZE
        )
    if not raw:
        raise ValueError("Could not create watermark text object.")
    try:
        _watermark_set_text(raw, text)
        bounds = _watermark_text_bounds(raw)
        if bounds is not None:
            width = bounds[2] - bounds[0]
            if width > 0:
                return width
        estimate, _ = _estimate_text_size(text, _PERCENT_REFERENCE_SIZE)
        return estimate
    finally:
        PdfObject(raw, page=None, pdf=writer).close()


def _installed_font_dirs() -> list[Path]:
    """System font directories searched for lookup by font name."""
    dirs = []
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
    elif sys.platform == "darwin":
        dirs.extend(
            [
                Path("/System/Library/Fonts"),
                Path("/Library/Fonts"),
                Path.home() / "Library/Fonts",
            ]
        )
    else:
        dirs.extend(
            [
                Path("/usr/share/fonts"),
                Path("/usr/local/share/fonts"),
                Path.home() / ".fonts",
                Path.home() / ".local/share/fonts",
            ]
        )
    return [d for d in dirs if d.is_dir()]


def _windows_font_name_map() -> dict[str, str]:
    """Map Windows font display names (e.g. 'Arial') to files ('arial.ttf')."""
    names: dict[str, str] = {}
    if sys.platform != "win32":
        return names
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts",
        )
        try:
            i = 0
            while True:
                try:
                    value_name, filename, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                display = value_name.split(" (")[0].strip().lower()
                names[display] = filename
                i += 1
        finally:
            winreg.CloseKey(key)
    except OSError:
        pass
    return names


def _resolve_font_file(font: str | Path) -> Path:
    """Resolve a font file path or an installed font name to a TTF/OTF file.

    :param font: Path to a .ttf/.otf file, or an installed font name like 'Arial'
        (matched case-insensitively against system fonts).
    :raises ValueError: If the font cannot be found or has an unsupported format.
    """
    candidate = Path(os.fspath(font))
    if candidate.is_file():
        path = candidate
    else:
        wanted = str(font).strip().lower()
        filename = wanted if wanted.endswith((".ttf", ".otf")) else None
        found: Path | None = None
        for directory in _installed_font_dirs():
            if filename is not None:
                direct = directory / filename
                if direct.is_file():
                    found = direct
                    break
            stem = wanted.replace(" ", "").replace("-", "")
            for suffix in (".ttf", ".otf"):
                for variant in (wanted + suffix, stem + suffix):
                    direct = directory / variant
                    if direct.is_file():
                        found = direct
                        break
                if found is not None:
                    break
            if found is not None:
                break
            for suffix in (".ttf", ".otf"):
                for probe in directory.rglob(f"*{suffix}"):
                    if probe.stem.lower().replace(" ", "").replace("-", "") == stem:
                        found = probe
                        break
                if found is not None:
                    break
            if found is not None:
                break
        if found is None and sys.platform == "win32":
            mapped = _windows_font_name_map().get(wanted)
            if mapped is not None:
                windir = os.environ.get("WINDIR", r"C:\Windows")
                direct = Path(mapped)
                if not direct.is_absolute():
                    direct = Path(windir) / "Fonts" / mapped
                if direct.is_file():
                    found = direct
        if found is None:
            searched = ", ".join(str(d) for d in _installed_font_dirs())
            raise ValueError(
                f"Font {str(font)!r} not found. Give a path to a .ttf/.otf "
                f"file or an installed font name (searched: {searched or 'none'})."
            )
        path = found
    if path.suffix.lower() not in (".ttf", ".otf"):
        raise ValueError(
            f"Unsupported font format {path.suffix!r} for {path}: "
            "only .ttf/.otf files are supported."
        )
    return path


#: Preferred default watermark fonts: the first installed name wins.
#: Arial heads the list because it ships with Windows/macOS and covers
#: Latin, Greek, Cyrillic, Arabic and more.
_DEFAULT_FONT_NAMES = (
    "Arial",
    "Tahoma",
    "Segoe UI",
    "DejaVu Sans",
    "Liberation Sans",
    "Noto Sans",
)


def _default_font() -> Path | None:
    """Resolve a common system font for watermarks; None means Helvetica.

    Built-in Helvetica only covers Latin, so Arabic/Greek/Cyrillic text needs a real
    font file. None falls back to built-in Helvetica.
    """
    for name in _DEFAULT_FONT_NAMES:
        try:
            return _resolve_font_file(name)
        except ValueError:
            continue
    return None


def _load_custom_font(writer: PdfDocument, font_path: Path) -> tuple[object, object]:
    """Load a TTF/OTF file into *writer*; return (font handle, buffer keeper).

    The buffer keeper must stay alive until the document is saved.
    """
    font_bytes = font_path.read_bytes()
    buffer = (ctypes.c_ubyte * len(font_bytes)).from_buffer_copy(font_bytes)
    handle = pdfium_c.FPDFText_LoadFont(
        writer, buffer, len(font_bytes), pdfium_c.FPDF_FONT_TRUETYPE, 1
    )
    if not handle:
        raise ValueError(f"Could not load font file {font_path}.")
    return handle, (buffer, font_bytes)


def list_fonts(query: str | None = None) -> list[tuple[str, str]]:
    """List installed fonts usable with the watermark `font` option.

    :param query: Optional case-insensitive filter matched against the font name and
        file name. None lists every installed font.
    :return: Sorted list of (display name, file path) pairs.
    """
    found: dict[str, str] = {}
    for directory in _installed_font_dirs():
        for suffix in (".ttf", ".otf"):
            for path in sorted(directory.rglob(f"*{suffix}")):
                found.setdefault(str(path.resolve()), path.stem)
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        for display, filename in _windows_font_name_map().items():
            candidate = Path(filename)
            if not candidate.is_absolute():
                candidate = Path(windir) / "Fonts" / filename
            if candidate.is_file():
                # Registry display names ("Arial") read nicer than stems.
                found[str(candidate.resolve())] = display
    if query is not None:
        needle = query.strip().lower()
        found = {
            path: name
            for path, name in found.items()
            if needle in name.lower() or needle in Path(path).name.lower()
        }
    return sorted(
        ((name, path) for path, name in found.items()),
        key=lambda item: item[0].lower(),
    )


def _resolve_target_pages(
    pages: Collection[int | tuple[int, int]] | None,
    page_count: int,
    input_file: object,
) -> set[int] | None:
    """Validate/normalize 1-based page selections; None means all pages."""
    if pages is None:
        return None
    targets = sorted(set(normalize_page_numbers(pages, page_count)))
    if targets and targets[0] < 1:
        raise ValueError("Pages must be >= 1")
    if targets and targets[-1] > page_count:
        raise ValueError(f"Page {targets[-1]} does not exist in `{input_file}`")
    return set(targets)


def _watermark_text_bounds(raw: object) -> tuple[float, float, float, float] | None:
    """Measure a page-resident text object; None if bounds are unavailable."""
    left, bottom, right, top = (ctypes.c_float() for _ in range(4))
    if not pdfium_c.FPDFPageObj_GetBounds(raw, left, bottom, right, top):
        return None
    return left.value, bottom.value, right.value, top.value


def _center_pivot_matrix(
    pivot_x: float,
    pivot_y: float,
    rotation: float,
    target_x: float,
    target_y: float,
) -> "pdfium.PdfMatrix":
    """Rotate about (pivot_x, pivot_y), then move the pivot to the target."""
    return (
        pdfium.PdfMatrix()
        .translate(-pivot_x, -pivot_y)
        .rotate(rotation)
        .translate(target_x, target_y)
    )


def _apply_image_opacity(image: "Image.Image", opacity: float) -> "Image.Image":
    """Return an RGBA copy of *image* with its alpha scaled by *opacity*."""
    image = image.convert("RGBA")
    if opacity >= 1.0:
        return image
    alpha_channel = image.split()[3]
    alpha_channel = alpha_channel.point(lambda v: int(v * opacity))
    image.putalpha(alpha_channel)
    return image


def watermark_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    watermark_text: str | None = None,
    position: str = "center",
    font_size: int | float | str = 36,
    opacity: float = 0.2,
    rotation: float = -45.0,
    watermark_image: str | Path | io.BytesIO | None = None,
    image_scale: float = 0.5,
    pages: Collection[int | tuple[int, int]] | None = None,
    font: str | Path | None = None,
    color: str | Color | None = None,
    password: str | None = None,
) -> int:
    """Add a watermark to a PDF file.

    Exactly one of *watermark_text* (selectable vector text) or
    *watermark_image* (raster image overlay) must be given.

    :param input_file: PDF file to add watermark to.
    :param output_file: Path to write watermarked PDF file to.
    :param watermark_text: Text to use as a vector watermark. RTL text
        (Persian/Arabic) is shaped into visual order automatically.
    :param position: Position of watermark. One of 'center' or '50% 50%',
        'top-left' or '0% 0%', 'top-right' or '100% 0%', 'bottom-left' or
        '0% 100%', etc. You can also use absolute values like '100 100'.
        Negative numbers count back from the end edge, so '0 -5%' means the
        left edge and 5% away from the bottom.
        Note: The position is relative to the top-left of the watermark.
    :param font_size: Font size of a text watermark in points, or a percent
        string like '50%'. A percent scales the text so its width spans that
        fraction of the page extent along the watermark direction ('50%' with
        rotation=0 is half the page width), resolved per page.
    :param opacity: Opacity of the watermark. Between 0.0 and 1.0.
    :param rotation: Rotation of the watermark in degrees.
    :param watermark_image: Image file to overlay as watermark. Requires
        Pillow (see `pdf-helper[pillow]`).
    :param image_scale: Scale factor applied to the watermark image.
    :param pages: 1-based pages to watermark. None means all pages.
    :param font: Font for a text watermark: path to a .ttf/.otf file or an
        installed font name like 'Vazirmatn Regular'. None uses Arial when
        installed, else built-in Helvetica (Latin only).
    :param color: Text color: CSS name ('red'), hex ('#ff0000'), or a log21
        Color. None means black.
    :param password: Password if the input file is encrypted.
    :return: Number of pages watermarked.
    """
    from .utils import parse_position

    has_text = watermark_text is not None and str(watermark_text) != ""
    has_image = watermark_image is not None and str(watermark_image) != ""
    if has_text == has_image:
        raise ValueError("Provide exactly one of watermark_text or watermark_image.")
    if not 0.0 <= opacity <= 1.0:
        raise ValueError("Opacity must be between 0.0 and 1.0.")
    if has_text:
        _validate_font_size(font_size)
    if has_image and image_scale <= 0:
        raise ValueError("Image scale must be positive.")

    alpha = round(opacity * 255)
    reader = _open_pdfium(input_file, password)
    writer = PdfDocument.new()
    try:
        targets = _resolve_target_pages(pages, len(reader), input_file)
        writer.import_pages(reader)

        # Keep wrappers alive until the document is saved.
        owned: list = []

        if has_text:
            assert watermark_text is not None
            display_text = _shape_watermark_text(str(watermark_text))
            red, green, blue = _watermark_text_color(color)
            custom_font = None
            font_spec = font if font is not None else _default_font()
            if font_spec is not None:
                custom_font, font_keeper = _load_custom_font(
                    writer, _resolve_font_file(font_spec)
                )
                owned.append(font_keeper)
            size_value, is_percent = _parse_font_size(font_size)
            # Measured once: the text and font are the same on every page.
            reference_width: float | None = None
            for i in range(len(writer)):
                if targets is not None and (i + 1) not in targets:
                    continue
                page = writer.get_page(i)
                try:
                    # get_size() returns the rotated canvas size, so percent
                    # font sizes adapt to each page's orientation and dimensions.
                    page_w, page_h = page.get_size()
                    if is_percent:
                        if reference_width is None:
                            reference_width = _reference_text_width(
                                writer, custom_font, display_text
                            )
                        target_width = size_value * _watermark_percent_extent(
                            page_w, page_h, rotation
                        )
                        effective_size = (
                            _PERCENT_REFERENCE_SIZE * target_width / reference_width
                        )
                    else:
                        effective_size = size_value
                    if custom_font is not None:
                        raw = pdfium_c.FPDFPageObj_CreateTextObj(
                            writer, custom_font, float(effective_size)
                        )
                    else:
                        raw = pdfium_c.FPDFPageObj_NewTextObj(
                            writer, b"Helvetica", float(effective_size)
                        )
                    if not raw:
                        raise ValueError("Could not create watermark text object.")
                    _watermark_set_text(raw, display_text)
                    pdfium_c.FPDFPageObj_SetFillColor(raw, red, green, blue, alpha)
                    _mark_watermark_object(raw)
                    obj = PdfObject(raw, page=None, pdf=writer)
                    owned.append(obj)
                    page.insert_obj(obj)
                    # Measure the true glyph bounds so 'center' is exact
                    # instead of relying on a width estimate.
                    bounds = _watermark_text_bounds(raw)
                    if bounds is not None:
                        left, bottom, right, top = bounds
                        box_w, box_h = right - left, top - bottom
                        pivot_x, pivot_y = (left + right) / 2, (bottom + top) / 2
                    else:
                        box_w, box_h = _estimate_text_size(display_text, effective_size)
                        pivot_x, pivot_y = box_w / 2, box_h / 2
                    pos_x, pos_y_top = parse_position(
                        position, page_w, page_h, box_w, box_h
                    )
                    # parse_position uses a top-left origin; PDF uses bottom-left.
                    target_x = pos_x + box_w / 2
                    target_y = page_h - pos_y_top - box_h / 2
                    pdfium_c.FPDFPageObj_SetMatrix(
                        raw,
                        _center_pivot_matrix(
                            pivot_x, pivot_y, rotation, target_x, target_y
                        ),
                    )
                    page.gen_content()
                finally:
                    page.close()
        else:
            assert watermark_image is not None
            _require_pillow()
            from PIL import Image

            with Image.open(watermark_image) as handle:
                stamp = _apply_image_opacity(handle, opacity)
                if image_scale != 1.0:
                    stamp = stamp.resize(
                        (
                            max(int(stamp.width * image_scale), 1),
                            max(int(stamp.height * image_scale), 1),
                        )
                    )
                bitmap = PdfBitmap.from_pil(stamp)
            try:
                box_w, box_h = float(stamp.width), float(stamp.height)
                for i in range(len(writer)):
                    if targets is not None and (i + 1) not in targets:
                        continue
                    page = writer.get_page(i)
                    try:
                        page_w, page_h = page.get_size()
                        pos_x, pos_y_top = parse_position(
                            position, page_w, page_h, box_w, box_h
                        )
                        # parse_position uses a top-left origin; PDF uses bottom-left.
                        # Rotate the image about its own center like text watermarks.
                        matrix = (
                            pdfium.PdfMatrix()
                            .scale(box_w, box_h)
                            .translate(-box_w / 2, -box_h / 2)
                            .rotate(rotation)
                            .translate(box_w / 2, box_h / 2)
                            .translate(pos_x, page_h - pos_y_top - box_h)
                        )
                        pdf_image = PdfImage.new(writer)
                        pdf_image.set_bitmap(bitmap)
                        pdf_image.set_matrix(matrix)
                        _mark_watermark_object(pdf_image.raw)
                        owned.append(pdf_image)
                        page.insert_obj(pdf_image)
                        page.gen_content()
                    finally:
                        page.close()
            finally:
                bitmap.close()

        writer.save(output_file, version=reader.get_version())
        count = len(targets) if targets is not None else len(writer)
    finally:
        writer.close()
        reader.close()
    _stamp_output_metadata(output_file, input_file, password)
    return count


def _watermark_object_text(obj: PdfObject, page: pdfium.PdfPage) -> str:
    """Best-effort text of a single text page object."""
    try:
        left, bottom, right, top = obj.get_bounds()
        return page.get_textpage().get_text_bounded(
            left=left, bottom=bottom, right=right, top=top
        )
    except Exception:  # noqa: BLE001 -- unreadable objects simply don't match
        return ""


def clear_watermark_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    text: str | None = None,
    pages: Collection[int | tuple[int, int]] | None = None,
    password: str | None = None,
) -> int:
    """Remove watermarks from a PDF file.

    Always removes watermarks placed by pdf-helper (marked objects). When `text` is
    given, text objects containing it are removed as well, which also strips matching
    foreign text (use carefully).

    :param input_file: PDF file to clear watermarks from.
    :param output_file: Path to write the cleared PDF file to.
    :param text: Optional text filter for unmarked text objects.
    :param pages: 1-based pages to clear. None means all pages.
    :param password: Password if the input file is encrypted.
    :return: Number of watermark objects removed.
    """
    reader = _open_pdfium(input_file, password)
    writer = PdfDocument.new()
    try:
        targets = _resolve_target_pages(pages, len(reader), input_file)
        # Shaped watermarks store visual order; shape the filter likewise.
        needle = _shape_watermark_text(text) if text is not None else None
        writer.import_pages(reader)
        removed = 0
        for i in range(len(writer)):
            if targets is not None and (i + 1) not in targets:
                continue
            page = writer.get_page(i)
            try:
                victims = [
                    obj
                    for obj in page.get_objects()
                    if _watermark_object_marked(obj)
                    or (
                        needle is not None
                        and obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT
                        and needle in _watermark_object_text(obj, page)
                    )
                ]
                for obj in victims:
                    page.remove_obj(obj)
                    obj.close()
                    removed += 1
                if victims:
                    page.gen_content()
            finally:
                page.close()
        writer.save(output_file, version=reader.get_version())
    finally:
        writer.close()
        reader.close()
    _stamp_output_metadata(output_file, input_file, password)
    return removed


def replace_watermark_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    watermark_text: str | None = None,
    position: str = "center",
    font_size: int | float | str = 36,
    opacity: float = 0.2,
    rotation: float = -45.0,
    watermark_image: str | Path | io.BytesIO | None = None,
    image_scale: float = 0.5,
    pages: Collection[int | tuple[int, int]] | None = None,
    font: str | Path | None = None,
    color: str | Color | None = None,
    remove_text: str | None = None,
    password: str | None = None,
) -> int:
    """Replace watermarks: clear old ones, then add new ones (see both)."""
    middle = io.BytesIO()
    clear_watermark_pdf(input_file, middle, remove_text, pages, password)
    count = watermark_pdf(
        middle,
        output_file,
        watermark_text,
        position,
        font_size,
        opacity,
        rotation,
        watermark_image=watermark_image,
        image_scale=image_scale,
        pages=pages,
        font=font,
        color=color,
    )
    _stamp_output_metadata(output_file, input_file, password)
    return count


def encrypt_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    password: str,
    owner_password: str | None = None,
    algorithm: str = "AES-256",
    permissions: dict | None = None,
    input_password: str | None = None,
) -> int:
    """Encrypt a PDF file with a password.

    :param input_file: PDF file to encrypt.
    :param output_file: Path to write encrypted PDF to.
    :param password: User password required to open the PDF. Empty means anyone can open
        it, with editing limited by `permissions`.
    :param owner_password: Owner password with full control. Defaults to `password`.
    :param algorithm: One of 'AES-256', 'AES-128', 'RC4'. Note that RC4 cannot encrypt
        metadata, which stays readable.
    :param permissions: Optional mapping with boolean `printing`, `copying`, and
        `modifying` keys (unlisted ones stay allowed).
    :param input_password: Password if the input file itself is encrypted.
    :return: Number of pages in the encrypted PDF.
    """
    settings = {
        "AES-256": {"R": 6, "aes": True, "metadata": True},
        "AES-128": {"R": 4, "aes": True, "metadata": True},
        "RC4": {"R": 2, "aes": False, "metadata": False},
    }
    if algorithm not in settings:
        raise ValueError(
            f"Unknown encryption algorithm {algorithm!r}: expected one of "
            + ", ".join(sorted(settings))
            + "."
        )
    if not password and permissions is None:
        # Owner-only lock: openable by anyone, editable by the owner.
        permissions = {"modifying": False}
    pikepdf = _require_pikepdf()
    pdf_handle = _open_pdf(input_file, input_password)
    with pdf_handle as pdf:
        _fill_metadata_defaults(pdf)
        pdf.save(
            output_file,
            encryption=pikepdf.Encryption(
                user=password,
                owner=owner_password if owner_password is not None else password,
                allow=_encryption_permissions(permissions),
                **settings[algorithm],
            ),
        )
        return len(pdf.pages)


def decrypt_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    password: str,
) -> int:
    """Decrypt a PDF file with its user or owner password.

    :param input_file: Encrypted PDF file to decrypt.
    :param output_file: Path to write the decrypted PDF to.
    :param password: User or owner password of the input file.
    :return: Number of pages in the decrypted PDF.
    """
    with _open_pdf(input_file, password) as pdf:
        _fill_metadata_defaults(pdf)
        pdf.save(output_file)
        return len(pdf.pages)


def _encryption_permissions(permissions: dict | None) -> "pikepdf.Permissions":
    """Map coarse {printing, copying, modifying} flags to pikepdf allows."""
    mapping = {
        "printing": ("print_lowres", "print_highres"),
        "copying": ("extract",),
        "modifying": (
            "modify_other",
            "modify_assembly",
            "modify_form",
            "modify_annotation",
        ),
    }
    if permissions is None:
        permissions = {}
    unknown = set(permissions) - set(mapping)
    if unknown:
        raise ValueError(
            f"Unknown permission(s) {sorted(unknown)}: expected "
            + ", ".join(sorted(mapping))
            + "."
        )
    flags = {name: True for names in mapping.values() for name in names}
    for group, allowed in permissions.items():
        for name in mapping[group]:
            flags[name] = bool(allowed)
    return _require_pikepdf().Permissions(**flags)


#: Lowercase field names mapped to PDF Info-dictionary keys.
METADATA_FIELDS = {
    "title": "/Title",
    "author": "/Author",
    "subject": "/Subject",
    "keywords": "/Keywords",
    "creator": "/Creator",
    "producer": "/Producer",
    "creationdate": "/CreationDate",
    "moddate": "/ModDate",
}

#: Lowercase field names mapped to XMP keys for metadata synchronization.
XMP_FIELDS = {
    "title": "{http://purl.org/dc/elements/1.1/}title",
    "author": "{http://purl.org/dc/elements/1.1/}creator",
    "subject": "{http://purl.org/dc/elements/1.1/}description",
    "keywords": "{http://ns.adobe.com/pdf/1.3/}Keywords",
    "creator": "{http://ns.adobe.com/xap/1.0/}CreatorTool",
    "producer": "{http://ns.adobe.com/pdf/1.3/}Producer",
    "creationdate": "{http://ns.adobe.com/xap/1.0/}CreateDate",
    "moddate": "{http://ns.adobe.com/xap/1.0/}ModifyDate",
}


def _open_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    password: str | None = None,
) -> "pikepdf.Pdf":
    """Open a PDF with pikepdf, wrapping password failures clearly."""
    pikepdf = _require_pikepdf()
    try:
        if password:
            return pikepdf.open(input_file, password=password)
        return pikepdf.open(input_file)
    except pikepdf.PasswordError as err:
        if password:
            raise ValueError(
                f"Could not open `{input_file}`: incorrect password."
            ) from err
        raise ValueError(
            f"Cannot open `{input_file}`: the file is password protected. "
            "Provide the password with --password or the PDF_HELPER_PASSWORD "
            "environment variable."
        ) from err


#: PDFium error code for password failures (FPDF_ERR_PASSWORD).
_PDFIUM_PASSWORD_ERROR = 4


def _open_pdfium(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    password: str | None = None,
) -> PdfDocument:
    """Open a PDF with pypdfium2, wrapping password failures clearly."""
    try:
        return PdfDocument(input_file, password)
    except pdfium.PdfiumError as err:
        if getattr(err, "err_code", None) != _PDFIUM_PASSWORD_ERROR:
            raise
        if password:
            raise ValueError(
                f"Could not open `{input_file}`: incorrect password."
            ) from err
        raise ValueError(
            f"Cannot open `{input_file}`: the file is password protected. "
            "Provide the password with --password or the PDF_HELPER_PASSWORD "
            "environment variable."
        ) from err


def _pdf_date_now() -> str:
    """Current local time formatted as a PDF date string."""
    now = datetime.now(timezone.utc).astimezone()
    offset = now.strftime("%z")
    return f"D:{now:%Y%m%d%H%M%S}{offset[:3]}'{offset[3:]}'"


def parse_pdf_date(value: str) -> datetime:
    """Parse a PDF date string into a timezone-aware datetime.

    Accepts full (`D:20260115120000+01'00'`) and truncated (`D:20260115`) PDF forms; a
    missing offset means UTC.

    :raises ValueError: If the string is not a PDF date.
    """
    match = re.fullmatch(
        r"D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?([+-]\d{2}'\d{2}'|Z)?",
        value.strip(),
    )
    if not match:
        raise ValueError(f"Invalid PDF date string: {value!r}.")
    year, month, day, hour, minute, second, zone = match.groups()
    if zone is None or zone == "Z":
        tz = timezone.utc
    else:
        sign = 1 if zone[0] == "+" else -1
        tz = timezone(sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6])))
    try:
        return datetime(
            int(year),
            int(month or 1),
            int(day or 1),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            tzinfo=tz,
        )
    except ValueError:
        raise ValueError(f"Invalid PDF date string: {value!r}.") from None


def parse_metadata_date(value: datetime | str, field: str) -> datetime:
    """Parse user-supplied date input into a timezone-aware datetime.

    Accepts PDF date strings, ISO 8601 (`2026-09-04`, `2026-09-04T12:30`, `...` with
    offsets), and `YYYY-MM-DD HH:MM[:SS]`. Naive inputs are interpreted as local time.
    """
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.astimezone()
    if isinstance(value, str):
        text = value.strip()
        try:
            return parse_pdf_date(text)
        except ValueError:
            pass
        try:
            parsed = datetime.fromisoformat(text)
            return parsed if parsed.tzinfo is not None else parsed.astimezone()
        except ValueError:
            pass
        for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, pattern).astimezone()
            except ValueError:
                continue
    raise ValueError(
        f"Invalid date for metadata field {field!r}: expected a datetime, "
        "a PDF date string, or an ISO date like '2026-09-04 12:30'."
    )


def _pdf_date(value: datetime | str, field: str) -> str:
    """Normalize a datetime or date string for a metadata date field."""
    return _format_datetime(parse_metadata_date(value, field))


def _format_datetime(value: datetime) -> str:
    """Format a datetime as a PDF date string in its own timezone."""
    aware = value if value.tzinfo is not None else value.astimezone()
    offset = aware.strftime("%z")
    return f"D:{aware:%Y%m%d%H%M%S}{offset[:3]}'{offset[3:]}'"


def _normalize_metadata(metadata: dict) -> dict[str, str]:
    """Validate user metadata and map it to Info-dictionary keys/values."""
    normalized: dict[str, str] = {}
    for key, value in metadata.items():
        field = str(key).lower()
        if field not in METADATA_FIELDS:
            raise ValueError(
                f"Unknown metadata field {key!r}: expected one of "
                + ", ".join(sorted(METADATA_FIELDS))
                + "."
            )
        if field == "keywords" and isinstance(value, (list, tuple)):
            value = ", ".join(str(item) for item in value)
        if field in ("creationdate", "moddate"):
            value = _pdf_date(value, field)
        normalized[METADATA_FIELDS[field]] = str(value)
    return normalized


def _sync_xmp_metadata(pdf: "pikepdf.Pdf") -> None:
    """Mirror the Info dictionary into the XMP packet (and vice versa nowhere).

    Every mapped field present and non-empty in Info is written to XMP; fields empty in
    Info are removed from XMP, so the two stores never disagree. Dates are converted
    between PDF and ISO formats.
    """
    info = {str(key): str(value) for key, value in pdf.docinfo.items()}
    with pdf.open_metadata(set_pikepdf_as_editor=False) as metadata:
        present = {str(key) for key in list(metadata.keys())}
        for field, xkey in XMP_FIELDS.items():
            raw = info.get(METADATA_FIELDS[field], "")
            if not raw:
                if xkey in present:
                    del metadata[xkey]
                continue
            if field == "author":
                metadata[xkey] = [raw]
            elif field in ("creationdate", "moddate"):
                try:
                    metadata[xkey] = parse_pdf_date(raw).isoformat()
                except ValueError:
                    continue
            else:
                metadata[xkey] = raw


def _read_xmp_metadata(pdf: "pikepdf.Pdf") -> dict[str, object]:
    """Read XMP metadata into lowercase field names (absent when missing)."""
    with pdf.open_metadata() as metadata:
        stored = {str(key): metadata[key] for key in list(metadata.keys())}
    found: dict[str, object] = {}
    for field, xkey in XMP_FIELDS.items():
        if xkey not in stored:
            continue
        value = stored[xkey]
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value)
        found[field] = value
    return found


def _fill_metadata_defaults(pdf: "pikepdf.Pdf") -> None:
    """Fill PDF-Helper default metadata on an open pikepdf document.

    Sets Producer (`PDF-Helper <version>`) and CreationDate when empty and always
    refreshes ModDate.
    """
    info = pdf.docinfo
    producer = info.get("/Producer")
    if not producer or producer in ("PDFium",):
        info["/Producer"] = f"PDF-Helper {__version__}"
    if not info.get("/CreationDate"):
        info["/CreationDate"] = _pdf_date_now()
    info["/ModDate"] = _pdf_date_now()


def _stamp_output_metadata(
    output_stream: object, source: object = None, password: str | None = None
) -> None:
    """Carry source metadata onto a file output, then fill default gaps.

    Only path outputs are stamped; streams keep whatever the writer set. A missing or
    unreadable source simply means no carrying. Silently skipped when pikepdf is not
    installed (see `pdf-helper[pikepdf]`).
    """
    try:
        pikepdf = _require_pikepdf()
    except ImportError:
        return
    if not isinstance(output_stream, (str, Path, os.PathLike)):
        return
    entries: dict = {}
    if isinstance(source, (str, Path, os.PathLike)) and os.path.exists(source):
        try:
            with _open_pdf(source, password) as src:
                # str(): docinfo values are foreign objects bound to src.
                entries = {str(key): str(value) for key, value in src.docinfo.items()}
        except Exception:  # noqa: BLE001 -- best effort; defaults still apply
            entries = {}
    with pikepdf.open(output_stream, allow_overwriting_input=True) as pdf:
        for key, value in entries.items():
            pdf.docinfo[key] = value
        _fill_metadata_defaults(pdf)
        pdf.save(output_stream)


def _first_pdf_input(
    input_files: object,
) -> str | Path | os.PathLike | None:
    """First path-like PDF input, if any (for metadata carrying)."""
    if not isinstance(input_files, (list, tuple)):
        return None
    for candidate in input_files:
        if isinstance(candidate, (str, Path, os.PathLike)) and str(
            candidate
        ).lower().endswith(".pdf"):
            return candidate
    return None


def set_metadata(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    metadata: dict,
    password: str | None = None,
) -> int:
    """Set metadata on a PDF file.

    Only the given fields are modified; everything else (including the
    remaining metadata) is preserved, then default gaps are filled
    (Producer, CreationDate) and ModDate is refreshed. An encrypted input
    stays encrypted with the same lock on the output.

    :param input_file: PDF file to modify.
    :param output_file: Path to write the modified PDF to.
    :param metadata: Dictionary of metadata fields to set. Keys are the
        lowercase field names: title, author, subject, keywords, creator,
        producer, creationdate, moddate. `keywords` accepts a list (joined
        with ", ") or a string; dates accept `datetime`, PDF date strings,
        or ISO dates like '2026-09-04 12:30'.
    :param password: Password if the input file is encrypted.
    :return: Number of pages in the modified PDF.
    """
    normalized = _normalize_metadata(metadata)
    with _open_pdf(input_file, password) as pdf:
        _fill_metadata_defaults(pdf)
        for key, value in normalized.items():
            pdf.docinfo[key] = value
        _sync_xmp_metadata(pdf)
        # Keep the original lock: pikepdf decrypts on open, so a plain save
        # would silently write an unprotected file.
        pdf.save(output_file, encryption=pdf.is_encrypted)
        return len(pdf.pages)


def get_metadata(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    password: str | None = None,
) -> dict[str, str | datetime | None]:
    """Read the metadata of a PDF file, merging Info and XMP stores.

    XMP values win when present; otherwise Info values apply.

    :param input_file: PDF file to read metadata from.
    :param password: Password if the input file is encrypted.
    :return: Dictionary with title, author, subject, keywords, creator, and producer as
        strings ('' when absent), and creationdate/moddate as timezone-aware datetimes
        (None when absent, raw string when unparsable).
    """
    with _open_pdf(input_file, password) as pdf:
        info = {str(key): str(value) for key, value in pdf.docinfo.items()}
        extra = _read_xmp_metadata(pdf)

    def _text(field: str, info_key: str) -> str:
        if field in extra and extra[field] not in ("", None):
            value = extra[field]
            return value if isinstance(value, str) else str(value)
        return info.get(info_key, "")

    def _date(field: str, info_key: str) -> datetime | str | None:
        if field in extra and extra[field] not in ("", None):
            value = extra[field]
            if isinstance(value, datetime):
                return value
            try:
                return datetime.fromisoformat(str(value))
            except ValueError:
                return str(value)
        raw = info.get(info_key, "")
        if not raw:
            return None
        try:
            return parse_pdf_date(raw)
        except ValueError:
            return raw

    return {
        "title": _text("title", "/Title"),
        "author": _text("author", "/Author"),
        "subject": _text("subject", "/Subject"),
        "keywords": _text("keywords", "/Keywords"),
        "creator": _text("creator", "/Creator"),
        "producer": _text("producer", "/Producer"),
        "creationdate": _date("creationdate", "/CreationDate"),
        "moddate": _date("moddate", "/ModDate"),
    }


def clear_metadata(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    password: str | None = None,
) -> int:
    """Remove all metadata (Info dictionary and XMP packet) from a PDF file.

    An encrypted input stays encrypted with the same lock on the output.

    :param input_file: PDF file to clear.
    :param output_file: Path to write the cleared PDF to.
    :param password: Password if the input file is encrypted.
    :return: Number of pages in the cleared PDF.
    """
    with _open_pdf(input_file, password) as pdf:
        for key in list(pdf.docinfo.keys()):
            del pdf.docinfo[key]
        with contextlib.suppress(KeyError, AttributeError):
            del pdf.Root.Metadata
        # Keep the original lock (see set_metadata).
        pdf.save(output_file, encryption=pdf.is_encrypted)
        return len(pdf.pages)

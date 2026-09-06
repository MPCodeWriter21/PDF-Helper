# PDF-Helper

import io
import os
import sys
import ctypes
from pathlib import Path
from collections.abc import Sequence, Collection

import log21
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image
from pypdfium2 import PdfImage, PdfBitmap, PdfObject, PdfDocument

from .utils import normalize_page_numbers

__version__ = "0.5.0"

__all__ = [
    "bundle",
    "encrypt_pdf",
    "extract_text",
    "image_to_pdf",
    "list_fonts",
    "merge_pdfs",
    "pdf_to_image",
    "remove_pages",
    "set_metadata",
    "split_pdf",
    "watermark_pdf",
]


def bundle(
    input_files: Sequence[str | bytes | Path | os.PathLike[str] | io.BytesIO],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
) -> int:
    """Bundle multiple files together.

    :param input_files: List of files to bundle together. Each file can be a PDF or an
        image. Supported image formats are those supported by Pillow.
    :param output_stream: Output stream to write to.
    :return: Number of pages in the bundled PDF.
    """
    writer = PdfDocument.new()
    for input_file in input_files:
        log21.info(f"Adding {input_file}...")
        if isinstance(input_file, (str, bytes, Path, os.PathLike)):
            if str(input_file).lower().endswith(".pdf"):
                reader = PdfDocument(input_file)
                writer.import_pages(reader)
                reader.close()
            else:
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
                reader = PdfDocument(input_file)
                writer.import_pages(reader)
            except Exception:  # noqa: BLE001 -- input may be image bytes, not a PDF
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
    return len(writer)


def merge_pdfs(
    input_files: Sequence[str | Path | io.TextIOWrapper],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
) -> int:
    """Merge PDF files.

    :param input_files: List of PDF files to concatenate.
    :param output_stream: Output stream to write to.
    :return: Number of pages of the merged PDF.
    """
    writer = PdfDocument.new()
    for input_file in input_files:
        log21.info(f"Adding {input_file}...")
        reader = PdfDocument(input_file)
        writer.import_pages(reader)
    writer.save(output_stream)
    return len(writer)


def image_to_pdf(
    input_files: Sequence[str | bytes | Path | os.PathLike[str] | io.BytesIO],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
) -> int:
    """Convert images to a PDF file.

    :param input_files: List of images to convert.
    :param output_stream: Output stream to write to.
    :return: Number of pages in the output PDF
    """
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
    return len(writer)


def remove_pages(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    pages_to_remove: Collection[int],
    output_stream: str | Path | io.BytesIO | io.BufferedWriter,
) -> int:
    """Remove pages from a PDF file.

    :param input_file: PDF file to remove pages from.
    :param pages_to_remove: List of pages to remove. A one based collection of indices;
        negative numbers count back from the last page.
    :param output_stream: Output stream to write to.
    :return: Number of pages removed.
    """
    writer = PdfDocument.new()
    reader = PdfDocument(input_file)
    pages_to_remove = tuple(
        i - 1 for i in normalize_page_numbers(pages_to_remove, len(reader))
    )
    pages_to_add = [i for i in range(len(reader)) if i not in pages_to_remove]
    writer.import_pages(reader, pages_to_add)
    writer.save(output_stream, version=reader.get_version())
    writer.close()
    pages_removed = len(reader) - len(pages_to_add)
    reader.close()
    return pages_removed


def pdf_to_image(
    input_file: str | Path,
    output_directory: str | Path,
    pages_to_convert: Collection[int] | None = None,
    scale: int = 2,
) -> int:
    """Convert a PDF file to a series of images.

    :param input_file: PDF file to convert.
    :param output_directory: Directory to write images to.
    :param scale: Scale of each image.
    :return: Number of pages converted to image
    """
    if isinstance(input_file, str):
        input_file = Path(input_file)
    if isinstance(output_directory, str):
        output_directory = Path(output_directory)
    if not output_directory.exists():
        output_directory.mkdir(parents=True)

    pdf = pdfium.PdfDocument(input_file)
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
) -> str:
    """Extract text from a PDF file.

    :param input_file: PDF file to extract text from.
    :param pages_to_extract_from: Pages to extract text from. Negative numbers count
        back from the last page.
    :param max_number_of_characters: Maximum number of characters to extract in total.
    :param reverse_lines: Reverse the characters in each line (Useful for Persian text)
    :return: Extracted text.
    """
    pdf = pdfium.PdfDocument(input_file)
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


def split_pdf(
    input_file: str | Path,
    output_directory: str | Path,
    split_points: Collection[int] | None = None,
) -> int:
    """Split a PDF file into multiple files.

    :param input_file: PDF file to split.
    :param output_directory: Directory to write split files to.
    :param split_points: Pages to split. If None, splits every page into a separate
        file.
    :return: Number of pages split.
    """
    if isinstance(input_file, str):
        input_file = Path(input_file)
    if isinstance(output_directory, str):
        output_directory = Path(output_directory)
    if not output_directory.exists():
        output_directory.mkdir(parents=True)

    pdf = pdfium.PdfDocument(input_file)
    if split_points:
        split_points = normalize_page_numbers(split_points, len(pdf))
    else:
        split_points = range(1, len(pdf) - 1)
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


def _estimate_text_size(text: str, font_size: int) -> tuple[float, float]:
    """Roughly estimate vector watermark dimensions in PDF points.

    Only a fallback for placement when the true bounds cannot be measured.
    """
    return font_size * 0.6 * max(len(text), 1), float(font_size)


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


def _apply_image_opacity(image: Image.Image, opacity: float) -> Image.Image:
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
    font_size: int = 36,
    opacity: float = 0.2,
    rotation: float = -45.0,
    watermark_image: str | Path | io.BytesIO | None = None,
    image_scale: float = 0.5,
    pages: Collection[int] | None = None,
    font: str | Path | None = None,
) -> int:
    """Add a watermark to a PDF file.

    Exactly one of *watermark_text* (selectable vector text) or
    *watermark_image* (raster image overlay) must be given.

    :param input_file: PDF file to add watermark to.
    :param output_file: Path to write watermarked PDF file to.
    :param watermark_text: Text to use as a vector watermark.
    :param position: Position of watermark. One of 'center' or '50% 50%',
        'top-left' or '0% 0%', 'top-right' or '100% 0%', 'bottom-left' or
        '0% 100%', etc. You can also use absolute values like '100 100'.
        Note: The position is relative to the top-left of the watermark.
    :param font_size: Font size of a text watermark.
    :param opacity: Opacity of the watermark. Between 0.0 and 1.0.
    :param rotation: Rotation of the watermark in degrees.
    :param watermark_image: Image file to overlay as watermark.
    :param image_scale: Scale factor applied to the watermark image.
    :param pages: 1-based pages to watermark. None means all pages.
    :param font: Font for a text watermark: path to a .ttf/.otf file or an
        installed font name like 'Arial'. None uses built-in Helvetica.
    :return: Number of pages watermarked.
    """
    from .utils import parse_position

    has_text = watermark_text is not None and str(watermark_text) != ""
    has_image = watermark_image is not None and str(watermark_image) != ""
    if has_text == has_image:
        raise ValueError("Provide exactly one of watermark_text or watermark_image.")
    if not 0.0 <= opacity <= 1.0:
        raise ValueError("Opacity must be between 0.0 and 1.0.")
    if has_text and font_size <= 0:
        raise ValueError("Font size must be positive.")
    if has_image and image_scale <= 0:
        raise ValueError("Image scale must be positive.")

    alpha = round(opacity * 255)
    reader = PdfDocument(input_file)
    writer = PdfDocument.new()
    try:
        if pages is not None:
            pages = sorted(set(normalize_page_numbers(pages, len(reader))))
            if pages and pages[0] < 1:
                raise ValueError("Pages must be >= 1")
            if pages and pages[-1] > len(reader):
                raise ValueError(f"Page {pages[-1]} does not exist in `{input_file}`")
        writer.import_pages(reader)
        targets = set(pages) if pages is not None else None

        # Keep wrappers alive until the document is saved.
        owned: list = []

        if has_text:
            assert watermark_text is not None
            custom_font = None
            if font is not None:
                custom_font, font_keeper = _load_custom_font(
                    writer, _resolve_font_file(font)
                )
                owned.append(font_keeper)
            for i in range(len(writer)):
                if targets is not None and (i + 1) not in targets:
                    continue
                page = writer.get_page(i)
                try:
                    if custom_font is not None:
                        raw = pdfium_c.FPDFPageObj_CreateTextObj(
                            writer, custom_font, float(font_size)
                        )
                    else:
                        raw = pdfium_c.FPDFPageObj_NewTextObj(
                            writer, b"Helvetica", float(font_size)
                        )
                    if not raw:
                        raise ValueError("Could not create watermark text object.")
                    _watermark_set_text(raw, str(watermark_text))
                    pdfium_c.FPDFPageObj_SetFillColor(raw, 0, 0, 0, alpha)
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
                        box_w, box_h = _estimate_text_size(
                            str(watermark_text), font_size
                        )
                        pivot_x, pivot_y = box_w / 2, box_h / 2
                    page_w, page_h = page.get_size()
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
    return count


def encrypt_pdf(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    password: str,
    algorithm: str = "AES-256",
) -> int:
    """Encrypt a PDF file with a password.

    .. note:: This feature is planned for a future release and is not yet implemented.

    :param input_file: PDF file to encrypt.
    :param output_file: Path to write encrypted PDF to.
    :param password: Password to encrypt the PDF with.
    :param algorithm: Encryption algorithm to use. Default is 'AES-256'.
    :return: Number of pages in the encrypted PDF.
    """
    raise NotImplementedError(
        "Encryption feature is not yet implemented. It is planned for a future release."
    )


def set_metadata(
    input_file: str | Path | io.BytesIO | io.TextIOWrapper,
    output_file: str | Path,
    metadata: dict,
) -> int:
    """Set metadata on a PDF file.

    .. note:: This feature is planned for a future release and is not yet implemented.

    :param input_file: PDF file to modify.
    :param output_file: Path to write the modified PDF to.
    :param metadata: Dictionary of metadata fields to set.
    :return: Number of pages in the modified PDF.
    """
    raise NotImplementedError(
        "Metadata feature is not yet implemented. It is planned for a future release."
    )

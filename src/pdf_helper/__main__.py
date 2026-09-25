#!/usr/bin/env python3

# yapf: disable

import os
import sys
import tempfile
import importlib.util
from pathlib import Path
from collections.abc import Sequence

import log21
from log21.helper_types import Color, Secret

from . import (
    bundle,
    split_pdf,
    list_fonts,
    decrypt_pdf,
    encrypt_pdf,
    extract_text,
    get_metadata,
    pdf_to_image,
    remove_pages,
    set_metadata,
    watermark_pdf,
    clear_metadata,
    clear_watermark_pdf,
    replace_watermark_pdf,
)
from .utils import parse_pages
from .recipe import RecipeError, run_recipe, get_custom_recipe, list_custom_recipes
from .templates import get_template, list_templates

# yapf: ensable

PASSWORD_ENV = "PDF_HELPER_PASSWORD"
OWNER_PASSWORD_ENV = "PDF_HELPER_OWNER_PASSWORD"
PasswordSecret = Secret[str, PASSWORD_ENV, False]
OwnerPasswordSecret = Secret[str, OWNER_PASSWORD_ENV, False]


def bundle_entry_point(
    input_paths: Sequence[Path],
    output_path: Path,
    /,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Bundle multiple files into a single PDF file.

    :param input_paths: List of files to bundle. Can be PDF or image files.
    :param output_path: Path to write bundled PDF file to.
    :param password: Password for encrypted PDF inputs (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if len(input_paths) < 1:
        log21.critical('Must provide at least one input file.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if output_path.absolute() in (path.absolute() for path in input_paths):
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    for path in input_paths:
        if not path.exists():
            log21.critical(f'Input file `{path}` does not exist.')
            sys.exit(1)

    log21.info(f'Bundling {len(input_paths)} files to {output_path}...')
    try:
        bundle(
            input_paths,
            output_path,
            password.value if password is not None else None,
        )
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def remove_pages_entry_point(
    input_path: Path,
    output_path: Path,
    pages_to_remove: str,
    /,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Remove pages from a PDF file.

    :param input_path: Path to PDF file to remove pages from.
    :param output_path: Path to write PDF file to.
    :param pages_to_remove: Comma-separated list of pages to remove.
        Example: '1:5,7,9:11' (negative numbers count back from the last page)
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    try:
        pages_to_remove_ = parse_pages(pages_to_remove)
    except ValueError:
        log21.critical(f'Invalid pages string: `{pages_to_remove}`')
        sys.exit(1)

    log21.info(
        f'Removing {len(pages_to_remove_)} page' + (
            's: ' + ', '.join(str(page) for page in pages_to_remove_[:-1]) +
            ' and' if len(pages_to_remove_) > 2 else ':'
        ) + f' {pages_to_remove_[-1]} from `{input_path}`'
    )
    try:
        number_of_removed_pages = remove_pages(
            input_path,
            pages_to_remove_,
            output_path,
            password.value if password is not None else None,
        )
        log21.info(
            f'Removed {number_of_removed_pages} page' +
            ('s' if number_of_removed_pages > 1 else '') + '!'
        )
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)


def pdf_to_image_entry_point(
    input_path: Path,
    output_directory: Path,
    /,
    pages_to_convert: str | None = None,
    scale: int = 2,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Convert a PDF file to a series of images.

    :param input_path: Path to PDF file to convert.
    :param output_directory: Path to directory to write images to.
    :param pages_to_convert: Comma-separated list of pages to convert.
        Example: '1:5,7,9:11' (negative numbers count back from the last page)
    :param scale: Scale of each image.
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output directory.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_directory.exists() and not output_directory.is_dir():
        log21.critical(f'Output path `{output_directory}` is not a directory.')
        sys.exit(1)
    if output_directory.exists() and os.listdir(output_directory) and not force:
        log21.critical(f'Output directory `{output_directory}` already exists.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    pages_to_convert_ = None
    if pages_to_convert:
        try:
            pages_to_convert_ = parse_pages(pages_to_convert)
        except ValueError:
            log21.critical(f'Invalid pages string: `{pages_to_convert}`')
            sys.exit(1)
        log21.info(
            f'Converting {len(pages_to_convert_)} page' +
            ('s' if len(pages_to_convert_) > 2 else '') +
            f' from `{input_path}` to image...'
        )
    else:
        log21.info(f'Converting `{input_path}` to images...')

    try:
        pdf_to_image(
            input_path,
            output_directory,
            pages_to_convert_,
            scale,
            password.value if password is not None else None,
        )
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)
    log21.info('\rDone!')


def extract_text_entry_point(
    input_path: Path,
    /,
    output_path: Path | None = None,
    pages_to_extract_from: str | None = None,
    max_number_of_characters: int = -1,
    characters_to_split: int = 0,
    reverse_lines: bool = False,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Extract text from a PDF file.

    :param input_path: Path to PDF file to extract text from.
    :param output_path: Path to write extracted text to. (Writes to stdout if not
        provided)
    :param pages_to_extract_from: Pages to extract text from. Example: '1:5,7,9:11'
        (negative numbers count back from the last page)
    :param max_number_of_characters: Maximum number of characters to extract in total.
    :param characters_to_split: Create a new file if the number of characters in the
        extracted text exceeds this value.
    :param reverse_lines: Reverse the characters in each line (Useful for Persian text)
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path and output_path.exists() and not force:
        log21.critical(f'Output `{output_path}` already exists.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    pages_to_extract_from_ = None
    if pages_to_extract_from:
        try:
            pages_to_extract_from_ = parse_pages(pages_to_extract_from)
        except ValueError:
            log21.critical(f'Invalid pages string: `{pages_to_extract_from}`')
            sys.exit(1)
        log21.info(
            f'Extracting text from {len(pages_to_extract_from_)} page' +
            ('s' if len(pages_to_extract_from_) > 2 else '') +
            f' from `{input_path}`...'
        )
    else:
        log21.info(f'Extracting text from `{input_path}`...')

    try:
        text = extract_text(
            input_path,
            pages_to_extract_from_,
            max_number_of_characters,
            reverse_lines,
            password.value if password is not None else None,
        )
    except ValueError as e:
        log21.critical(str(e))
        sys.exit(1)
    if output_path:
        if not characters_to_split:
            with output_path.open('w', encoding='utf-8') as file:
                file.write(text)
            return
        i = 1
        stem = output_path.stem
        while len(text) > characters_to_split:
            output_path_ = output_path.with_name(stem + f'_{i}{output_path.suffix}')
            with output_path_.open('w', encoding='utf-8') as file:
                file.write(text[:characters_to_split])
            text = text[characters_to_split:]
            output_path = output_path_
            i += 1
        with output_path.open('w', encoding='utf-8') as file:
            file.write(text)
    else:
        print(text)
    log21.info('\rDone!')


def split_pdf_entry_point(
    input_path: Path,
    output_directory: Path,
    /,
    split_points: str | None = None,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Split a PDF file into multiple files.

    :param input_path: Path to PDF file to split.
    :param output_directory: Path to directory to write split files to.
    :param split_points: Comma-separated list of pages to split. Example: '5,7,9'
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output directory.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_directory.exists() and not output_directory.is_dir():
        log21.critical(f'Output path `{output_directory}` is not a directory.')
        sys.exit(1)
    if output_directory.exists() and os.listdir(output_directory) and not force:
        log21.critical(f'Output directory `{output_directory}` already exists.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    split_points_ = None
    if split_points:
        try:
            split_points_ = parse_pages(split_points)
        except ValueError:
            log21.critical(f'Invalid pages string: `{split_points}`')
            sys.exit(1)

    log21.info(f'Splitting `{input_path}`...')
    try:
        number_of_pdfs = split_pdf(
            input_path,
            output_directory,
            split_points_,
            password.value if password is not None else None,
        )
    except PermissionError as e:
        log21.critical(str(e))
        sys.exit(1)
    if number_of_pdfs > 1:
        log21.info(f'Split {input_path} to {number_of_pdfs} PDF files!')


def add_watermark_entry_point(
    input_path: Path,
    output_path: Path,
    watermark_text: str | None = None,
    /,
    position: str = 'center',
    font_size: int | str = 36,
    opacity: float = 0.2,
    rotation: float = -45.0,
    watermark_image: Path | None = None,
    image_scale: float = 0.5,
    pages: str | None = None,
    font: str | None = None,
    color: Color | None = None,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Add a watermark to a PDF file.

    :param input_path: Path to PDF file to add watermark to.
    :param output_path: Path to write watermarked PDF file to.
    :param watermark_text: Text for a selectable vector watermark (exactly
        one of this or watermark_image). RTL text (Persian/Arabic)
        is shaped into visual order.
    :param position: Position of watermark. One of 'center' or '50% 50%', 'top-left' or
        '0% 0%', 'top-right' or '100% 0%', 'bottom-left' or '0% 100%', etc.
        You can also use absolute values like '100 100'.
        Negative numbers count back from the end edge, so '0 -5%' means the
        left edge and 5% away from the bottom.
        Note: The position is relative to the top-left of the watermark.
    :param font_size: Font size of watermark text in points, or a percent
        string like '50%'. A percent scales the text so its width spans that
        fraction of the page extent along the watermark direction ('50%' with
        rotation=0 is half the page width), resolved per page.
    :param opacity: Opacity of watermark. Between 0.0 and 1.0.
    :param rotation: Rotation of watermark in degrees.
    :param watermark_image: Image file to overlay as watermark.
    :param image_scale: Scale factor applied to the watermark image.
    :param pages: Comma-separated list of 1-based pages to watermark.
        Example: '1:5,7,9:11' (negative numbers count back from the last page). All pages when omitted.
    :param font: Font for a text watermark: path to a .ttf/.otf file or an
        installed font name like 'Vazirmatn Regular'. Arial when installed,
        else built-in Helvetica (Latin only), when omitted.
    :param color: Text color: CSS name ('red'), hex ('#ff0000'), or RGB
        tuple ('255,0,0'). Black when omitted.
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    pages_ = None
    if pages:
        try:
            pages_ = parse_pages(pages)
        except ValueError:
            log21.critical(f'Invalid pages string: `{pages}`')
            sys.exit(1)

    log21.info(f'Adding watermark to `{input_path}`...')
    try:
        number_of_pages = watermark_pdf(
            input_path, output_path, watermark_text, position, font_size, opacity,
            rotation, watermark_image=watermark_image, image_scale=image_scale,
            pages=pages_, font=font, color=color,
            password=password.value if password is not None else None,
        )
        log21.info(
            f'Added watermark to {number_of_pages} page' +
            ('s' if number_of_pages > 1 else '') + '!'
        )
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def clear_watermark_entry_point(
    input_path: Path,
    output_path: Path,
    /,
    text: str | None = None,
    pages: str | None = None,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Remove watermarks from a PDF file.

    :param input_path: Path to PDF file to clear watermarks from.
    :param output_path: Path to write cleared PDF file to.
    :param text: Optional text filter for unmarked text objects. Marked
        (pdf-helper) watermarks are always removed; matching foreign text
        is stripped too (best effort, use carefully).
    :param pages: Comma-separated list of 1-based pages to clear.
        Example: '1:5,7,9:11'. All pages when omitted.
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    pages_ = None
    if pages:
        try:
            pages_ = parse_pages(pages)
        except ValueError:
            log21.critical(f'Invalid pages string: `{pages}`')
            sys.exit(1)

    log21.info(f'Clearing watermarks on `{input_path}`...')
    try:
        removed = clear_watermark_pdf(
            input_path, output_path, text, pages_,
            password.value if password is not None else None,
        )
        log21.info(f'Removed {removed} watermark(s).')
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except ValueError as e:
        log21.critical(str(e))
        sys.exit(1)


def replace_watermark_entry_point(
    input_path: Path,
    output_path: Path,
    watermark_text: str | None = None,
    /,
    position: str = 'center',
    font_size: int | str = 36,
    opacity: float = 0.2,
    rotation: float = -45.0,
    watermark_image: Path | None = None,
    image_scale: float = 0.5,
    pages: str | None = None,
    font: str | None = None,
    color: Color | None = None,
    remove_text: str | None = None,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Replace watermarks: clear old ones, then add new ones (see both).

    Provide exactly one of watermark_text or watermark_image for the new
    watermark; remove_text filters which old text to strip (marked
    watermarks are always removed).

    :param input_path: Path to PDF file to replace watermarks on.
    :param output_path: Path to write PDF file to.
    :param watermark_text: Text to use as the new watermark. RTL text
        (Persian/Arabic) is shaped into visual order.
    :param position: Position of watermark. One of 'center' or '50% 50%', 'top-left' or
        '0% 0%', 'top-right' or '100% 0%', 'bottom-left' or '0% 100%', etc.
        You can also use absolute values like '100 100'.
        Negative numbers count back from the end edge, so '0 -5%' means the
        left edge and 5% away from the bottom.
        Note: The position is relative to the top-left of the watermark.
    :param font_size: Font size of watermark text in points, or a percent
        string like '50%'. A percent scales the text so its width spans that
        fraction of the page extent along the watermark direction ('50%' with
        rotation=0 is half the page width), resolved per page.
    :param opacity: Opacity of watermark. Between 0.0 and 1.0.
    :param rotation: Rotation of watermark in degrees.
    :param watermark_image: Image file to overlay as watermark.
    :param image_scale: Scale factor applied to the watermark image.
    :param pages: Comma-separated list of 1-based pages.
        Example: '1:5,7,9:11'. All pages when omitted.
    :param font: Font for a text watermark: path to a .ttf/.otf file or an
        installed font name like 'Vazirmatn Regular'. Arial when installed,
        else built-in Helvetica (Latin only), when omitted.
    :param color: Text color: CSS name ('red'), hex ('#ff0000'), or RGB
        tuple ('255,0,0'). Black when omitted.
    :param remove_text: Text filter for old unmarked text watermarks.
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    pages_ = None
    if pages:
        try:
            pages_ = parse_pages(pages)
        except ValueError:
            log21.critical(f'Invalid pages string: `{pages}`')
            sys.exit(1)

    log21.info(f'Replacing watermarks on `{input_path}`...')
    try:
        number_of_pages = replace_watermark_pdf(
            input_path, output_path, watermark_text, position, font_size, opacity,
            rotation, watermark_image=watermark_image, image_scale=image_scale,
            pages=pages_, font=font, color=color, remove_text=remove_text,
            password=password.value if password is not None else None,
        )
        log21.info(
            f'Replaced watermarks on {number_of_pages} page' +
            ('s' if number_of_pages > 1 else '') + '!'
        )
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def list_fonts_entry_point(
    query: str | None = None,
    /,
    verbose: bool = False
) -> None:
    """List installed fonts usable with the watermark --font option.

    :param query: Optional case-insensitive filter matched against the font name and
        file name.
    :param verbose: Print verbose output.
    """
    if verbose:
        log21.basic_config(level=log21.INFO)

    fonts = list_fonts(query)
    if not fonts:
        print('No installed fonts found.')
        if query:
            print(f'Nothing matched query `{query}`.')
        return
    log21.info('Installed fonts:\n')
    for name, path in fonts:
        print(f'  {name}')
        print(f'    {path}')
    log21.info(f'\n{len(fonts)} font(s). Use the name or path with --font.')


def run_recipe_entry_point(
    recipe_path: Path | None = None,
    /,
    builtin: str | None = None,
    custom: str | None = None,
    input: list[Path] | None = None,
    output: Path | None = None,
    defines: list[str] | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Run a PDF recipe file, a built-in recipe, or a custom recipe.

    :param recipe_path: Path to a YAML recipe file.
    :param builtin: Name of a built-in recipe template (see recipe generate).
    :param custom: Name of a custom recipe from the custom recipes directory
        (~/.local/pdf-helper/recipes, see PDF_HELPER_RECIPES_DIR).
    :param input: Main input file(s), bound to the {input} placeholder. Repeat for
        multiple files; a bare {input} in a step list then expands to every file.
    :param output: Main output file, bound to the {output} placeholder.
    :param defines: Extra key=value bindings for {placeholders} in the recipe. Repeat
        the flag for multiple bindings.
    :param force: Force overwrite of output files.
    :param verbose: Print verbose output.
    """
    if verbose:
        log21.basic_config(level=log21.INFO)

    bindings: dict[str, str | list[str]] = {}
    if input is not None:
        picked = [input] if isinstance(input, Path) else list(input)
        paths = [str(item) for item in picked]
        bindings['input'] = paths[0] if len(paths) == 1 else paths
    if output is not None:
        bindings['output'] = str(output)
    for define in defines or []:
        if '=' not in define:
            log21.critical(
                f'Invalid --defines value `{define}`: expected KEY=VALUE.'
            )
            sys.exit(1)
        key, _, value = define.partition('=')
        key = key.strip()
        if not key:
            log21.critical(
                f'Invalid --defines value `{define}`: expected KEY=VALUE.'
            )
            sys.exit(1)
        bindings[key] = value

    if force:
        os.environ['PDF_HELPER_RECIPE_FORCE'] = '1'

    temp_recipe = None
    try:
        if builtin is not None:
            try:
                yaml_content = get_template(builtin)
            except KeyError:
                log21.critical(f'Unknown built-in recipe: `{builtin}`')
                print('\nAvailable built-in recipes:')
                for name, desc in list_templates():
                    print(f'  {name}  - {desc}')
                sys.exit(1)
            with tempfile.NamedTemporaryFile(
                mode='w', suffix='.yaml', delete=False, encoding='utf-8'
            ) as temp_file:
                temp_file.write(yaml_content)
                temp_recipe = temp_file.name
            run_recipe(temp_recipe, bindings)
        elif custom is not None:
            try:
                custom_path = get_custom_recipe(custom)
            except RecipeError as e:
                log21.critical(str(e))
                sys.exit(1)
            run_recipe(custom_path, bindings)
        else:
            if recipe_path is None:
                log21.critical('Provide a recipe file, --builtin <name>, or --custom <name>.')
                sys.exit(1)
            if not recipe_path.exists():
                log21.critical(f'Recipe file `{recipe_path}` does not exist.')
                sys.exit(1)
            run_recipe(recipe_path, bindings)
    except RecipeError as e:
        log21.critical(str(e))
        sys.exit(1)
    except Exception as e:  # noqa: BLE001 -- report any recipe failure, then exit
        log21.critical(f'Unexpected error: {e.__class__.__name__}: {e}')
        sys.exit(1)
    finally:
        if temp_recipe is not None:
            Path(temp_recipe).unlink(missing_ok=True)


def generate_recipe_entry_point(
    template_name: str | None = None,
    output_path: Path | None = None,
    /,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Generate a template recipe file.

    :param template_name: Name of the template to generate. Omitted: list all available
        templates instead.
    :param output_path: Path to write the generated recipe to (stdout when omitted).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if verbose:
        log21.basic_config(level=log21.INFO)

    if template_name is None:
        templates = list_templates()
        log21.info('Available recipe templates:\n')
        for name, desc in templates:
            print(f'  {name}')
            print(f'    {desc}')
        customs = list_custom_recipes()
        if customs:
            print('\nCustom recipes:')
            for name, path in customs:
                print(f'  {name}')
                print(f'    {path}')
        log21.info('\nUsage: pdf-helper recipe generate <template_name> [output_path]')
        return

    try:
        yaml_content = get_template(template_name)
    except KeyError:
        log21.critical(f'Unknown template: `{template_name}`')
        print('\nAvailable templates:')
        for name, desc in list_templates():
            print(f'  {name}  - {desc}')
        sys.exit(1)

    if output_path is None:
        print(yaml_content)
    else:
        if output_path.exists() and not force:
            log21.critical(f'Output file `{output_path}` already exists. '
                           'Use --force to overwrite.')
            sys.exit(1)
        output_path.write_text(yaml_content, encoding='utf-8')
        log21.info(f'Generated recipe template at `{output_path}`')


def show_metadata_entry_point(
    input_paths: Sequence[Path],
    /,
    password: PasswordSecret | None = None,
    verbose: bool = False
) -> None:
    """Show the metadata of one or more PDF files.

    :param input_paths: Paths to the PDF files to inspect.
    :param password: Password for encrypted PDF inputs (or PDF_HELPER_PASSWORD).
    :param verbose: Print verbose output.
    """
    if verbose:
        log21.basic_config(level=log21.INFO)

    failed = False
    for index, input_path in enumerate(input_paths):
        if not input_path.exists():
            log21.error(f'Input file `{input_path}` does not exist.')
            failed = True
            continue
        if index > 0:
            print()
        print(f'{input_path}:')
        try:
            metadata = get_metadata(
                input_path, password.value if password is not None else None
            )
        except (ValueError, RuntimeError, ImportError) as e:
            log21.error(str(e))
            failed = True
            continue
        shown = False
        for field in (
            'title', 'author', 'subject', 'keywords', 'creator', 'producer',
            'creationdate', 'moddate',
        ):
            value = metadata[field]
            if value is None or value == '':
                continue
            if hasattr(value, 'isoformat'):
                value = value.isoformat()
            print(f'  {field}: {value}')
            shown = True
        if not shown:
            print('  No metadata set.')
    if failed:
        sys.exit(1)


def edit_metadata_entry_point(
    input_path: Path,
    output_path: Path,
    /,
    title: str | None = None,
    author: str | None = None,
    subject: str | None = None,
    keywords: str | None = None,
    creator: str | None = None,
    producer: str | None = None,
    creation_date: str | None = None,
    modification_date: str | None = None,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Set metadata fields on a PDF file.

    Only the given fields are modified.

    :param input_path: Path to PDF file to modify.
    :param output_path: Path to write the modified PDF file to.
    :param title: Title to set.
    :param author: Author to set.
    :param subject: Subject to set.
    :param keywords: Keywords to set.
    :param creator: Creator to set.
    :param producer: Producer to set.
    :param creation_date: Creation date to set (PDF date string).
    :param modification_date: Modification date to set (PDF date string).
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    metadata = {
        key: value
        for key, value in (
            ('title', title),
            ('author', author),
            ('subject', subject),
            ('keywords', keywords),
            ('creator', creator),
            ('producer', producer),
            ('creationdate', creation_date),
            ('moddate', modification_date),
        )
        if value is not None
    }
    if not metadata:
        log21.critical('Nothing to set: provide at least one metadata flag.')
        sys.exit(1)
    log21.info(f'Setting metadata on `{input_path}`...')
    try:
        number_of_pages = set_metadata(
            input_path,
            output_path,
            metadata,
            password.value if password is not None else None,
        )
        log21.info(f'Set metadata on {number_of_pages} page(s).')
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def clear_metadata_entry_point(
    input_path: Path,
    output_path: Path,
    /,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Remove all metadata from a PDF file.

    :param input_path: Path to PDF file to clear.
    :param output_path: Path to write the cleared PDF file to.
    :param password: Password if the input file is encrypted (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    log21.info(f'Clearing metadata on `{input_path}`...')
    try:
        number_of_pages = clear_metadata(
            input_path,
            output_path,
            password.value if password is not None else None,
        )
        log21.info(f'Cleared metadata on {number_of_pages} page(s).')
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def encrypt_entry_point(
    input_path: Path,
    output_path: Path,
    /,
    password: PasswordSecret | None = None,
    owner_password: OwnerPasswordSecret | None = None,
    algorithm: str = 'AES-256',
    input_password: Secret[str, None, False] | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Encrypt a PDF file with a password.

    :param input_path: Path to PDF file to encrypt.
    :param output_path: Path to write encrypted PDF file to.
    :param password: User password that opens the file (or PDF_HELPER_PASSWORD). May be
        omitted for an owner-only lock (openable by anyone, editable by the owner).
    :param owner_password: Owner password with full control, e.g. lifting editing
        restrictions in Acrobat-style readers (or PDF_HELPER_OWNER_PASSWORD). Defaults
        to the user password.
    :param algorithm: One of AES-256, AES-128, RC4.
    :param input_password: Password if the input file itself is encrypted (flag only, no
        environment fallback).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    user_password = password.value if password is not None else None
    owner = owner_password.value if owner_password is not None else None
    if not user_password and not owner:
        log21.critical(
            'Provide a password with --password (or PDF_HELPER_PASSWORD). '
            'An owner-only lock needs --owner-password.'
        )
        sys.exit(1)
    input_pw = input_password.value if input_password is not None else None
    log21.info(f'Encrypting `{input_path}`...')
    try:
        number_of_pages = encrypt_pdf(
            input_path, output_path, user_password or "", owner, algorithm,
            input_password=input_pw,
        )
        log21.info(f'Encrypted {number_of_pages} page(s).')
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def decrypt_entry_point(
    input_path: Path,
    output_path: Path,
    /,
    password: PasswordSecret | None = None,
    force: bool = False,
    verbose: bool = False
) -> None:
    """Decrypt a PDF file with its user or owner password.

    :param input_path: Path to encrypted PDF file to decrypt.
    :param output_path: Path to write decrypted PDF file to.
    :param password: User or owner password (or PDF_HELPER_PASSWORD).
    :param force: Force overwrite of output file.
    :param verbose: Print verbose output.
    """
    if not input_path.exists():
        log21.critical(f'Input file `{input_path}` does not exist.')
        sys.exit(1)
    if output_path.exists() and not force:
        log21.critical('Output file already exists.')
        sys.exit(1)
    if input_path.absolute() == output_path.absolute():
        log21.critical('Input and output files cannot be the same.')
        sys.exit(1)
    if verbose:
        log21.basic_config(level=log21.INFO)

    user_password = password.value if password is not None else None
    if not user_password:
        log21.critical('Provide a password with --password or PDF_HELPER_PASSWORD.')
        sys.exit(1)
    log21.info(f'Decrypting `{input_path}`...')
    try:
        number_of_pages = decrypt_pdf(input_path, output_path, user_password)
        log21.info(f'Decrypted {number_of_pages} page(s).')
    except PermissionError:
        log21.critical(
            f'Cannot write to output file `{output_path}`.\n'
            'Check the file permissions and close any applications that may be using '
            'the file, then try again.'
        )
        sys.exit(1)
    except (ValueError, ImportError) as e:
        log21.critical(str(e))
        sys.exit(1)


def version_info() -> str:
    """One-line version summary for --version and bug reports."""
    from . import __version__

    parts = [f"pdf-helper {__version__}", f"Python {sys.version.split()[0]}"]
    for module_name in ("pypdfium2", "pikepdf", "PIL", "log21"):
        try:
            module = importlib.import_module(module_name)
            version = getattr(module, "__version__", None) or "unknown"
        except ImportError:
            version = "not installed"
        parts.append(f"{module_name} {version}")
    return ", ".join(parts)


def main() -> None:
    try:
        if sys.platform == 'win32':
            import msvcrt
            msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
        log21.basic_config(level=log21.ERROR)
        log21.argumentify(
            {
                '_help': 'Everyday PDF tasks: bundle, split, watermark, '
                'convert, encrypt, and more.',
                'bundle': bundle_entry_point,
                'remove-pages': remove_pages_entry_point,
                'to-image': pdf_to_image_entry_point,
                'watermark': {
                    '_help': 'Add, clear, or replace PDF watermarks.',
                    'add': add_watermark_entry_point,
                    'clear': clear_watermark_entry_point,
                    'replace': replace_watermark_entry_point,
                },
                'list-fonts': list_fonts_entry_point,
                'extract-text': extract_text_entry_point,
                'split': split_pdf_entry_point,
                'recipe': {
                    '_help': 'Run or generate PDF recipes.',
                    'run': run_recipe_entry_point,
                    'generate': generate_recipe_entry_point,
                },
                'encrypt': encrypt_entry_point,
                'decrypt': decrypt_entry_point,
                'metadata': {
                    '_help': 'Show, clear, or edit PDF metadata.',
                    'show': show_metadata_entry_point,
                    'clear': clear_metadata_entry_point,
                    'edit': edit_metadata_entry_point,
                },
            },
            mutually_exclusive={
                'recipe.run': [
                    {
                        'names': ['recipe_path', 'builtin', 'custom'],
                        'required': True,
                    }
                ]
            },
            common={
                'force': False,
                'verbose': False,
            },
            version={"version": version_info(), "format": "{version}"},
        )
    except KeyboardInterrupt:
        log21.critical('\nKeyboardInterrupt: Exiting...')
        sys.exit(1)


if __name__ == '__main__':
    main()

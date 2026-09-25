# yapf: disable

import os
import re
import shutil
from pathlib import Path

import yaml
import log21
import pypdfium2 as pdfium
from pypdfium2 import PdfImage, PdfBitmap, PdfDocument

from . import (
    bundle as _bundle,
    split_pdf as _split_pdf,
    decrypt_pdf as _decrypt_pdf,
    encrypt_pdf as _encrypt_pdf,
    extract_text as _extract_text,
    pdf_to_image as _pdf_to_image,
    remove_pages as _remove_pages,
    set_metadata as _set_metadata,
    watermark_pdf as _watermark_pdf,
    clear_metadata as _clear_metadata,
    _require_pillow,
    clear_watermark_pdf as _clear_watermark_pdf,
    replace_watermark_pdf as _replace_watermark_pdf,
)
from .utils import parse_pages

# yapf: enable


class RecipeError(Exception):
    pass


def custom_recipes_dir() -> Path:
    """Directory holding user-level custom recipes.

    Overridable with the PDF_HELPER_RECIPES_DIR environment variable.
    """
    override = os.environ.get("PDF_HELPER_RECIPES_DIR")
    if override:
        return Path(override)
    return Path.home() / ".local" / "pdf-helper" / "recipes"


def list_custom_recipes() -> list[tuple[str, Path]]:
    """List (name, path) pairs of custom recipes in `custom_recipes_dir()`."""
    directory = custom_recipes_dir()
    if not directory.is_dir():
        return []
    found: dict[str, Path] = {}
    for suffix in (".yaml", ".yml"):
        for path in sorted(directory.glob(f"*{suffix}")):
            found.setdefault(path.stem, path)
    return sorted(found.items())


def get_custom_recipe(name: str) -> Path:
    """Resolve a custom recipe name to its file in `custom_recipes_dir()`.

    :raises RecipeError: If no custom recipe with that name exists.
    """
    stem = name.strip()
    for suffix in (".yaml", ".yml"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    for recipe_name, path in list_custom_recipes():
        if recipe_name.lower() == stem.lower():
            return path
    available = ", ".join(name for name, _ in list_custom_recipes())
    raise RecipeError(
        f"Unknown custom recipe: {name!r} "
        f"(looked in {custom_recipes_dir()})."
        + (f" Available: {available}." if available else " Directory is empty.")
    )


def _parameter_names(recipe: dict) -> tuple[list[str], dict[str, str]]:
    """Split a recipe's 'parameters' into (required names, {name: default})."""
    names: list[str] = []
    defaults: dict[str, str] = {}
    declared = recipe.get("parameters", [])
    if not declared:
        return names, defaults
    if not isinstance(declared, list):
        raise RecipeError(
            "'parameters' must be a list of names or 'name: default' mappings"
        )
    for item in declared:
        if isinstance(item, str):
            names.append(item)
        elif (
            isinstance(item, dict)
            and len(item) == 1
            and isinstance(next(iter(item.values())), (str, int, float, bool))
        ):
            name, default = next(iter(item.items()))
            names.append(name)
            defaults[name] = str(default)
        else:
            raise RecipeError(
                "'parameters' entries must be names or single 'name: default' mappings"
            )
    return names, defaults


def _load(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        recipe = yaml.safe_load(f)
    if not isinstance(recipe, dict) or "steps" not in recipe:
        raise RecipeError("Recipe must contain a 'steps' list")
    return recipe


class Context:
    def __init__(self, recipe: dict, bindings: dict | None = None) -> None:
        self.recipe = recipe
        self.settings = recipe.get("settings", {})
        self.outputs: dict[str, str] = {}
        self.resolved_inputs: dict[str, object] = {}
        self.bindings: dict[str, str | list[str]] = {
            str(key): (
                [str(item) for item in val]
                if isinstance(val, (list, tuple))
                else str(val)
            )
            for key, val in (bindings or {}).items()
        }
        self._resolve_inputs()
        self._validate_parameters()

    def _validate_parameters(self) -> None:
        names, defaults = _parameter_names(self.recipe)
        if not names and not defaults:
            return
        bindings = {**defaults, **self.bindings}
        self.bindings = bindings
        missing = [name for name in names if name not in bindings]
        if missing:
            raise RecipeError(
                "Recipe requires parameters not provided: "
                + ", ".join(f"{{{name}}}" for name in missing)
            )
        for name in self.bindings:
            if name not in names and name not in ("input", "output"):
                log21.warning(
                    f"Binding '{name}' is not declared in 'parameters'; "
                    "it will only apply if a step references it."
                )

    def _resolve_inputs(self) -> None:
        for name, spec in self.recipe.get("inputs", {}).items():
            if isinstance(spec, dict):
                if "env" in spec:
                    value = os.environ.get(spec["env"])
                    if not value and "prompt" in spec:
                        value = input(f"{spec['prompt']}: ")
                    self.resolved_inputs[name] = value or ""
                else:
                    self.resolved_inputs[name] = spec
            else:
                self.resolved_inputs[name] = spec

    #: Path attributes usable as {binding.attr} in placeholders.
    PATH_ATTRS = ("stem", "name", "suffix", "parent")

    def _substitute_once(self, value: str) -> str:
        """One round of placeholder substitution (no fixpoint, no checks).

        Substitutes simultaneously in a single pass so interdependent bindings cannot
        cancel each other out mid-round.
        """
        if "{temp_dir}" in value:
            td = self.settings.get("temp_dir", "./.recipe-tmp")
            value = value.replace("{temp_dir}", td)

        def _field(match: re.Match) -> str:
            name, attr = match.group(1), match.group(2)
            if name not in self.bindings:
                return match.group(0)
            bound = self.bindings[name]
            if isinstance(bound, list):
                raise RecipeError(
                    f"Placeholder '{{{name}}}' holds {len(bound)} inputs and only "
                    f"expands as a bare '{{{name}}}' inside a list (e.g. bundle "
                    "'inputs:'). It cannot be embedded in a longer string."
                )
            if attr is not None:
                if attr not in self.PATH_ATTRS:
                    raise RecipeError(
                        f"Unknown placeholder attribute '{{{name}.{attr}}}': "
                        f"expected one of {', '.join(self.PATH_ATTRS)}."
                    )
                return str(getattr(Path(bound), attr))
            return bound

        return re.sub(
            r"\{([A-Za-z_][A-Za-z0-9_]*)(?:\.([A-Za-z_][A-Za-z0-9_]*))?\}",
            _field,
            value,
        )

    def resolve(self, value: object) -> object:
        if isinstance(value, str):
            bare = re.fullmatch(
                r"\{([A-Za-z_][A-Za-z0-9_]*)(?:\.([A-Za-z_][A-Za-z0-9_]*))?\}",
                value,
            )
            if bare is not None:
                name, attr = bare.group(1), bare.group(2)
                bound = self.bindings.get(name)
                if isinstance(bound, list):
                    if attr is not None:
                        raise RecipeError(
                            f"Placeholder '{{{name}.{attr}}}' needs a single file, "
                            f"but '{name}' holds {len(bound)} inputs. Pass one "
                            f"--input for path attributes, or reference '{name}' "
                            "bare inside a list."
                        )
                    return list(bound)
            # Defaults may reference other placeholders, so substitute to a
            # fixpoint; leftovers are reported below.
            for _ in range(10):
                updated = self._substitute_once(value)
                if updated == value:
                    break
                value = updated
            else:
                raise RecipeError(f"Circular placeholder reference in {value!r}.")
            known = (
                {"input", "output"}
                | set(self.bindings)
                | set(_parameter_names(self.recipe)[0])
            )
            for name in re.findall(
                r"\{([A-Za-z_][A-Za-z0-9_]*)(?:\.[A-Za-z_][A-Za-z0-9_]*)?\}", value
            ):
                if name in known:
                    raise RecipeError(
                        f"Placeholder '{{{name}}}' has no value: pass it with "
                        "--input/--output/--defines or declare it in 'parameters'."
                    )
            return value
        if isinstance(value, dict):
            if "step" in value:
                base = self.outputs.get(value["step"])
                if base is None:
                    raise RecipeError(f"Step '{value['step']}' has no tracked output")
                if "file" in value:
                    return str(Path(base) / value["file"])
                return base
            if "input" in value:
                name = value["input"]
                if name not in self.resolved_inputs:
                    raise RecipeError(f"Input '{name}' is not defined")
                return self.resolved_inputs[name]
            if "path" in value:
                value["path"] = self.resolve(value["path"])
            return value
        if isinstance(value, list):
            resolved: list = []
            for item in value:
                item_resolved = self.resolve(item)
                if isinstance(item_resolved, list):
                    resolved.extend(item_resolved)
                else:
                    resolved.append(item_resolved)
            return resolved
        return value

    def ensure_parent(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    def cleanup(self) -> None:
        if self.settings.get("cleanup_temp"):
            log21.info("Cleaning up temporary files...")
            td = self.settings.get("temp_dir")
            if td and os.path.isdir(td):
                try:
                    shutil.rmtree(td, ignore_errors=False)
                except PermissionError as ex:
                    log21.warning(f"Could not remove temp directory '{td}': {ex}")


# Handlers


def _handle_bundle(ctx: Context, step: dict) -> str:
    inputs = step.get("inputs", [])
    output = ctx.resolve(step["output"])
    password = ctx.resolve(step.get("password"))
    ctx.ensure_parent(output)

    has_page_selection = any(isinstance(s, dict) and "pages" in s for s in inputs)

    if not has_page_selection:
        resolved: list = []
        for item in inputs:
            item_resolved = ctx.resolve(item)
            if isinstance(item_resolved, list):
                # A bare '{name}' expands an array binding (run_recipe already
                # flattens these; this covers direct handler calls too).
                resolved.extend(item_resolved)
            else:
                resolved.append(item_resolved)
        log21.info(f"Bundling {len(resolved)} files...")
        _bundle(resolved, output, password)
        return output

    writer = PdfDocument.new()
    for spec in inputs:
        if isinstance(spec, str):
            path = ctx.resolve(spec)
            log21.info(f"Adding '{path}' (all pages)...")
            _import_into_writer(writer, path, password)
        elif isinstance(spec, dict):
            path = ctx.resolve(spec["path"])
            if isinstance(path, list):
                raise RecipeError(
                    "Bundle 'path' must be a single file, but "
                    f"'{spec['path']}' expanded to {len(path)} inputs. Reference "
                    "array inputs as bare items of 'inputs:' instead."
                )
            pages_spec = spec.get("pages")
            if pages_spec and str(path).lower().endswith(".pdf"):
                from .utils import normalize_page_numbers

                if isinstance(pages_spec, str):
                    pages = parse_pages(pages_spec)
                else:
                    pages = list(pages_spec)
                log21.info(f"Adding '{path}' pages {pages}...")
                reader = PdfDocument(path, password)
                pages_zero = [p - 1 for p in normalize_page_numbers(pages, len(reader))]
                writer.import_pages(reader, pages_zero)
                reader.close()
            else:
                log21.info(f"Adding '{path}'...")
                _import_into_writer(writer, path, password)
        else:
            raise RecipeError(f"Invalid bundle input: {spec}")

    writer.save(output)
    count = len(writer)
    writer.close()
    log21.info(f"Bundled {count} pages to {output}")
    return output


def _import_into_writer(
    writer: PdfDocument, path: str, password: str | None = None
) -> None:
    if str(path).lower().endswith(".pdf"):
        reader = PdfDocument(path, password)
        writer.import_pages(reader)
        reader.close()
    else:
        _require_pillow()
        from PIL import Image

        image = Image.open(path)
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


def _handle_remove_pages(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    pages = step.get("pages_to_remove", [])
    output = ctx.resolve(step["output"])
    password = ctx.resolve(step.get("password"))
    ctx.ensure_parent(output)
    if isinstance(pages, str):
        pages = parse_pages(pages)
    log21.info(f"Removing pages {pages} from '{input_file}'...")
    _remove_pages(input_file, pages, output, password)
    return output


def _handle_split(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output_dir = ctx.resolve(step.get("output_dir", "."))
    prefix = step.get("output_prefix", "")
    split_points = step.get("split_points")
    password = ctx.resolve(step.get("password"))

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    log21.info(f"Splitting '{input_file}'...")
    _split_pdf(input_file, output_dir, split_points, password)

    if prefix:
        out = Path(output_dir)
        stem = Path(input_file).stem
        for f in sorted(out.glob(f"{stem}_part_*.pdf")):
            new = out / f.name.replace(f"{stem}_part_", prefix)
            f.rename(new)

    return str(output_dir)


def _handle_to_image(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    pages = step.get("pages")
    scale = step.get("scale", 2)
    password = ctx.resolve(step.get("password"))

    pages_parsed = parse_pages(pages) if isinstance(pages, str) else pages

    Path(output).mkdir(parents=True, exist_ok=True)
    log21.info(f"Converting '{input_file}' to images...")
    _pdf_to_image(input_file, output, pages_parsed, scale, password)
    return str(output)


def _handle_extract_text(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    pages = step.get("pages")
    max_chars = step.get("max_characters", -1)
    reverse = step.get("reverse_lines", False)
    password = ctx.resolve(step.get("password"))

    pages_parsed = parse_pages(pages) if isinstance(pages, str) else pages

    ctx.ensure_parent(output)
    log21.info(f"Extracting text from '{input_file}'...")
    text = _extract_text(input_file, pages_parsed, max_chars, reverse, password)
    with open(output, "w", encoding="utf-8") as f:
        f.write(text)
    return str(output)


def _handle_watermark(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    text = step.get("text")
    image = step.get("image")
    if image is not None:
        image = ctx.resolve(image)
    position = step.get("position", "center")
    opacity = step.get("opacity", 0.1)
    rotation = step.get("rotation", 45.0)
    font_size = step.get("font_size", 36)
    image_scale = step.get("image_scale", 1.0)
    pages_spec = step.get("pages")
    pages = parse_pages(pages_spec) if isinstance(pages_spec, str) else pages_spec

    font = step.get("font")
    if font is not None:
        font = ctx.resolve(font)
    color = step.get("color")
    if color is not None:
        color = ctx.resolve(color)
    password = ctx.resolve(step.get("password"))

    ctx.ensure_parent(output)
    log21.info(f"Adding watermark to '{input_file}'...")
    _watermark_pdf(
        input_file,
        output,
        text,
        position,
        font_size,
        opacity,
        rotation,
        watermark_image=image,
        image_scale=image_scale,
        pages=pages,
        font=font,
        color=color,
        password=password,
    )
    return str(output)


def _handle_clear_watermark(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    text = step.get("text")
    pages_spec = step.get("pages")
    pages = parse_pages(pages_spec) if isinstance(pages_spec, str) else pages_spec
    password = ctx.resolve(step.get("password"))

    ctx.ensure_parent(output)
    log21.info(f"Clearing watermarks on '{input_file}'...")
    _clear_watermark_pdf(input_file, output, text, pages, password)
    return str(output)


def _handle_replace_watermark(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    text = step.get("text")
    image = step.get("image")
    if image is not None:
        image = ctx.resolve(image)
    position = step.get("position", "center")
    opacity = step.get("opacity", 0.1)
    rotation = step.get("rotation", 45.0)
    font_size = step.get("font_size", 36)
    image_scale = step.get("image_scale", 1.0)
    pages_spec = step.get("pages")
    pages = parse_pages(pages_spec) if isinstance(pages_spec, str) else pages_spec
    font = step.get("font")
    if font is not None:
        font = ctx.resolve(font)
    color = step.get("color")
    if color is not None:
        color = ctx.resolve(color)
    remove_text = step.get("remove_text")
    password = ctx.resolve(step.get("password"))

    ctx.ensure_parent(output)
    log21.info(f"Replacing watermarks on '{input_file}'...")
    _replace_watermark_pdf(
        input_file,
        output,
        text,
        position,
        font_size,
        opacity,
        rotation,
        watermark_image=image,
        image_scale=image_scale,
        pages=pages,
        font=font,
        color=color,
        remove_text=remove_text,
        password=password,
    )
    return str(output)


def _handle_encrypt(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    password = ctx.resolve(step.get("password", ""))
    owner_password = step.get("owner_password")
    if owner_password is not None:
        owner_password = ctx.resolve(owner_password)
    algorithm = step.get("algorithm", "AES-256")
    permissions = step.get("permissions")
    input_password = step.get("input_password")
    if input_password is not None:
        input_password = ctx.resolve(input_password)
    if not password and not owner_password:
        raise RecipeError("Encrypt step needs a 'password' and/or 'owner_password'.")

    ctx.ensure_parent(output)
    log21.info(f"Encrypting '{input_file}'...")
    _encrypt_pdf(
        input_file,
        output,
        password,
        owner_password,
        algorithm,
        permissions,
        input_password,
    )
    return str(output)


def _handle_decrypt(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    password = ctx.resolve(step.get("password", ""))

    ctx.ensure_parent(output)
    log21.info(f"Decrypting '{input_file}'...")
    _decrypt_pdf(input_file, output, password)
    return str(output)


def _handle_metadata(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])
    meta = {
        k: step[k]
        for k in (
            "title",
            "author",
            "subject",
            "keywords",
            "creator",
            "producer",
            "creationdate",
            "moddate",
        )
        if k in step
    }

    ctx.ensure_parent(output)
    log21.info(f"Setting metadata on '{input_file}'...")
    _set_metadata(input_file, output, meta, ctx.resolve(step.get("password")))
    return str(output)


def _handle_clear_metadata(ctx: Context, step: dict) -> str:
    input_file = ctx.resolve(step["input"])
    output = ctx.resolve(step["output"])

    ctx.ensure_parent(output)
    log21.info(f"Clearing metadata on '{input_file}'...")
    _clear_metadata(input_file, output, ctx.resolve(step.get("password")))
    return str(output)


# Registry

OPERATIONS = {
    "bundle": _handle_bundle,
    "remove_pages": _handle_remove_pages,
    "split_pdf": _handle_split,
    "pdf_to_image": _handle_to_image,
    "extract_text": _handle_extract_text,
    "watermark": _handle_watermark,
    "clear_watermark": _handle_clear_watermark,
    "replace_watermark": _handle_replace_watermark,
    "encrypt": _handle_encrypt,
    "decrypt": _handle_decrypt,
    "metadata": _handle_metadata,
    "clear_metadata": _handle_clear_metadata,
}


def run_recipe(recipe_path: str | Path, bindings: dict | None = None) -> None:
    recipe = _load(recipe_path)
    ctx = Context(recipe, bindings)

    name = recipe.get("name", Path(recipe_path).stem)
    log21.info(f"Running recipe: {name}")

    overwrite = ctx.settings.get("overwrite", False)
    if os.environ.pop("PDF_HELPER_RECIPE_FORCE", None) == "1":
        overwrite = True

    try:
        for step in recipe["steps"]:
            step_id = step.get("id", "")
            op = step.get("operation", "")
            handler = OPERATIONS.get(op)
            if handler is None:
                raise RecipeError(f"Step '{step_id}': unknown operation '{op}'")

            output_path = step.get("output")
            if output_path:
                resolved = ctx.resolve(output_path)
                if isinstance(resolved, list):
                    raise RecipeError(
                        f"Step '{step_id}' output must be a single file, but "
                        f"'{output_path}' expanded to {len(resolved)} inputs. "
                        "Array bindings only expand inside a list."
                    )
                if os.path.exists(resolved) and not overwrite:
                    raise RecipeError(
                        f"Output '{resolved}' already exists "
                        f"(set overwrite: true or remove the file)"
                    )

            log21.info(f"[{step_id}] {op}...")
            resolved_step = {key: ctx.resolve(val) for key, val in step.items()}
            result = handler(ctx, resolved_step)
            ctx.outputs[step_id] = result
            log21.info(f"[{step_id}] Done -> {result}")

        log21.info(f"Recipe '{name}' completed successfully!")
    except RecipeError as ex:
        log21.critical(f"Recipe failed: {ex}")
        raise
    except Exception as ex:
        log21.critical(f"Unexpected error in recipe: {ex.__class__.__name__}: {ex}")
        raise
    finally:
        ctx.cleanup()

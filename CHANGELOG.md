Changelog
=========

All notable changes to PDF-Helper will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

[Unreleased]
------------

[0.9.0] - 2026-09-26
--------------------

### Added

- Text watermark `font_size` accepts page-relative percents (`"50%"`):
  the text width spans that fraction of the page extent along the watermark
  direction (`"50%"` with `rotation=0` is half the page width), resolved per
  page in `watermark_pdf()`/`replace_watermark_pdf()`, the recipe `watermark` /
  `replace_watermark` steps, `watermark add/replace --font-size`, and
  `examples/recipes/watermark-relative-size.yaml`

- Array recipe inputs: repeat `recipe run --input` to bind `{input}` to
  multiple files; a bare `{input}` in a step list (e.g. bundle `inputs:`)
  expands to every file, resolved per page where applicable. Scalar path
  attributes and string embedding stay single-file and fail loudly on
  arrays. Adds `examples/recipes/stamp-on-images.yaml` (bundle images,
  then watermark)

- Watermark `position` accepts negative numbers counting back from the end
  edge (`"0 -5%"` means the left edge and 5% away from the bottom), in
  `watermark_pdf()`/`replace_watermark_pdf()`, the recipe `watermark` /
  `replace_watermark` steps, and `watermark add/replace --position`

### Fixed

- `set_metadata`/`clear_metadata` on an encrypted PDF no longer silently
  write an unprotected file: the original lock is preserved on the output

[0.8.0] - 2026-09-11
--------------------

### Added

- RTL watermark text (Persian/Arabic) is shaped into visual order
  (new `arabic-reshaper` + `python-bidi` dependencies); LTR text is
  untouched
- Watermark `color` option (CSS name, hex, or RGB tuple via log21 `Color`):
  `watermark_pdf()`/`replace_watermark_pdf()`, the recipe `watermark` step,
  and `watermark add/replace --color` (black when omitted)
- `watermark` command group (`add`/`clear`/`replace`, replacing the
  `add-watermark` command): watermarks carry an invisible mark so `clear` removes
  exactly pdf-helper's own, `text` filters strip matching text, and
  `replace` swaps in one pass — with `clear_watermark`/`replace_watermark`
  recipe operations to match
- `--version`/`-V` flag reporting pdf-helper, Python, and engine versions
  (via native log21 `version=` support)
- `pikepdf` is now optional (`pip install "pdf-helper[pikepdf]"`): metadata,
  encryption, and automatic metadata stamping need it; everything else works
  without it, with a clear install prompt when a feature requires it
- `Pillow` is now optional (`pip install "pdf-helper[pillow]"`): rendering,
  image watermarks, and image bundling/conversion need it; PDF-only work
  (including text watermarks) works without it

### Changed

- `run-recipe`/`generate-recipe` moved under the `recipe` command group
  (`recipe run`/`recipe generate`); the old top-level commands are gone
- Default watermark font is now Arial when installed (broad multi-script
  coverage) instead of built-in Helvetica (Latin only)
- Upgraded `log21` 3.7.0 → 3.12.2 (native `version=` powers `--version`;
  `Color` helper type powers watermark `--color`; group help text describes
  the `watermark`/`metadata`/`recipe` commands and the program itself in
  `--help`)

[0.7.0]
-------

### Added

- Shared `--force`/`--verbose` flags on every subcommand via log21 `common`
  (stable `-f`/`-v` shorts everywhere)
- `generate-recipe --force` to overwrite existing output files

### Changed

- Stable short flags via shared `--force`/`--verbose`: `-f` now always
  means `--force` (previously `-f`/`-F` varied per command — e.g. under
  `add-watermark`, `-f` was `--font-size` and `-F` was `--font`; now `-F`
  is `--font-size` and `--font` has no short form). Check scripts using
  short flags

- Encryption: `encrypt_pdf()` (user/owner passwords, AES-256/128, RC4,
  printing/copying/modifying permissions) and `decrypt_pdf()` (either
  password); `encrypt`/`decrypt` CLI commands with `Secret` passwords
  (`--password`, `PDF_HELPER_PASSWORD` env, never echoed) and a `decrypt`
  recipe operation
- Owner-only encryption (`--owner-password` without `--password`) opens
  freely but disallows modifying by default; encrypting with neither
  password fails fast in CLI and recipes
- Example recipe `examples/recipes/public-and-confidential.yaml`: one input,
  two outputs — a watermarked preview open to all but owner-editable, and a
  password-locked confidential copy without watermark
- Password plumbing everywhere: all file-reading core functions, recipe
  steps (`password:`/`input_password:` keys), and CLI commands accept a
  password for encrypted inputs; single-input derivations carry metadata
  across the decrypt boundary

[0.6.0]
-------

### Added

- Metadata editing backed by pikepdf: `set_metadata()` (all 8 Info fields),
  `get_metadata()` (datetimes for dates), and `clear_metadata()` (wipes
  Info dictionary and XMP packet); Info and XMP are kept synchronized on
  write and merged (XMP wins) on read; new `metadata` command group
  (`show`/`edit`/`clear`) and `clear_metadata` recipe operation
- Automatic default metadata on every file pdf-helper writes: `Producer`
  (`PDF-Helper <version>`, unless set), `CreationDate` when missing, and a
  fresh `ModDate`; single-input operations carry the input's metadata over
- Parameterized recipes: `{input}`/`{output}`/`{name}` placeholders bound
  from the CLI (`--input`, `--output`, repeatable `--defines KEY=VALUE`),
  with an optional `parameters:` declaration for fail-fast validation
- `run-recipe --builtin <name>`: run a built-in recipe template directly;
  all built-in templates now take `{input}`/`{output}` bindings
- Custom recipes directory (`~/.local/pdf-helper/recipes`,
  `PDF_HELPER_RECIPES_DIR` override) with `run-recipe --custom <name>`;
  `generate-recipe` lists custom recipes too
- Recipe `parameters:` entries support `name: default` mappings (CLI flags
  override the defaults); `remove_pages` accepts page ranges as strings so
  `{variables}` work there too
- Page selection syntax now uses `:` for ranges (`1:3,6`, `5:-2`) instead
  of `-`, freeing `-` for negative indices (`-1` = last page) in page
  strings and all page-selection APIs (`remove_pages`, `pdf_to_image`,
  `extract_text`); page `0` is rejected with a clear error since pages are
  1-indexed
- `{binding.attr}` placeholders (`stem`, `name`, `suffix`, `parent`) for
  input-derived output names in recipes
- Example recipe `examples/recipes/trim-stamp-export.yaml`: trim first/last
  pages, stamp a label, export PNGs — all parameterized
- Recipe JSON Schema: new `parameters` property

### Changed

- Upgraded `log21` 3.3.3 → 3.5.0 (repeatable flags, mutex groups, nested
  command groups)
- New `pikepdf>=10` dependency (metadata, encryption groundwork, repairs)

[0.5.0]
-------

### Added

- Watermark feature: `watermark_pdf()` overlays selectable vector text
  (`watermark_text`) or an image file (`watermark_image`) with `position`,
  `opacity`, `rotation`, `image_scale`, and per-page (`pages`) control
- Recipe `watermark` operation supports `text` or `image` (+ `image_scale`,
  `pages`); schema updated accordingly
- `add-watermark` CLI accepts `--watermark-image`, `--image-scale`, `--pages`;
  text argument is now optional when an image is given
- Example recipe `examples/recipes/watermark-showcase.yaml` chaining a text
  and an image watermark
- `parse_position()` fix: single tokens (`center`), hyphenated pairs
  (`bottom-right`), percent-range validation
- Watermark `font` option: `.ttf`/`.otf` file path or installed font name
  (e.g. `Arial`, resolved via system font directories and the Windows font
  registry); available in `watermark_pdf()`, the recipe `watermark` step,
  and `add-watermark --font`
- New CLI subcommand: `pdf-helper list-fonts [query]` to search installed
  fonts usable with `--font`

### Changed

- Upgraded `pypdfium2` 5.3.0 → 5.13.0
- Upgraded `log21` 3.3.2 → 3.3.3 (fixes `X | None` CLI parameters being
  treated as required; entry points now use PEP 604 annotations)

[0.4.0]
-------

### Added

- New CLI subcommand: `pdf-helper generate-recipe [template_name] [output_path]`
  - Lists all available templates when called without arguments
  - Generates a recipe YAML file for a chosen template
  - Templates: `remove-pages`, `bundle`, `split-and-extract`, `extract-text`,
    `convert-to-images`
- `templates.py` module with `list_templates()` and `get_template()` API functions

### Fixed

- Remove `sys.exit()` calls from library functions (`extract_text()`, `split_pdf()`,
  `run_recipe()`). Library code now raises proper exceptions (`ValueError`,
  `PermissionError`, `RecipeError`) instead of terminating the process, making the
  package safe to import and use as a library

[0.3.1]
-------

### Fixed

- Make sure `pdf_to_image()` closes the PDF file it opens, preventing file-lock issues
  on Windows
- Improve error handling for recipe cleanup and improve reporting

[0.3.0]
-------

### Added

- Recipe system: run multi-step PDF workflows from YAML files
  - 8 supported operations: `bundle`, `remove_pages`, `split_pdf`, `pdf_to_image`,
    `extract_text`, `watermark`, `encrypt`, `metadata`
  - Step referencing with `input: { step: step_id }` to pipe outputs
  - Template resolution (`{temp_dir}`) in file paths
  - Input resolution from environment variables or interactive prompts
  - Cleanup of temporary files via `cleanup_temp` setting
- New CLI subcommand: `pdf-helper run-recipe <recipe.yaml> [--force] [--verbose]`
- `encrypt_pdf()` and `set_metadata()` API functions (raise `NotImplementedError`,
  graceful pipeline fallback)
- Example recipes in `examples/recipes/`:
  - `remove-pages.yaml` — remove pages from a PDF
  - `bundle-with-pages.yaml` — bundle files with per-file page selection
  - `split-convert-extract.yaml` — split, convert to images, and extract text
  - `secure-report-workflow.yaml` — full multi-step pipeline with encryption and metadata
- Recipe JSON Schema at `schemas/recipe-schema.json` for YAML LSP support

### Fixed

- Windows file-lock issues: explicit `PdfDocument` reader/writer close in `bundle()`,
  `remove_pages()`, and `split_pdf()`
- README: corrected `merge` CLI example to `bundle`

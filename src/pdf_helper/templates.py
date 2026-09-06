# PDF-Helper

REMOVE_PAGES_TEMPLATE = """\
# yaml-language-server: $schema=https://gitlab.com/CodeWriter21/pdf-helper/-/raw/master/schemas/recipe-schema.json
name: "Remove Specific Pages"
description: "Removes a set of pages (1-based) from a PDF and writes the result."
version: "1.0"
parameters: [input, output]

steps:
  - id: clean
    operation: remove_pages
    input: "{input}"
    pages_to_remove: [2, 4, 6]
    output: "{output}"
"""

BUNDLE_TEMPLATE = """\
# yaml-language-server: $schema=https://gitlab.com/CodeWriter21/pdf-helper/-/raw/master/schemas/recipe-schema.json
name: "Bundle with Page Selection"
description: >
  Bundles specific pages from multiple PDFs together with images into a
  single PDF. Page selection per file is not available through the CLI.
version: "1.0"
parameters: [output]

steps:
  - id: assemble
    operation: bundle
    inputs:
      - cover.pdf
      - path: chapter-1.pdf
        pages: [1, 2, 3]
      - logo.png
      - path: chapter-2.pdf
        pages: "1:5,8,10:12"
      - path: appendix.pdf
        pages: [1, 3, 5]
    output: "{output}"
"""

SPLIT_AND_EXTRACT_TEMPLATE = """\
# yaml-language-server: $schema=https://gitlab.com/CodeWriter21/pdf-helper/-/raw/master/schemas/recipe-schema.json
name: "Split, Convert, and Extract Pipeline"
description: >
  Splits a PDF at given points, converts the second chunk to PNG images,
  and extracts text from the first chunk -- all in one recipe run.
version: "1.0"
parameters: [input]

steps:
  - id: split
    operation: split_pdf
    input: "{input}"
    split_points: [5, 10]
    output_dir: .
    output_prefix: "report_part_"

  - id: to_images
    operation: pdf_to_image
    input:
      step: split
      file: report_part_2.pdf
    pages: "1:3"
    scale: 3
    output: ./output/images

  - id: extract
    operation: extract_text
    input:
      step: split
      file: report_part_1.pdf
    pages: "1:4"
    max_characters: 5000
    reverse_lines: true
    output: ./output/chapter-1-text.txt
"""

EXTRACT_TEXT_TEMPLATE = """\
# yaml-language-server: $schema=https://gitlab.com/CodeWriter21/pdf-helper/-/raw/master/schemas/recipe-schema.json
name: "Extract Text"
description: >
  Extracts text from selected pages of a PDF and saves it to a text file.
version: "1.0"
parameters: [input, output]

steps:
    - id: extract
    operation: extract_text
    input: "{input}"
    pages: "1:5,8"
    max_characters: -1
    output: "{output}"
"""

CONVERT_TO_IMAGES_TEMPLATE = """\
# yaml-language-server: $schema=https://gitlab.com/CodeWriter21/pdf-helper/-/raw/master/schemas/recipe-schema.json
name: "Convert to Images"
description: >
  Converts selected pages from a PDF to high-resolution PNG images.
version: "1.0"
parameters: [input, output]

steps:
    - id: render
    operation: pdf_to_image
    input: "{input}"
    pages: "1:10"
    scale: 3
    output: "{output}"
"""

TEMPLATES: dict[str, dict[str, str]] = {
    "remove-pages": {
        "description": "Remove specific pages from a PDF",
        "yaml": REMOVE_PAGES_TEMPLATE,
    },
    "bundle": {
        "description": (
            "Bundle multiple files into one PDF with optional page selection"
        ),
        "yaml": BUNDLE_TEMPLATE,
    },
    "split-and-extract": {
        "description": "Split a PDF, convert pages to images, and extract text",
        "yaml": SPLIT_AND_EXTRACT_TEMPLATE,
    },
    "extract-text": {
        "description": "Extract text from selected pages of a PDF",
        "yaml": EXTRACT_TEXT_TEMPLATE,
    },
    "convert-to-images": {
        "description": "Convert PDF pages to high-resolution PNG images",
        "yaml": CONVERT_TO_IMAGES_TEMPLATE,
    },
}


def list_templates() -> list[tuple[str, str]]:
    """Return a list of (name, description) pairs for all available templates.

    :return: List of (template_name, description) tuples.
    """
    return [(name, t["description"]) for name, t in TEMPLATES.items()]


def get_template(name: str) -> str:
    """Return the YAML content for a named template.

    :param name: Template name.
    :return: YAML string for the template.
    :raises KeyError: If the template name is not found.
    """
    return TEMPLATES[name]["yaml"]

# yapf: disable

import os
from pathlib import Path
from unittest.mock import patch

import yaml
import pytest
from pypdfium2 import PdfDocument, PdfiumError

from pdf_helper import (
    encrypt_pdf,
    get_metadata,
    set_metadata,
    watermark_pdf as _core_watermark_pdf,
)
from tests.conftest import make_recipe
from pdf_helper.recipe import (
    OPERATIONS,
    Context,
    RecipeError,
    _load,
    run_recipe,
    _handle_split,
    _handle_bundle,
    _handle_decrypt,
    _handle_encrypt,
    _handle_metadata,
    _handle_to_image,
    _handle_watermark,
    _handle_extract_text,
    _handle_remove_pages,
    _handle_clear_metadata,
    _handle_clear_watermark,
    _handle_replace_watermark,
)

# yapf: enable

# _load


def test_load_valid(tmp_path: Path) -> None:
    p = make_recipe({"steps": [{"id": "s", "operation": "remove_pages"}]}, tmp_path)
    assert _load(str(p)) == {"steps": [{"id": "s", "operation": "remove_pages"}]}


def test_load_missing_steps(tmp_path: Path) -> None:
    p = make_recipe({"name": "nope"}, tmp_path)
    with pytest.raises(RecipeError, match="steps"):
        _load(str(p))


def test_load_invalid_yaml(tmp_path: Path) -> None:
    p = tmp_path / "bad.yaml"
    p.write_text("{invalid: yaml: [broken")
    with pytest.raises(yaml.YAMLError):
        _load(str(p))


# Context.resolve


def test_resolve_plain_string() -> None:
    ctx = Context({"steps": []})
    assert ctx.resolve("hello.pdf") == "hello.pdf"


def test_resolve_temp_dir() -> None:
    ctx = Context({"steps": [], "settings": {"temp_dir": "/tmp/recipes"}})
    assert ctx.resolve("{temp_dir}/out.pdf") == "/tmp/recipes/out.pdf"


def test_resolve_temp_dir_default() -> None:
    ctx = Context({"steps": []})
    assert ctx.resolve("{temp_dir}/out.pdf") == "./.recipe-tmp/out.pdf"


def test_resolve_step_ref() -> None:
    ctx = Context({"steps": []})
    ctx.outputs["step1"] = "/tmp/bundled.pdf"
    assert ctx.resolve({"step": "step1"}) == "/tmp/bundled.pdf"


def test_resolve_step_ref_with_file() -> None:
    ctx = Context({"steps": []})
    ctx.outputs["split"] = "/tmp/pieces"
    expected = str(Path("/tmp/pieces") / "part2.pdf")
    assert ctx.resolve({"step": "split", "file": "part2.pdf"}) == expected


def test_resolve_step_unknown() -> None:
    ctx = Context({"steps": []})
    with pytest.raises(RecipeError, match="no tracked output"):
        ctx.resolve({"step": "nonexistent"})


def test_resolve_input_ref() -> None:
    ctx = Context({"steps": []})
    ctx.resolved_inputs["password"] = "secret123"
    assert ctx.resolve({"input": "password"}) == "secret123"


def test_resolve_input_unknown() -> None:
    ctx = Context({"steps": []})
    with pytest.raises(RecipeError, match="not defined"):
        ctx.resolve({"input": "missing"})


def test_resolve_path_with_pages() -> None:
    ctx = Context({"steps": []})
    result = ctx.resolve({"path": "doc.pdf", "pages": [1, 2]})
    assert isinstance(result, dict)
    assert result["path"] == "doc.pdf"
    assert result["pages"] == [1, 2]


# Context._resolve_inputs


def test_resolve_inputs_env_var() -> None:
    os.environ["TEST_PDF_PASS"] = "my_pass"
    ctx = Context({"steps": [], "inputs": {"password": {"env": "TEST_PDF_PASS"}}})
    assert ctx.resolved_inputs["password"] == "my_pass"
    del os.environ["TEST_PDF_PASS"]


def test_resolve_inputs_env_missing_with_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "typed_pass")
    ctx = Context(
        {
            "steps": [],
            "inputs": {"password": {"env": "MISSING_VAR", "prompt": "Enter pass:"}},
        }
    )
    assert ctx.resolved_inputs["password"] == "typed_pass"


def test_resolve_inputs_raw_value() -> None:
    ctx = Context({"steps": [], "inputs": {"name": "direct_value"}})
    assert ctx.resolved_inputs["name"] == "direct_value"


def test_resolve_inputs_complex_spec() -> None:
    ctx = Context({"steps": [], "inputs": {"opts": {"key": "val"}}})
    assert ctx.resolved_inputs["opts"] == {"key": "val"}


# Context.ensure_parent / cleanup


def test_ensure_parent_creates_dir(tmp_path: Path) -> None:
    nested = str(tmp_path / "a" / "b" / "out.pdf")
    ctx = Context({"steps": []})
    ctx.ensure_parent(nested)
    assert (tmp_path / "a" / "b").is_dir()


def test_cleanup_removes_temp_dir(tmp_path: Path) -> None:
    td = tmp_path / "recipe-tmp"
    td.mkdir()
    (td / "file.pdf").write_text("data")
    ctx = Context(
        {"steps": [], "settings": {"temp_dir": str(td), "cleanup_temp": True}}
    )
    ctx.cleanup()
    assert not td.exists()


def test_cleanup_noop_without_setting(tmp_path: Path) -> None:
    td = tmp_path / "no-clean"
    td.mkdir()
    ctx = Context({"steps": [], "settings": {"temp_dir": str(td)}})
    ctx.cleanup()
    assert td.exists()


# Context bindings


def test_bindings_substitute_placeholders() -> None:
    ctx = Context({"steps": []}, {"input": "a.pdf", "label": "DRAFT"})
    assert ctx.resolve("{input}") == "a.pdf"
    assert ctx.resolve("{label} copy") == "DRAFT copy"
    assert ctx.resolve("plain.pdf") == "plain.pdf"


def test_bindings_combine_with_temp_dir() -> None:
    ctx = Context(
        {"steps": [], "settings": {"temp_dir": "/tmp/r"}},
        {"input": "a.pdf"},
    )
    assert ctx.resolve("{temp_dir}/{input}") == "/tmp/r/a.pdf"


def test_unbound_input_placeholder_fails() -> None:
    ctx = Context({"steps": []})
    with pytest.raises(RecipeError, match="input"):
        ctx.resolve("{input}")


def test_parameters_missing_raises() -> None:
    with pytest.raises(RecipeError, match="output"):
        Context({"steps": [], "parameters": ["input", "output"]}, {"input": "a.pdf"})


def test_parameters_malformed_raises() -> None:
    with pytest.raises(RecipeError, match="parameters"):
        Context({"steps": [], "parameters": "input"})
    with pytest.raises(RecipeError, match="parameters"):
        Context({"steps": [], "parameters": [{"a": "x", "b": "y"}]})
    with pytest.raises(RecipeError, match="parameters"):
        Context({"steps": [], "parameters": [["nested"]]})


def test_parameters_extra_binding_warns_but_runs() -> None:
    ctx = Context({"steps": [], "parameters": ["input"]}, {"input": "a.pdf", "x": "1"})
    assert ctx.resolve("{input}") == "a.pdf"


def test_parameters_defaults_used_and_overridden() -> None:
    recipe = {"steps": [], "parameters": ["input", {"label": "PDF-Helper"}]}
    assert Context(recipe, {"input": "a.pdf"}).bindings["label"] == "PDF-Helper"
    ctx = Context(recipe, {"input": "a.pdf", "label": "DRAFT"})
    assert ctx.bindings["label"] == "DRAFT"
    assert ctx.resolve("{label}") == "DRAFT"


def test_parameters_default_references_other_placeholder() -> None:
    recipe = {
        "steps": [],
        "parameters": ["input", {"output": "{input.stem}-stamped-pages"}],
    }
    ctx = Context(recipe, {"input": "reports/annual.pdf"})
    assert ctx.resolve("{output}") == "annual-stamped-pages"


def test_parameters_circular_default_fails() -> None:
    recipe = {"steps": [], "parameters": [{"a": "{b}"}, {"b": "{a}"}]}
    ctx = Context(recipe)
    with pytest.raises(RecipeError, match="[Cc]ircular"):
        ctx.resolve("{a}")


def test_bindings_path_attributes() -> None:
    ctx = Context({"steps": []}, {"input": "reports/annual.pdf"})
    assert ctx.resolve("{input.stem}-pages") == "annual-pages"
    assert ctx.resolve("{input.name}") == "annual.pdf"
    assert ctx.resolve("{input.suffix}") == ".pdf"
    assert ctx.resolve("{input.parent}") == "reports"


def test_bindings_unknown_attribute_fails() -> None:
    ctx = Context({"steps": []}, {"input": "a.pdf"})
    with pytest.raises(RecipeError, match="Unknown placeholder attribute"):
        ctx.resolve("{input.frobnicate}")


# Handler: bundle (mocked core)


def test_handle_bundle_no_pages(tmp_path: Path) -> None:
    ctx = Context({"steps": [], "settings": {}})
    (tmp_path / "a.pdf").write_text("")
    step = {"inputs": [str(tmp_path / "a.pdf")], "output": str(tmp_path / "out.pdf")}
    with patch("pdf_helper.recipe._bundle") as mock:
        _handle_bundle(ctx, step)
    mock.assert_called_once()


def test_handle_bundle_with_pages(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": [], "settings": {}})
    out = tmp_path / "out.pdf"
    step = {"inputs": [{"path": str(test_pdf), "pages": [1, 3, 5]}], "output": str(out)}
    result = _handle_bundle(ctx, step)
    assert result == str(out)
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 3  # pages 1, 3, 5
    reader.close()


def test_handle_bundle_mixed(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": [], "settings": {}})
    out = tmp_path / "out.pdf"
    step = {
        "inputs": [str(test_pdf), {"path": str(test_pdf), "pages": [1, 2]}],
        "output": str(out),
    }
    result = _handle_bundle(ctx, step)
    assert result == str(out)
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 7  # 5 full + 2 selected
    reader.close()


def test_handle_bundle_invalid_input(test_pdf: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "inputs": [{"path": str(test_pdf), "pages": [1]}, 42],
        "output": str(test_pdf.parent / "out.pdf"),
    }
    with pytest.raises(RecipeError, match="Invalid bundle"):
        _handle_bundle(ctx, step)


def test_resolve_bare_array_binding_expands() -> None:
    ctx = Context({"steps": []}, {"input": ["a.png", "b.png"]})
    assert ctx.resolve("{input}") == ["a.png", "b.png"]
    assert ctx.resolve(["{input}", "c.png"]) == ["a.png", "b.png", "c.png"]
    assert ctx.resolve("pages") == "pages"


def test_resolve_array_binding_embedded_rejected() -> None:
    ctx = Context({"steps": []}, {"input": ["a.png", "b.png"]})
    with pytest.raises(RecipeError, match="bare"):
        ctx.resolve("prefix-{input}")
    with pytest.raises(RecipeError, match="single file"):
        ctx.resolve("{input.stem}")


def test_resolve_scalar_binding_unchanged() -> None:
    ctx = Context({"steps": []}, {"input": "report.pdf"})
    assert ctx.resolve("{input}") == "report.pdf"
    assert ctx.resolve("{input.stem}") == "report"
    assert ctx.resolve(["{input}"]) == ["report.pdf"]


def test_handle_bundle_array_binding(tmp_path: Path) -> None:
    ctx = Context({"steps": []}, {"input": ["a.png", "b.png"]})
    step = {"inputs": ["{input}"], "output": str(tmp_path / "out.pdf")}
    with patch("pdf_helper.recipe._bundle") as mock:
        _handle_bundle(ctx, step)
    mock.assert_called_once_with(["a.png", "b.png"], str(tmp_path / "out.pdf"), None)


def test_handle_bundle_dict_path_array_rejected() -> None:
    ctx = Context({"steps": []}, {"input": ["a.png", "b.png"]})
    step = {
        "inputs": [{"path": "{input}", "pages": "1:2"}],
        "output": "out.pdf",
    }
    with pytest.raises(RecipeError, match="single file"):
        _handle_bundle(ctx, step)


# Handler: remove_pages (mocked core)


def test_handle_remove_pages_delegates() -> None:
    ctx = Context({"steps": []})
    step = {"input": "in.pdf", "pages_to_remove": [2, 4], "output": "out.pdf"}
    with patch("pdf_helper.recipe._remove_pages") as mock:
        result = _handle_remove_pages(ctx, step)
    mock.assert_called_once_with("in.pdf", [2, 4], "out.pdf", None)
    assert result == "out.pdf"


# Handler: split (mocked core)


def test_handle_split_no_prefix(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": [], "settings": {}})
    step = {
        "input": str(test_pdf),
        "split_points": [3],
        "output_dir": str(tmp_path / "parts"),
        "output": str(tmp_path / "parts"),
    }
    _handle_split(ctx, step)
    assert (tmp_path / "parts").is_dir()


# Handler: to_image (mocked core)


def test_handle_to_image(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    (tmp_path / "in.pdf").write_text("")
    step = {
        "input": str(tmp_path / "in.pdf"),
        "pages": "1:3",
        "scale": 3,
        "output": str(tmp_path / "imgs"),
    }
    with patch("pdf_helper.recipe._pdf_to_image") as mock:
        _handle_to_image(ctx, step)
    mock.assert_called_once_with(
        str(tmp_path / "in.pdf"), str(tmp_path / "imgs"), [1, 2, 3], 3, None
    )


# Handler: extract_text (mocked core)


def test_handle_extract_text(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    (tmp_path / "in.pdf").write_text("")
    step = {
        "input": str(tmp_path / "in.pdf"),
        "pages": "1:2",
        "max_characters": 100,
        "reverse_lines": True,
        "output": str(tmp_path / "out.txt"),
    }
    with patch("pdf_helper.recipe._extract_text", return_value="hello") as mock:
        _handle_extract_text(ctx, step)
    mock.assert_called_once_with(str(tmp_path / "in.pdf"), [1, 2], 100, True, None)
    assert (tmp_path / "out.txt").read_text() == "hello"


# Handlers: watermark (delegates to implemented core)


def test_handle_watermark_text_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "text": "DRAFT",
        "position": "top-left",
        "opacity": 0.2,
        "rotation": 30.0,
        "font_size": 48,
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._watermark_pdf") as mock:
        result = _handle_watermark(ctx, step)
    mock.assert_called_once_with(
        "in.pdf",
        "out.pdf",
        "DRAFT",
        "top-left",
        48,
        0.2,
        30.0,
        watermark_image=None,
        image_scale=1.0,
        pages=None,
        font=None,
        color=None,
        password=None,
    )
    assert result == "out.pdf"


def test_handle_watermark_image_pages(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "image": "logo.png",
        "pages": "1:3",
        "image_scale": 0.5,
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._watermark_pdf") as mock:
        _handle_watermark(ctx, step)
    mock.assert_called_once_with(
        "in.pdf",
        "out.pdf",
        None,
        "center",
        36,
        0.1,
        45.0,
        watermark_image="logo.png",
        image_scale=0.5,
        pages=[1, 2, 3],
        font=None,
        color=None,
        password=None,
    )


def test_handle_watermark_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    out = tmp_path / "out.pdf"
    step = {"input": str(test_pdf), "text": "DRAFT", "output": str(out)}
    result = _handle_watermark(ctx, step)
    assert result == str(out)
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    reader.close()


def test_handle_clear_watermark_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "text": "OLD",
        "pages": "1:2",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._clear_watermark_pdf") as mock:
        result = _handle_clear_watermark(ctx, step)
    mock.assert_called_once_with("in.pdf", "out.pdf", "OLD", [1, 2], None)
    assert result == "out.pdf"


def test_handle_clear_watermark_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    marked = tmp_path / "marked.pdf"
    _core_watermark_pdf(str(test_pdf), str(marked), "GONE")
    out = tmp_path / "out.pdf"
    step = {"input": str(marked), "output": str(out)}
    result = _handle_clear_watermark(ctx, step)
    assert result == str(out)
    reader = PdfDocument(str(out))
    assert "GONE" not in reader.get_page(0).get_textpage().get_text_bounded()
    reader.close()


def test_handle_replace_watermark_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "text": "NEW",
        "remove_text": "OLD",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._replace_watermark_pdf") as mock:
        result = _handle_replace_watermark(ctx, step)
    mock.assert_called_once_with(
        "in.pdf",
        "out.pdf",
        "NEW",
        "center",
        36,
        0.1,
        45.0,
        watermark_image=None,
        image_scale=1.0,
        pages=None,
        font=None,
        color=None,
        remove_text="OLD",
        password=None,
    )
    assert result == "out.pdf"


def test_handle_replace_watermark_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    marked = tmp_path / "marked.pdf"
    _core_watermark_pdf(str(test_pdf), str(marked), "OLD")
    out = tmp_path / "out.pdf"
    step = {
        "input": str(marked),
        "text": "NEW",
        "remove_text": "OLD",
        "output": str(out),
    }
    result = _handle_replace_watermark(ctx, step)
    assert result == str(out)
    reader = PdfDocument(str(out))
    text = reader.get_page(0).get_textpage().get_text_bounded()
    assert "NEW" in text
    assert "OLD" not in text
    reader.close()


def test_handle_watermark_relative_font_size_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "text": "DRAFT",
        "font_size": "10%",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._watermark_pdf") as mock:
        _handle_watermark(ctx, step)
    mock.assert_called_once_with(
        "in.pdf",
        "out.pdf",
        "DRAFT",
        "center",
        "10%",
        0.1,
        45.0,
        watermark_image=None,
        image_scale=1.0,
        pages=None,
        font=None,
        color=None,
        password=None,
    )


def test_handle_watermark_relative_font_size_integration(
    test_pdf: Path, tmp_path: Path
) -> None:
    ctx = Context({"steps": []})
    out = tmp_path / "out.pdf"
    step = {
        "input": str(test_pdf),
        "text": "DRAFT",
        "font_size": "10%",
        "output": str(out),
    }
    result = _handle_watermark(ctx, step)
    assert result == str(out)
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    assert "DRAFT" in reader.get_page(0).get_textpage().get_text_bounded()
    reader.close()


def test_handle_watermark_font_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "text": "DRAFT",
        "font": "Arial",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._watermark_pdf") as mock:
        _handle_watermark(ctx, step)
    mock.assert_called_once_with(
        "in.pdf",
        "out.pdf",
        "DRAFT",
        "center",
        36,
        0.1,
        45.0,
        watermark_image=None,
        image_scale=1.0,
        pages=None,
        font="Arial",
        color=None,
        password=None,
    )


def test_handle_watermark_color_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "text": "DRAFT",
        "color": "red",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._watermark_pdf") as mock:
        _handle_watermark(ctx, step)
    assert mock.call_args.kwargs["color"] == "red"


def test_handle_encrypt_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "password": "secret",
        "owner_password": "owner",
        "algorithm": "AES-128",
        "permissions": {"printing": False},
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._encrypt_pdf") as mock:
        result = _handle_encrypt(ctx, step)
    mock.assert_called_once_with(
        "in.pdf", "out.pdf", "secret", "owner", "AES-128", {"printing": False}, None
    )
    assert result == "out.pdf"


def test_handle_encrypt_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    out = tmp_path / "out.pdf"
    step = {"input": str(test_pdf), "password": "secret", "output": str(out)}
    result = _handle_encrypt(ctx, step)
    assert result == str(out)
    with pytest.raises(PdfiumError):
        PdfDocument(str(out))


def test_handle_decrypt_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {"input": "in.pdf", "password": "secret", "output": "out.pdf"}
    with patch("pdf_helper.recipe._decrypt_pdf") as mock:
        result = _handle_decrypt(ctx, step)
    mock.assert_called_once_with("in.pdf", "out.pdf", "secret")
    assert result == "out.pdf"


def test_handle_decrypt_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    src = tmp_path / "src.pdf"
    encrypt_pdf(test_pdf, src, "secret")
    out = tmp_path / "out.pdf"
    step = {"input": str(src), "password": "secret", "output": str(out)}
    result = _handle_decrypt(ctx, step)
    assert result == str(out)
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    reader.close()


def test_handle_encrypt_requires_some_password(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {"input": "in.pdf", "output": "out.pdf"}
    with pytest.raises(RecipeError, match="password"):
        _handle_encrypt(ctx, step)


def test_handle_metadata_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "title": "Test",
        "author": "Me",
        "keywords": ["a", "b"],
        "creator": "Tool",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._set_metadata") as mock:
        result = _handle_metadata(ctx, step)
    mock.assert_called_once_with(
        "in.pdf",
        "out.pdf",
        {"title": "Test", "author": "Me", "keywords": ["a", "b"], "creator": "Tool"},
        None,
    )
    assert result == "out.pdf"


def test_handle_metadata_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    out = tmp_path / "out.pdf"
    step = {"input": str(test_pdf), "title": "Hello", "output": str(out)}
    result = _handle_metadata(ctx, step)
    assert result == str(out)
    assert get_metadata(str(out))["title"] == "Hello"


def test_handle_clear_metadata_integration(test_pdf: Path, tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    src = tmp_path / "src.pdf"
    set_metadata(str(test_pdf), str(src), {"title": "T"})
    out = tmp_path / "out.pdf"
    step = {"input": str(src), "output": str(out)}
    result = _handle_clear_metadata(ctx, step)
    assert result == str(out)
    assert all(value in ("", None) for value in get_metadata(str(out)).values())


def test_handle_metadata_with_password_delegates(tmp_path: Path) -> None:
    ctx = Context({"steps": []})
    step = {
        "input": "in.pdf",
        "title": "Test",
        "password": "secret",
        "output": "out.pdf",
    }
    with patch("pdf_helper.recipe._set_metadata") as mock:
        _handle_metadata(ctx, step)
    mock.assert_called_once_with("in.pdf", "out.pdf", {"title": "Test"}, "secret")


def test_encrypted_input_end_to_end(test_pdf: Path, tmp_path: Path) -> None:
    from pdf_helper import encrypt_pdf

    ctx = Context({"steps": []})
    enc = tmp_path / "enc.pdf"
    encrypt_pdf(test_pdf, enc, "secret")
    out = tmp_path / "out.pdf"
    step = {
        "input": str(enc),
        "password": "secret",
        "pages_to_remove": [1],
        "output": str(out),
    }
    result = _handle_remove_pages(ctx, step)
    assert result == str(out)
    reader = PdfDocument(str(out))
    assert len(reader) == 4
    reader.close()


# OPERATIONS registry


def test_all_operations_registered() -> None:
    expected = {
        "bundle",
        "remove_pages",
        "split_pdf",
        "pdf_to_image",
        "extract_text",
        "watermark",
        "clear_watermark",
        "replace_watermark",
        "encrypt",
        "decrypt",
        "metadata",
        "clear_metadata",
    }
    assert set(OPERATIONS.keys()) == expected


# run_recipe: success


def test_run_recipe_success(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "cleaned.pdf"
    recipe = {
        "name": "test",
        "steps": [
            {
                "id": "clean",
                "operation": "remove_pages",
                "input": str(test_pdf),
                "pages_to_remove": [1],
                "output": str(out),
            }
        ],
    }
    p = make_recipe(recipe, tmp_path)
    run_recipe(str(p))
    assert out.exists()


def test_run_recipe_multiple_steps(test_pdf: Path, tmp_path: Path) -> None:
    mid = tmp_path / "mid.pdf"
    final = tmp_path / "final.pdf"
    recipe = {
        "name": "chain",
        "steps": [
            {
                "id": "a",
                "operation": "remove_pages",
                "input": str(test_pdf),
                "pages_to_remove": [1, 2],
                "output": str(mid),
            },
            {
                "id": "b",
                "operation": "remove_pages",
                "input": {"step": "a"},
                "pages_to_remove": [1],
                "output": str(final),
            },
        ],
    }
    p = make_recipe(recipe, tmp_path)
    run_recipe(str(p))
    assert mid.exists()
    assert final.exists()
    reader = PdfDocument(str(final))
    assert len(reader) == 2  # 5 - 2 - 1 = 2
    reader.close()


# run_recipe: bindings


def test_run_recipe_with_bindings(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "cleaned.pdf"
    recipe = {
        "parameters": ["input", "output"],
        "steps": [
            {
                "id": "clean",
                "operation": "remove_pages",
                "input": "{input}",
                "pages_to_remove": [1],
                "output": "{output}",
            }
        ],
    }
    p = make_recipe(recipe, tmp_path)
    run_recipe(str(p), {"input": str(test_pdf), "output": str(out)})
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 4
    reader.close()


def test_run_recipe_resolves_text_fields(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "stamped.pdf"
    recipe = {
        "parameters": ["input", "output", "label"],
        "steps": [
            {
                "id": "stamp",
                "operation": "watermark",
                "input": "{input}",
                "text": "{label}",
                "output": "{output}",
            }
        ],
    }
    p = make_recipe(recipe, tmp_path)
    run_recipe(
        str(p),
        {"input": str(test_pdf), "output": str(out), "label": "STAMPED"},
    )
    reader = PdfDocument(str(out))
    text = reader.get_page(0).get_textpage().get_text_bounded()
    assert "STAMPED" in text
    reader.close()


def test_run_recipe_missing_binding_fails(test_pdf: Path, tmp_path: Path) -> None:
    recipe = {
        "parameters": ["input", "output"],
        "steps": [
            {
                "operation": "remove_pages",
                "input": "{input}",
                "pages_to_remove": [],
                "output": "{output}",
            }
        ],
    }
    p = make_recipe(recipe, tmp_path)
    with pytest.raises(RecipeError, match="output"):
        run_recipe(str(p), {"input": str(test_pdf)})


def test_run_recipe_negative_pages_variable(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "trimmed.pdf"
    recipe = {
        "parameters": ["input", "output", {"pages": "1,-1"}],
        "steps": [
            {
                "id": "trim",
                "operation": "remove_pages",
                "input": "{input}",
                "pages_to_remove": "{pages}",
                "output": "{output}",
            }
        ],
    }
    p = make_recipe(recipe, tmp_path)
    run_recipe(str(p), {"input": str(test_pdf), "output": str(out)})
    reader = PdfDocument(str(out))
    assert len(reader) == 3  # first and last of 5 removed
    reader.close()


# run_recipe: error handling


def test_run_recipe_overwrite_protection(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.pdf"
    out.write_text("existing")
    recipe = {
        "steps": [
            {
                "operation": "remove_pages",
                "input": str(test_pdf),
                "pages_to_remove": [],
                "output": str(out),
            }
        ]
    }
    p = make_recipe(recipe, tmp_path)
    with pytest.raises(RecipeError):
        run_recipe(str(p))


def test_run_recipe_force_override(test_pdf: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.pdf"
    out.write_text("existing")
    recipe = {
        "steps": [
            {
                "operation": "remove_pages",
                "input": str(test_pdf),
                "pages_to_remove": [],
                "output": str(out),
            }
        ]
    }
    os.environ["PDF_HELPER_RECIPE_FORCE"] = "1"
    p = make_recipe(recipe, tmp_path)
    run_recipe(str(p))
    assert out.exists()
    os.environ.pop("PDF_HELPER_RECIPE_FORCE", None)


def test_run_recipe_unknown_operation(tmp_path: Path) -> None:
    recipe = {
        "steps": [
            {
                "id": "x",
                "operation": "nonexistent",
                "input": "in.pdf",
                "output": "out.pdf",
            }
        ]
    }
    p = make_recipe(recipe, tmp_path)
    with pytest.raises(RecipeError):
        run_recipe(str(p))


def test_run_recipe_cleanup_on_success(test_pdf: Path, tmp_path: Path) -> None:
    td = tmp_path / "recipe-tmp"
    recipe = {
        "settings": {"temp_dir": str(td), "cleanup_temp": True},
        "steps": [
            {
                "operation": "remove_pages",
                "input": str(test_pdf),
                "pages_to_remove": [],
                "output": str(td / "out.pdf"),
            }
        ],
    }
    p = make_recipe(recipe, tmp_path)
    run_recipe(str(p))
    assert not td.exists()


def test_run_recipe_cleanup_on_failure(tmp_path: Path) -> None:
    td = tmp_path / "recipe-tmp"
    td.mkdir()
    recipe = {
        "settings": {"temp_dir": str(td), "cleanup_temp": True},
        "steps": [{"operation": "nonexistent", "output": str(td / "out.pdf")}],
    }
    p = make_recipe(recipe, tmp_path)
    with pytest.raises(RecipeError):
        run_recipe(str(p))
    assert not td.exists()


# run_recipe entry point: bindings and builtins


def test_entry_defines_malformed_exits(tmp_path: Path) -> None:
    from pdf_helper.__main__ import run_recipe_entry_point

    with pytest.raises(SystemExit):
        run_recipe_entry_point(tmp_path / "r.yaml", defines=["novalue"])


def test_entry_unknown_builtin_exits() -> None:
    from pdf_helper.__main__ import run_recipe_entry_point

    with pytest.raises(SystemExit):
        run_recipe_entry_point(builtin="nope")


def test_entry_builtin_success(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdf_helper.__main__ import run_recipe_entry_point

    monkeypatch.chdir(tmp_path)
    (tmp_path / "document.pdf").write_bytes(test_pdf.read_bytes())
    run_recipe_entry_point(
        builtin="remove-pages",
        input=[Path("document.pdf")],
        output=Path("cleaned.pdf"),
        force=True,
    )
    out = tmp_path / "cleaned.pdf"
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 3  # 5 pages minus [2, 4]
    reader.close()


def test_entry_single_input_stays_scalar(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdf_helper.__main__ import run_recipe_entry_point

    monkeypatch.chdir(tmp_path)
    (tmp_path / "document.pdf").write_bytes(test_pdf.read_bytes())
    recipe = tmp_path / "stem.yaml"
    recipe.write_text(
        "parameters: [input, output]\n"
        "steps:\n"
        "  - id: clean\n"
        "    operation: remove_pages\n"
        '    input: "{input}"\n'
        "    pages_to_remove: [1]\n"
        '    output: "{input.stem}-{output.name}"\n'
    )
    run_recipe_entry_point(
        recipe,
        input=[Path("document.pdf")],
        output=Path("cleaned.pdf"),
        force=True,
    )
    out = tmp_path / "document-cleaned.pdf"
    assert out.exists()


def test_entry_multiple_inputs_expand(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PIL.Image")
    from PIL import Image

    from pdf_helper.__main__ import run_recipe_entry_point

    monkeypatch.chdir(tmp_path)
    for name in ("a.png", "b.png"):
        Image.new("RGB", (100, 100), (255, 0, 0)).save(tmp_path / name)
    recipe = tmp_path / "bundle.yaml"
    recipe.write_text(
        "parameters: [input, output]\n"
        "steps:\n"
        "  - id: pack\n"
        "    operation: bundle\n"
        '    inputs: ["{input}"]\n'
        '    output: "{output}"\n'
    )
    run_recipe_entry_point(
        recipe,
        input=[Path("a.png"), Path("b.png")],
        output=Path("packed.pdf"),
        force=True,
    )
    reader = PdfDocument(str(tmp_path / "packed.pdf"))
    assert len(reader) == 2
    reader.close()


def _image(path: Path) -> None:
    pytest.importorskip("PIL.Image")
    from PIL import Image

    Image.new("RGB", (200, 120), (0, 128, 255)).save(path)


def test_run_recipe_array_inputs_bundle_watermark(tmp_path: Path) -> None:
    images = [tmp_path / "a.png", tmp_path / "b.png"]
    for path in images:
        _image(path)
    out = tmp_path / "stamped.pdf"
    recipe = {
        "parameters": ["input", "output", "label"],
        "settings": {"cleanup_temp": True},
        "steps": [
            {
                "id": "pack",
                "operation": "bundle",
                "inputs": ["{input}"],
                "output": str(tmp_path / "tmp-pack" / "bundled.pdf"),
            },
            {
                "id": "stamp",
                "operation": "watermark",
                "input": {"step": "pack"},
                "text": "{label}",
                "position": "bottom-left",
                "rotation": 0,
                "output": str(out),
            },
        ],
    }
    from tests.conftest import make_recipe

    recipe_path = make_recipe(recipe, tmp_path)
    run_recipe(
        str(recipe_path),
        {"input": [str(p) for p in images], "output": str(out), "label": "STAMP"},
    )
    reader = PdfDocument(str(out))
    assert len(reader) == 2
    assert "STAMP" in reader.get_page(0).get_textpage().get_text_bounded()
    reader.close()


def test_run_recipe_array_output_rejected(tmp_path: Path) -> None:
    recipe = {
        "steps": [
            {
                "id": "pack",
                "operation": "bundle",
                "inputs": ["a.pdf"],
                "output": "{input}",
            }
        ]
    }
    from tests.conftest import make_recipe

    recipe_path = make_recipe(recipe, tmp_path)
    with pytest.raises(RecipeError, match="single file"):
        run_recipe(str(recipe_path), {"input": ["a.pdf", "b.pdf"]})


def _custom_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    custom = tmp_path / "recipes"
    custom.mkdir()
    (custom / "my-clean.yaml").write_text(
        "steps:\n"
        "  - id: clean\n"
        "    operation: remove_pages\n"
        '    input: "{input}"\n'
        "    pages_to_remove: [1]\n"
        '    output: "{output}"\n'
    )
    (custom / "notes.txt").write_text("not a recipe")
    monkeypatch.setenv("PDF_HELPER_RECIPES_DIR", str(custom))
    return custom


def test_custom_recipes_dir_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdf_helper.recipe import custom_recipes_dir

    monkeypatch.setenv("PDF_HELPER_RECIPES_DIR", str(tmp_path))
    assert custom_recipes_dir() == tmp_path


def test_custom_recipes_dir_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from pdf_helper.recipe import custom_recipes_dir

    monkeypatch.delenv("PDF_HELPER_RECIPES_DIR", raising=False)
    assert custom_recipes_dir() == Path.home() / ".local" / "pdf-helper" / "recipes"


def test_list_custom_recipes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pdf_helper.recipe import list_custom_recipes

    custom = _custom_dir(tmp_path, monkeypatch)
    assert list_custom_recipes() == [("my-clean", custom / "my-clean.yaml")]


def test_get_custom_recipe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pdf_helper.recipe import get_custom_recipe

    custom = _custom_dir(tmp_path, monkeypatch)
    assert get_custom_recipe("my-clean") == custom / "my-clean.yaml"
    assert get_custom_recipe("My-Clean") == custom / "my-clean.yaml"
    assert get_custom_recipe("my-clean.yaml") == custom / "my-clean.yaml"
    with pytest.raises(RecipeError, match="Unknown custom recipe"):
        get_custom_recipe("nope")


def test_entry_custom_success(
    test_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdf_helper.__main__ import run_recipe_entry_point

    _custom_dir(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "document.pdf").write_bytes(test_pdf.read_bytes())
    run_recipe_entry_point(
        custom="my-clean",
        input=[Path("document.pdf")],
        output=Path("custom-cleaned.pdf"),
        force=True,
    )
    out = tmp_path / "custom-cleaned.pdf"
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 4
    reader.close()


def test_entry_unknown_custom_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdf_helper.__main__ import run_recipe_entry_point

    _custom_dir(tmp_path, monkeypatch)
    with pytest.raises(SystemExit):
        run_recipe_entry_point(custom="nope")


# Integration: run example recipe files


def test_example_recipes_parse() -> None:
    base = Path(__file__).resolve().parent.parent / "examples" / "recipes"
    for recipe_file in sorted(base.glob("*.yaml")):
        data = _load(str(recipe_file))
        assert "steps" in data
        assert len(data["steps"]) > 0
        for step in data["steps"]:
            assert "operation" in step
            assert step["operation"] in OPERATIONS


def test_example_remove_pages(test_pdf: Path, tmp_path: Path) -> None:
    base = Path(__file__).resolve().parent.parent / "examples" / "recipes"
    recipe_path = base / "remove-pages.yaml"
    os.chdir(str(tmp_path))
    (tmp_path / "document.pdf").write_bytes(test_pdf.read_bytes())
    run_recipe(str(recipe_path))
    assert (tmp_path / "cleaned.pdf").exists()
    reader = PdfDocument(str(tmp_path / "cleaned.pdf"))
    assert len(reader) == 3  # 5 pages - [2,4] = 3 (page 6 is out of range, ignored)
    reader.close()


def test_example_watermark_relative_size(test_pdf: Path, tmp_path: Path) -> None:
    base = Path(__file__).resolve().parent.parent / "examples" / "recipes"
    recipe_path = base / "watermark-relative-size.yaml"
    os.chdir(str(tmp_path))
    (tmp_path / "document.pdf").write_bytes(test_pdf.read_bytes())
    run_recipe(str(recipe_path))
    out = tmp_path / "watermarked.pdf"
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 5
    assert "DRAFT" in reader.get_page(0).get_textpage().get_text_bounded()
    reader.close()


def test_example_stamp_on_images(tmp_path: Path) -> None:
    base = Path(__file__).resolve().parent.parent / "examples" / "recipes"
    recipe_path = base / "stamp-on-images.yaml"
    os.chdir(str(tmp_path))
    images = [tmp_path / "a.png", tmp_path / "b.png"]
    for path in images:
        _image(path)
    run_recipe(
        str(recipe_path),
        {
            "input": [str(p) for p in images],
            "output": str(tmp_path / "stamped.pdf"),
            "label": "STAMP",
        },
    )
    out = tmp_path / "stamped.pdf"
    assert out.exists()
    reader = PdfDocument(str(out))
    assert len(reader) == 2
    assert "STAMP" in reader.get_page(0).get_textpage().get_text_bounded()
    reader.close()


def test_example_bundle_with_pages(test_pdf: Path, tmp_path: Path) -> None:
    base = Path(__file__).resolve().parent.parent / "examples" / "recipes"
    recipe_path = base / "bundle-with-pages.yaml"
    os.chdir(str(tmp_path))
    (tmp_path / "cover.pdf").write_bytes(test_pdf.read_bytes())
    (tmp_path / "chapter-1.pdf").write_bytes(test_pdf.read_bytes())
    (tmp_path / "logo.png").write_text("fake png")  # will fail but tests parsing
    (tmp_path / "chapter-2.pdf").write_bytes(test_pdf.read_bytes())
    (tmp_path / "appendix.pdf").write_bytes(test_pdf.read_bytes())
    from pdf_helper.recipe import Context, _load

    data = _load(str(recipe_path))
    ctx = Context(data)
    steps = data["steps"]
    # Just verify the first step parses and resolves correctly
    resolved = ctx.resolve(steps[0]["inputs"][0])
    assert resolved == "cover.pdf"  # resolve returns the string as-is (no cwd joining)

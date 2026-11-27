"""Tests for the MCP tool functions, called directly (without an MCP client)."""

from importlib import resources

import pytest

from prodimopy_mcp.tools import introspection, knowledge, notebooks

DATA_SYNCED = resources.files("prodimopy_mcp.data").joinpath("docs/manifest.json").is_file()
needs_data = pytest.mark.skipif(not DATA_SYNCED, reason="data not generated (run: pixi run sync-data)")


def test_list_read_functions_finds_read_prodimo() -> None:
    """The installed prodimopy provides ``read_prodimo`` in the disk read module."""
    names = [entry["name"] for entry in introspection.list_read_functions(module="read_disk")]
    assert "read_prodimo" in names


def test_describe_function_returns_docstring() -> None:
    """``describe_function`` returns the signature and docstring of a prodimopy function."""
    result = introspection.describe_function("read_prodimo", module="read_disk")
    assert result is not None
    assert result["doc"]


@needs_data
def test_search_docs_finds_pages() -> None:
    """``search_docs`` finds documentation pages and returns their URLs."""
    results = knowledge.search_docs("plot", max_results=2)
    assert 0 < len(results) <= 2
    assert all(r["url"].startswith("https://prodimopy.readthedocs.io/") for r in results)


@needs_data
def test_list_notebooks_returns_bundled_notebooks() -> None:
    """``list_notebooks`` lists the bundled example notebooks."""
    assert len(notebooks.list_notebooks()) > 0


@pytest.mark.parametrize(
    "list_tool, modules",
    [
        (introspection.list_read_functions, introspection._READ_MODULES),
        (introspection.list_plot_functions, introspection._PLOT_MODULES),
        (introspection.list_slab_functions, introspection._SLAB_MODULES),
    ],
)
def test_every_module_has_entries(list_tool, modules: dict) -> None:
    """Every module of a list tool provides at least one function or class."""
    for module in modules:
        assert list_tool(module=module), f"no entries for module {module}"


@pytest.mark.parametrize(
    "module, name",
    [
        ("slab_models", "read_slab"),
        ("slab_models", "run_slab"),
        ("slab_lines", "read_hitran"),
        ("slab_physics", "planck"),
        ("slab_plot", "plot_spectrum"),
    ],
)
def test_list_slab_functions_finds_functions(module: str, name: str) -> None:
    """``list_slab_functions`` finds the main functions of the slab modules."""
    entries = introspection.list_slab_functions(module=module)
    assert any(e["name"] == name and e["kind"] == "function" for e in entries)


def test_list_slab_functions_lists_classes_and_classmethods() -> None:
    """Classes (with the constructor signature) and class methods are listed."""
    entries = introspection.list_slab_functions(module="slab_models")
    species = next(e for e in entries if e["kind"] == "class" and e["name"] == "Species")
    assert species["signature"].startswith("(")
    assert species["signature"] != "(...)"
    assert any(
        e["class"] == "Species" and e["name"] == "from_hitran" and e["kind"] == "classmethod"
        for e in entries
        if "class" in e
    )


def test_list_slab_functions_keyword_filter() -> None:
    """The keyword filters by name or docstring."""
    entries = introspection.list_slab_functions(keyword="hitran")
    names = {e["name"] for e in entries}
    assert "read_hitran" in names
    assert "plot_spectrum" not in names


def test_list_plot_functions_infers_slab_module() -> None:
    """The keyword 'slab' restricts the plot search to ``slab_plot``."""
    entries = introspection.list_plot_functions(keyword="slab")
    assert entries
    assert {e["module"] for e in entries} == {"slab_plot"}


def test_infer_module_ignores_case_of_synonyms() -> None:
    """Synonyms with capital letters (e.g. 'ALMA simulation') are found."""
    assert introspection._infer_module("an alma simulation", introspection._READ_MODULE_SYNONYMS) == "read_casasim"


@pytest.mark.parametrize("old, new", [("read_slab", "slab_models"), ("plot_slab", "slab_plot")])
def test_removed_module_gives_helpful_error(old: str, new: str) -> None:
    """The removed slab modules give an error that names the new module."""
    with pytest.raises(ValueError, match=new):
        introspection.list_read_functions(module=old)
    with pytest.raises(ValueError, match=new):
        introspection.describe_function("x", module=old)


def test_unknown_module_gives_error() -> None:
    """An unknown module gives an error that lists the valid modules."""
    with pytest.raises(ValueError, match="read_disk"):
        introspection.list_read_functions(module="nonsense")


def test_describe_function_class() -> None:
    """``describe_function`` describes a class with its constructor signature."""
    result = introspection.describe_function("SlabModel", module="slab_models")
    assert result is not None
    assert result["kind"] == "class"
    assert result["doc"]


def test_describe_function_classmethod() -> None:
    """``describe_function`` finds a class method, restricted to its class."""
    result = introspection.describe_function("from_hitran", class_name="Species")
    assert result is not None
    assert result["module"] == "slab_models"
    assert result["kind"] == "classmethod"
    assert "cls" not in result["signature"]


def test_describe_function_class_name_restricts() -> None:
    """With ``class_name``, a module-level function of the same name is not returned."""
    assert introspection.describe_function("read_slab", class_name="Species") is None

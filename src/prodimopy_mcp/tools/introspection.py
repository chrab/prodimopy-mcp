import inspect
import re
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

from prodimopy import read as read_disk_module
from prodimopy import read_mc as read_mc_module
from prodimopy.observables import read_casasim as read_casasim_module

from prodimopy import plot as plot_disk_module
from prodimopy import plot_models as plot_disk_models_module
from prodimopy import plot_mc as plot_mc_module
from prodimopy.observables import plot_casasim as plot_casasim_module

from prodimopy import slab_lines as slab_lines_module
from prodimopy import slab_models as slab_models_module
from prodimopy import slab_physics as slab_physics_module
from prodimopy import slab_plot as slab_plot_module

from prodimopy_mcp.server import mcp  # import the shared instance
from mcp.types import ToolAnnotations

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

_READ_MODULES = {
    "read_disk": read_disk_module,
    "read_mc": read_mc_module,
    "read_casasim": read_casasim_module,
}

_PLOT_MODULES = {
    "plot_disk": plot_disk_module,
    "plot_disk_models": plot_disk_models_module,
    "plot_mc": plot_mc_module,
    "slab_plot": slab_plot_module,
    "plot_casasim": plot_casasim_module,
}

_SLAB_MODULES = {
    "slab_models": slab_models_module,
    "slab_lines": slab_lines_module,
    "slab_physics": slab_physics_module,
    "slab_plot": slab_plot_module,
}

_ALL_MODULES = {**_READ_MODULES, **_PLOT_MODULES, **_SLAB_MODULES}

# Module aliases of prodimopy < 2.9. The slab code was restructured into the
# slab_* modules; the old modules were removed. Used for a helpful error message.
_REMOVED_MODULES = {
    "read_slab": "slab_models",
    "run_slab": "slab_models",
    "plot_slab": "slab_plot",
}


# Synonym -> module alias, used to auto-restrict the search when the caller
# doesn't pass an explicit `module` but the keyword clearly implies one.
# Checked in this order; first match wins.
_PLOT_MODULE_SYNONYMS = [
    ("plot_disk", ["disk", "protoplanetary disk", "protoplanetary disk model", "prodimo model", "plot disk"]),
    ("slab_plot", ["slab"]),
    ("plot_mc", ["molecular cloud", "0d chemistry", "0d model", " mc "]),
    ("plot_casasim", ["CASA simulation", "ALMA simulation", "ALMA observables"]),
    ("plot_disk_models", ["compare", "comparison", "multiple model", "several models", "model grid"]),
]

_READ_MODULE_SYNONYMS = [
    ("read_disk", ["disk", "protoplanetary disk", "protoplanetary disk model", "prodimo model", "read disk"]),
    ("read_mc", ["molecular cloud", "0d chemistry", "0d model", " mc "]),
    ("read_casasim", ["CASA simulation", "ALMA simulation", "ALMA observables"]),
]

Synonyms = list[tuple[str, list[str]]]


def _infer_module(keyword: str, synonymsmap: Synonyms) -> str | None:
    """Return the module alias whose synonyms occur in ``keyword``, or ``None``."""
    kw = f" {keyword.lower()} "
    for module_alias, synonyms in synonymsmap:
        if any(syn.lower() in kw for syn in synonyms):
            return module_alias
    return None


def _check_module(module: str, modules: dict[str, ModuleType]) -> None:
    """Raise a ``ValueError`` if ``module`` is not a key of ``modules``.

    The message names the new module if ``module`` is an alias of a removed
    prodimopy module (e.g. ``read_slab``).
    """
    if module in modules:
        return
    if module in _REMOVED_MODULES:
        raise ValueError(
            f"Module '{module}' was removed from prodimopy. Use module '{_REMOVED_MODULES[module]}' "
            "of list_slab_functions instead."
        )
    raise ValueError(f"Unknown module '{module}'. Must be one of: {', '.join(modules)}")


def _signature(obj: object) -> str:
    """Return the signature of a function or class as a string, or ``'(...)'``."""
    try:
        return str(inspect.signature(obj))
    except (ValueError, TypeError):
        return "(...)"


def _method_kind(cls: type, name: str) -> str:
    """Return ``'classmethod'``, ``'staticmethod'`` or ``'method'`` for a class member."""
    raw = inspect.getattr_static(cls, name)
    if isinstance(raw, classmethod):
        return "classmethod"
    if isinstance(raw, staticmethod):
        return "staticmethod"
    return "method"


def _is_routine(obj: object) -> bool:
    """True for functions, static methods and (bound) class methods."""
    return inspect.isfunction(obj) or inspect.ismethod(obj)


def _iter_entries(modules: dict[str, ModuleType]) -> Iterator[dict]:
    """Yield an entry for each public function, class and method of the modules.

    Only objects defined in the module itself are included (no imported names).
    Each class gives one entry for the class itself (signature of the constructor)
    and one entry for each public method, class method and static method that is
    defined in prodimopy.

    Parameters
    ----------
    modules : dict[str, ModuleType]
        Module alias -> module object.

    Yields
    ------
    dict
        Keys ``module``, ``kind`` (``function``, ``class``, ``method``,
        ``classmethod`` or ``staticmethod``), ``class`` (classes and methods only),
        ``name``, ``signature`` and ``doc`` (full docstring).
    """
    for mod_name, mod in modules.items():
        for name, obj in inspect.getmembers(mod):
            if name.startswith("_") or getattr(obj, "__module__", None) != mod.__name__:
                continue
            if inspect.isfunction(obj):
                yield {
                    "module": mod_name,
                    "kind": "function",
                    "name": name,
                    "signature": _signature(obj),
                    "doc": inspect.getdoc(obj) or "",
                }
            elif inspect.isclass(obj):
                yield {
                    "module": mod_name,
                    "kind": "class",
                    "class": name,
                    "name": name,
                    "signature": _signature(obj),
                    "doc": inspect.getdoc(obj) or "",
                }
                for meth_name, meth in inspect.getmembers(obj, predicate=_is_routine):
                    if meth_name.startswith("_"):
                        continue
                    if not (getattr(meth, "__module__", None) or "").startswith("prodimopy"):
                        continue
                    yield {
                        "module": mod_name,
                        "kind": _method_kind(obj, meth_name),
                        "class": name,
                        "name": meth_name,
                        "signature": _signature(meth),
                        "doc": inspect.getdoc(meth) or "",
                    }


def _list_functions(
    modules: dict[str, ModuleType],
    synonymsmap: Synonyms,
    keyword: str | None = None,
    module: str | None = None,
) -> list[dict]:
    """
    Helper function that lists functions/classes in the given modules, optionally filtered by keyword and/or module.

    Parameters:
        modules: A dictionary mapping module names to module objects.
        synonymsmap: A list of (module alias, synonyms) pairs, used to infer the module from the keyword.
        keyword: An optional keyword to filter functions/classes by name or docstring.
        module: An optional module name to restrict the search to a specific module.

    Returns:
        A list of dictionaries, each containing information about a function/class/method:
            - 'module': The module name.
            - 'kind': 'function', 'class', 'method', 'classmethod' or 'staticmethod'.
            - 'class': The class name (classes and methods only).
            - 'name': The function/class/method name.
            - 'signature': The signature (for a class: of its constructor).
            - 'doc': The first paragraph of the docstring.

    """
    if module is not None:
        _check_module(module, modules)

    inferred = None
    if module is None and keyword:
        inferred = _infer_module(keyword, synonymsmap)

    active_alias = module or inferred
    modules_to_search = {active_alias: modules[active_alias]} if active_alias else modules

    # if we inferred the module from the keyword (e.g. "slab" -> slab_plot),
    # don't also apply that same keyword as a text filter within the module,
    # since it already did its job selecting the module and might otherwise
    # wrongly exclude functions whose docstrings don't repeat the word.
    text_filter = keyword.lower() if (keyword and not inferred) else None

    results = []
    for entry in _iter_entries(modules_to_search):
        if text_filter and text_filter not in (entry["name"] + entry["doc"]).lower():
            continue
        results.append({**entry, "doc": entry["doc"].split("\n\n")[0]})
    return results


@mcp.tool(annotations=READ_ONLY)
def list_read_functions(keyword: str | None = None, module: str | None = None) -> list[dict]:
    """
    List prodimopy functions/classes for reading ProDiMo model output.

    prodimopy spreads reading across three modules:
    - read_disk: reading standard disk model output (or just read)
    - read_mc: reading molecular cloud model output (0D chemistry models)
    - read_casasim: reading synthetic observations/observables from CASA simulations

    Slab models are not covered here: use list_slab_functions (e.g. keyword 'read'),
    the slab reading functions are in the module slab_models.

    Optionally filter by a keyword matching name or docstring (e.g. 'sed', 'line'),
    and/or restrict to one module explicitly (one of: read_disk, read_mc, read_casasim).
    If module is not given but the keyword clearly refers to one of the specialised
    modules (e.g. 'Molecular Cloud', 'ALMA simulation'), the search is automatically
    restricted to that module.

    Each entry has the keys module, kind (function, class, method, classmethod or
    staticmethod), class (classes and methods only), name, signature and doc
    (first paragraph of the docstring).
    """
    return _list_functions(_READ_MODULES, _READ_MODULE_SYNONYMS, keyword, module)


@mcp.tool(annotations=READ_ONLY)
def list_plot_functions(keyword: str | None = None, module: str | None = None) -> list[dict]:
    """
    List prodimopy functions/classes for plotting ProDiMo model output.

    prodimopy spreads plotting across five modules:
    - plot_disk: general/standard single-model disk plots (SEDs, line profiles, structure, etc.)
    - plot_disk_models: comparing/plotting multiple disk models together
    - plot_mc: plots for molecular cloud models (0D chemistry models)
    - slab_plot: plots for slab models (spectra, rotation diagrams, populations, fits)
    - plot_casasim: plots for synthetic observations/observables from CASA simulations

    Optionally filter by a keyword matching name or docstring (e.g. 'sed', 'line'),
    and/or restrict to one module explicitly (one of: plot_disk, plot_disk_models, plot_mc,
    slab_plot, plot_casasim).
    If module is not given but the keyword clearly refers to one of the specialised
    modules (e.g. 'slab', 'Molecular Cloud', 'compare models'), the search is automatically
    restricted to that module.

    Each entry has the keys module, kind (function, class, method, classmethod or
    staticmethod), class (classes and methods only), name, signature and doc
    (first paragraph of the docstring).
    """
    return _list_functions(_PLOT_MODULES, _PLOT_MODULE_SYNONYMS, keyword, module)


@mcp.tool(annotations=READ_ONLY)
def list_slab_functions(keyword: str | None = None, module: str | None = None) -> list[dict]:
    """
    List prodimopy functions/classes for slab models (setting up, running, reading,
    fitting and plotting).

    prodimopy spreads the slab code across four modules:
    - slab_models: the model classes (Species, Slab, Background, SpectralGrid, NLTEOptions,
      SlabModel, VerticalSlabModel), running models and grids (run_slab, run_slab_grid,
      run_radial_slab), reading ProDiMo slab output (read_slab, read_overlap_spectra,
      read_1D_slab) and fitting observed spectra (Observation, ModelGrid, SlabFit, FitResult)
    - slab_lines: line data only (read_hitran, read_lamda, read_line_selection,
      partition_function, LineFilter, LamdaData)
    - slab_physics: the physics (Planck function, line profiles, escape probabilities,
      statistical equilibrium, convolution and rebinning)
    - slab_plot: plots (spectra, line fluxes, rotation diagrams, populations, fits)

    Optionally filter by a keyword matching name or docstring (e.g. 'read', 'hitran',
    'nlte', 'fit'), and/or restrict to one module explicitly (one of: slab_models,
    slab_lines, slab_physics, slab_plot).

    Each entry has the keys module, kind (function, class, method, classmethod or
    staticmethod), class (classes and methods only), name, signature and doc
    (first paragraph of the docstring). For a class, the signature is the one of its
    constructor. Many models are created with class methods, e.g. Species.from_hitran.
    """
    return _list_functions(_SLAB_MODULES, [], keyword, module)


@mcp.tool(annotations=READ_ONLY)
def describe_function(name: str, module: str | None = None, class_name: str | None = None) -> dict | None:
    """
    Return the full docstring and signature for a named prodimopy function, class or method.

    Use this after list_read_functions, list_plot_functions or list_slab_functions to get
    the complete parameter documentation for a specific function. For a class, the
    signature is the one of its constructor.

    Parameters
    ----------
    name : str
        The exact function, class or method name to look up (e.g. ``'plot_lineprofile'``,
        ``'read_prodimo'``, ``'Species'``, ``'from_hitran'``).

    module : str, optional
        Restrict the search to a specific module (e.g. ``'plot_disk'``,
        ``'read_disk'``, ``'slab_models'``). If omitted all modules are searched.

    class_name : str, optional
        Restrict the search to a specific class and its methods (e.g. ``'Plot'``,
        ``'PlotModels'``, ``'Species'``). If omitted all classes are searched.

    Returns
    -------
    dict or None
        A dict with keys ``module``, ``kind``, ``class`` (classes and methods only),
        ``name``, ``signature``, and ``doc`` (full docstring), or ``None`` if not found.
    """
    if module is not None:
        _check_module(module, _ALL_MODULES)
        modules_to_search = {module: _ALL_MODULES[module]}
    else:
        # slab_plot is in _PLOT_MODULES and _SLAB_MODULES, the dict keeps it once
        modules_to_search = _ALL_MODULES

    for entry in _iter_entries(modules_to_search):
        if entry["name"] != name:
            continue
        if class_name is not None and entry.get("class") != class_name:
            continue
        return entry
    return None


def _prodimopy_root() -> Path:
    """Return the root directory of the installed prodimopy package."""
    import prodimopy
    return Path(inspect.getfile(prodimopy)).parent


@mcp.tool(annotations=READ_ONLY)
def search_source(
    pattern: str,
    filename_glob: str = "*.py",
    max_results: int = 30,
    context_lines: int = 2,
) -> list[dict]:
    """Search the prodimopy source code for a regex pattern.

    Works with any install (editable or regular pip install) by locating
    the package root via ``inspect``.

    Args:
        pattern: A regular expression (case-insensitive) to search for.
            E.g. ``'DataLine'``, ``'def plot_sed'``, ``'species'``.
        filename_glob: Glob pattern to restrict which files are searched.
            Defaults to ``'*.py'`` (all Python source files).
            Examples: ``'read*.py'``, ``'plot*.py'``, ``'slab*.py'``.
        max_results: Maximum number of matching lines to return (default 30).
        context_lines: Number of lines of context to include before and after
            each match (default 2).
    """
    root = _prodimopy_root()
    regex = re.compile(pattern, re.IGNORECASE)
    matches = []
    for path in sorted(root.rglob(filename_glob)):
        if "__pycache__" in path.parts:
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, start=1):
            if regex.search(line):
                start = max(0, lineno - 1 - context_lines)
                end = min(len(lines), lineno + context_lines)
                matches.append({
                    "file": str(path.relative_to(root.parent)),
                    "line": lineno,
                    "match": line.rstrip(),
                    "context": lines[start:end],
                })
                if len(matches) >= max_results:
                    return matches
    return matches

"""Every script that runs inside the API image may import only what the API image installs."""

import ast
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

ROOT = Path(__file__).parents[2]
SCRIPTS_IN_API_IMAGE = ["scripts/demo_seed.py", "src/dataguard/ui/api_client.py"]


def declared(extra: str) -> set[str]:
    """The distribution names of one extra in pyproject.toml, in lower case."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    names = set()
    for requirement in project["optional-dependencies"][extra]:
        name = requirement.split(";")[0]
        for separator in "[<>=!~ ":
            name = name.split(separator)[0]
        names.add(name.lower())
    return names


def imported_modules(path: Path) -> set[str]:
    """The top-level modules a file imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


def test_the_demo_script_needs_only_packages_of_the_api_image():
    distributions = packages_distributions()
    api_packages = declared("api")
    missing = []
    for script in SCRIPTS_IN_API_IMAGE:
        for module in imported_modules(ROOT / script):
            if module in sys.stdlib_module_names or module == "dataguard":
                continue
            names = {name.lower() for name in distributions.get(module, [module])}
            if not names & api_packages:
                missing.append(f"{script}: {module}")
    assert missing == []


def test_the_ui_package_imports_nothing_at_start():
    """``dataguard.ui`` is imported by the demo script, so its ``__init__`` must stay empty."""
    assert imported_modules(ROOT / "src/dataguard/ui/__init__.py") == set()

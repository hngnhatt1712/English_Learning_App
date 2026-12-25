"""The app must run without research/ and its packages: production never installs them."""
import ast
import configparser
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
FORBIDDEN = {"research", "numpy", "scipy", "matplotlib"}


def forbidden_imports(source: str) -> set[str]:
    """Find static imports and literal ``import_module("...")`` or ``__import__("...")`` calls."""
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names.append(node.module or "")
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if called in {"import_module", "__import__"}:
                names.append(str(node.args[0].value))
    return {name.split(".")[0] for name in names} & FORBIDDEN


def test_app_does_not_import_research_or_its_packages():
    files = sorted((BACKEND / "app").rglob("*.py"))
    assert len(files) > 50
    found = {
        str(path.relative_to(BACKEND)): names
        for path in files if (names := forbidden_imports(path.read_text(encoding="utf-8-sig")))
    }
    assert found == {}


@pytest.mark.parametrize("source, expected", [
    ("import numpy as np", {"numpy"}),
    ("def f():\n    from scipy.optimize import minimize", {"scipy"}),
    ("from research.fsrs import optimizer", {"research"}),
    ("import importlib\nimportlib.import_module('matplotlib.figure')", {"matplotlib"}),
    ("__import__('numpy')", {"numpy"}),
    ("from .research import x\nimport numpydoc\nx = 'numpy'", set()),
])
def test_the_scan_itself(source, expected):
    assert forbidden_imports(source) == expected


@pytest.mark.parametrize("name", ["requirements.txt", "requirements-dev.txt"])
def test_production_and_test_requirements_stay_free_of_research_packages(name):
    data = (BACKEND / name).read_bytes()
    text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8").lower()
    lines = [line.strip() for line in text.splitlines()]
    assert not [line for line in lines if line.startswith(tuple(FORBIDDEN)) or "requirements-research" in line]


def test_plain_pytest_does_not_collect_research_tests():
    # tests.run_all lists tests/test_*.py itself; plain pytest follows this setting.
    config = configparser.ConfigParser()
    config.read(BACKEND / "pytest.ini", encoding="utf-8")
    assert config["pytest"]["testpaths"].split() == ["tests"]

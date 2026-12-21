"""X01 / X04. Test helpers must stay out of the runtime import graph."""
import ast
from pathlib import Path


def test_no_runtime_imports_from_fixture_or_test_packages():
    root = Path(__file__).resolve().parents[2]
    for package in ("engine", "tools", "viewer"):
        for path in (root / package).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                modules = []
                if isinstance(node, ast.Import):
                    modules = [name.name for name in node.names]
                if isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                for module in modules:
                    assert module.split(".")[0] not in {"tests", "fixtures", "pytest"}, (path, module)

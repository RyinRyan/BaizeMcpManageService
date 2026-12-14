"""Code style guards: production modules import only at module level and every Python file opens with a docstring."""

import ast
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
PRODUCTION = [BASE / "main.py", BASE / "pack.py", *sorted((BASE / "src").rglob("*.py"))]
TRACKED = [*PRODUCTION, *sorted((BASE / "tests").rglob("*.py"))]

# Function-level imports that production code still needs, each with its reason. Only remove entries.
FUNCTION_LEVEL_IMPORTS = set()


def function_level_imports(path):
    """Yield (function, imported module, line) for every import statement executed inside a function."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    yield function.name, alias.name, node.lineno
            elif isinstance(node, ast.ImportFrom):
                yield function.name, node.module or "", node.lineno


class CodeStyleTests(unittest.TestCase):
    def test_production_modules_import_at_module_level(self):
        offenders = []
        for path in PRODUCTION:
            relative = path.relative_to(BASE).as_posix()
            for function, module, line in function_level_imports(path):
                if (relative, function, module) not in FUNCTION_LEVEL_IMPORTS:
                    offenders.append(f"{relative}:{line} imports {module} inside {function}()")
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_function_level_import_allowlist_matches_the_code(self):
        present = set()
        for path in PRODUCTION:
            relative = path.relative_to(BASE).as_posix()
            present.update((relative, function, module) for function, module, _ in function_level_imports(path))
        self.assertEqual(FUNCTION_LEVEL_IMPORTS - present, set(), "remove allowlist entries that no longer match")

    def test_every_python_file_starts_with_a_docstring(self):
        missing = [
            path.relative_to(BASE).as_posix()
            for path in TRACKED
            if not ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))
        ]
        self.assertEqual(missing, [], "files without a module docstring")


if __name__ == "__main__":
    unittest.main()

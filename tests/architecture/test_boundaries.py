"""Enforce static dependency boundaries, import safety and Python coding conventions."""

import ast
import unittest
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAYERS = {
    "database": ("src.mcp_management", "src.mcp_runtime", "fastapi", "fastmcp"),
    "tool_definition": ("src.mcp_runtime", "src.mcp_management"),
    "mcp_management": ("src.mcp_runtime",),
    "mcp_runtime": ("src.mcp_management",),
}
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def imports(tree, package):
    """Resolve import x, from x import y and relative imports, including parent package imports."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                yield node.lineno, f"{base}.{alias.name}"


def forbidden(source, target):
    if source == "src.mcp_runtime.app":
        return False  # Composition root installs the management API.
    layer = source.split(".")[1]
    return any(target == prefix or target.startswith(prefix + ".") for prefix in LAYERS.get(layer, ()))


def condition_size(node):
    if isinstance(node, ast.BoolOp):
        return sum(condition_size(value) for value in node.values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return condition_size(node.operand)
    return 1


def public_functions(tree):
    for node in tree.body:
        for item in node.body if isinstance(node, ast.ClassDef) else [node]:
            if isinstance(item, FUNCTIONS) and not item.name.startswith("_"):
                yield item


class ArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = [ROOT / "main.py", ROOT / "pack.py"]
        for folder in ("src", "tests"):
            paths.extend(sorted((ROOT / folder).rglob("*.py")))
        cls.files = {p.relative_to(ROOT): p.read_text(encoding="utf-8") for p in paths}
        cls.trees = {p: ast.parse(source, filename=str(p)) for p, source in cls.files.items()}

    def test_dependency_direction_and_cycles(self):
        modules = {
            ".".join(path.with_suffix("").parts).removesuffix(".__init__"): path
            for path in self.trees
            if path.parts[0] == "src"
        }
        graph = TopologicalSorter()
        errors = []
        for source, path in modules.items():
            package = ".".join(path.parent.parts)
            for line, target in imports(self.trees[path], package):
                if forbidden(source, target):
                    errors.append(f"{path}:{line} forbidden dependency on {target}")
                dependency = target if target in modules else target.rpartition(".")[0]
                if dependency in modules and dependency != source:
                    graph.add(source, dependency)
        try:
            graph.prepare()
        except CycleError as exc:
            errors.append("Dependency cycle: " + " -> ".join(exc.args[1]))
        self.assertFalse(errors, "\n".join(errors))

    def test_codecheck_line_length_and_conditions(self):
        errors = []
        for path, source in self.files.items():
            for number, line in enumerate(source.splitlines(), 1):
                if len(line) > 120:
                    errors.append(f"{path}:{number} G.FMT.02 line longer than 120 characters")
            for node in ast.walk(self.trees[path]):
                if isinstance(node, (ast.If, ast.While)) and condition_size(node.test) > 3:
                    errors.append(f"{path}:{node.lineno} G.CTL.03 more than three conditions")
        self.assertFalse(errors, "\n".join(errors))

    def test_no_redundant_attribute_assignments(self):
        errors = []
        for path, tree in self.trees.items():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                    continue
                target = node.targets[0]
                if isinstance(target, ast.Attribute) and ast.unparse(target) == ast.unparse(node.value):
                    errors.append(f"{path}:{node.lineno} redundant assignment to {ast.unparse(target)}")
        self.assertFalse(errors, "\n".join(errors))

    def test_public_return_types(self):
        errors = [
            f"{path}:{fn.lineno} missing return annotation for {fn.name}"
            for path, tree in self.trees.items()
            if path.parts[0] != "tests"
            for fn in public_functions(tree)
            if not fn.returns
        ]
        self.assertFalse(errors, "\n".join(errors))

    def test_client_factories_and_import_time_initialization(self):
        errors = []
        for path, tree in self.trees.items():
            if path.parts[0] != "src":
                continue
            aliases = {}
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for item in node.names:
                        aliases[item.asname or item.name] = item.name
                elif isinstance(node, ast.ImportFrom):
                    for item in node.names:
                        aliases[item.asname or item.name] = f"{node.module}.{item.name}"
            for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
                head, dot, rest = ast.unparse(call.func).partition(".")
                name = aliases.get(head, head) + dot + rest
                if name in {"httpx.Client", "httpx.AsyncClient", "httpx2.Client", "httpx2.AsyncClient"}:
                    if path.as_posix() != "src/utils/outbound.py":
                        errors.append(f"{path}:{call.lineno} use the shared outbound client factory")
            for statement in tree.body:
                if not isinstance(statement, (ast.Assign, ast.AnnAssign, ast.Expr)):
                    continue
                for call in (node for node in ast.walk(statement) if isinstance(node, ast.Call)):
                    name = ast.unparse(call.func)
                    target = aliases.get(name, name).split(".")[-1]
                    if target in {
                        "settings",
                        "load_config",
                        "database_url",
                        "create_engine",
                        "get_engine",
                        "start_scheduler",
                    }:
                        errors.append(f"{path}:{call.lineno} import-time initialization: {name}()")
        self.assertFalse(errors, "\n".join(errors))

    def test_rule_examples(self):
        tree = ast.parse("from ..mcp_runtime import app\nfrom src import mcp_runtime as runtime")
        for _, target in imports(tree, "src.database"):
            self.assertTrue(forbidden("src.database.conn", target))
        self.assertFalse(forbidden("src.database.conn", "fastapi_pagination.ext.sqlalchemy"))
        self.assertEqual(condition_size(ast.parse("a and not (b or c or d)", mode="eval").body), 4)

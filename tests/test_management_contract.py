"""Check that all original decorated REST operations are installed by the single host."""
import ast
from pathlib import Path
import unittest

BASE = Path(__file__).resolve().parents[1]


class ManagementContractTests(unittest.TestCase):
    def test_route_inventory(self):
        def routes(file):
            source = ast.parse((BASE / 'src/mcp_management/routers' / file).read_text(encoding="utf-8"))
            return {(dec.func.attr, dec.args[0].value)
                    for fn in source.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for dec in fn.decorator_list if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr in {"get", "post", "put", "delete"}}
        self.assertEqual(routes("api_marketplace.py"),
                         {("post", "/tool"), ("get", "/tool"), ("get", "/tool/{tool_id}"),
                          ("delete", "/tool/{tool_id}"), ("put", "/tool/{tool_id}"), ("post", "/servers"), ("get", "/servers"),
                          ("get", "/servers/{server_id}"), ("put", "/servers/{server_id}"),
                          ("delete", "/servers/{server_id}")})
        self.assertEqual(routes("baize_agent.py"), {("post", "/tool"), ("delete", "/tool/{app_id}")})
        self.assertEqual(routes("mcp_marketplace.py"), set())

    def test_internal_imports_resolve_in_archive(self):
        for file in [*BASE.glob("src/**/*.py"), BASE / "main.py"]:
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in {"src", "runtime"}:
                    module = BASE.joinpath(*node.module.split("."))
                    self.assertTrue(module.with_suffix(".py").is_file() or module.is_dir(),
                                    f"{file.name} imports missing module {node.module}")

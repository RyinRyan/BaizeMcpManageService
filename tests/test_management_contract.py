"""Check that all original decorated REST operations are installed by the single host."""
import ast
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


class ManagementContractTests(unittest.TestCase):
    def test_management_routes_under_context_path(self):
        import asyncio
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        import httpx

        from src.config.settings import load_settings

        config = {"server": {"context_path": "/platform/catalog"},
                  "nacos": {"server_addresses": "unused", "data_id": "test"}}
        remote = ("database: {url: 'postgresql+psycopg://localhost/test'}\n"
                  "mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}")
        snapshot = load_settings(config, lambda *args: remote)
        with (
            patch("src.config.settings.database_url", return_value=snapshot["database"]["url"]),
            patch("src.config.settings.pool_options", return_value={}),
        ):
            from src.mcp_runtime.app import create_app
        with patch("src.mcp_runtime.app.settings", return_value=snapshot):
            app = create_app()

        async def check():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                         trust_env=False) as client:
                for route in ("/api_mkt/tool", "/bz_router/tool"):
                    self.assertEqual((await client.post(route)).status_code, 404)
                    self.assertEqual((await client.post("/platform/catalog" + route)).status_code, 422)
                response = await client.get("/platform/catalog/api_mkt/tool/")
                self.assertEqual(response.status_code, 307)
                self.assertEqual(response.headers["location"], "http://test/platform/catalog/api_mkt/tool")

        with TemporaryDirectory() as directory:
            app.error_directory = Path(directory)
            from sqlalchemy import create_engine
            with patch("src.database.conn.get_engine", return_value=create_engine("sqlite://")):
                asyncio.run(check())

    def test_author_directory_reaches_management_routes_after_startup(self):
        import asyncio
        from types import SimpleNamespace
        from unittest.mock import patch

        import httpx
        from fastapi import Request

        from src.config.settings import load_settings

        config = {"server": {"context_path": "/platform/catalog"},
                  "nacos": {"server_addresses": "unused", "data_id": "test"}}
        remote = ("database: {url: 'postgresql+psycopg://localhost/test'}\n"
                  "mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\ntextwise: {url: 'https://directory.example'}")
        snapshot = load_settings(config, lambda *args: remote)
        with (
            patch("src.config.settings.database_url", return_value=snapshot["database"]["url"]),
            patch("src.config.settings.pool_options", return_value={}),
        ):
            from src.mcp_runtime.app import create_app, install_management
        from src.mcp_management.services.author_display import display_response

        roots = []

        def management(app):
            roots.append(app)
            install_management(app)

        def lookup(request):
            return httpx.Response(200, json={"code": 200, "data": {"fullName": "张三"}})

        def textwise(url, timeout):
            return httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(lookup))

        with patch("src.mcp_runtime.app.settings", return_value=snapshot), \
                patch("src.mcp_runtime.app.install_management", side_effect=management), \
                patch("src.mcp_runtime.app.textwise_client", side_effect=textwise):
            app = create_app()

            @roots[0].get("/author-probe")
            def author_probe(request: Request):
                row = SimpleNamespace(author="a001")
                display_response(request, None, [row])
                return {"author": row.author}

            async def check():
                messages = asyncio.Queue()
                messages.put_nowait({"type": "lifespan.startup"})
                events = []

                async def receive():
                    return await messages.get()

                async def send(message):
                    events.append(message)

                # Uvicorn starts the outermost app: the context-path host, not the FastAPI app that owns the routes.
                startup = asyncio.create_task(app({"type": "lifespan"}, receive, send))
                while not events:
                    await asyncio.sleep(0.01)
                self.assertEqual(events[0]["type"], "lifespan.startup.complete", events[0])
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                             trust_env=False) as client:
                    response = await client.get("/platform/catalog/author-probe")
                messages.put_nowait({"type": "lifespan.shutdown"})
                await startup
                self.assertEqual([message["type"] for message in events],
                                 ["lifespan.startup.complete", "lifespan.shutdown.complete"])
                self.assertEqual(response.json(), {"author": "张三 001"})

            asyncio.run(check())

    def test_route_inventory(self):
        def routes(file):
            source = ast.parse((BASE / 'src/mcp_management/routers' / file).read_text(encoding="utf-8"))
            result = set()
            for fn in source.body:
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for dec in fn.decorator_list:
                    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                        if dec.func.attr in {"get", "post", "put", "delete"}:
                            result.add((dec.func.attr, dec.args[0].value))
            return result

        self.assertEqual(routes("api_marketplace.py"),
                         {("post", "/tool"), ("get", "/tool"), ("get", "/tool/{tool_id}"),
                          ("delete", "/tool/{tool_id}"), ("put", "/tool/{tool_id}"), ("post", "/servers"),
                          ("get", "/servers"),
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

    def test_market_author_cache(self):
        import asyncio
        from types import SimpleNamespace
        from unittest.mock import patch

        import httpx

        from src.mcp_management.services.author_display import AuthorDirectory

        calls = []

        def lookup(request):
            author = request.url.params["user_id"]
            self.assertEqual(request.url.path, "/v1/library/user-info")
            calls.append(author)
            if author == "bad":
                raise httpx.ReadTimeout("timeout")
            return httpx.Response(200, json={"code": 200, "data": {"fullName": "张三"}})

        async def exercise():
            async with httpx.AsyncClient(base_url="https://directory.example",
                    transport=httpx.MockTransport(lookup)) as client:
                directory = AuthorDirectory(client, capacity=2)

                def records():
                    return [SimpleNamespace(author=key) for key in ["a001", "a001", "bad", None]]
                rows = records()
                with patch("src.mcp_management.services.author_display.monotonic", return_value=0):
                    await directory.populate(rows)
                    rows = records()
                    await directory.populate(rows)
                self.assertEqual([r.author for r in rows], ["张三 001", "张三 001", "bad", None])
                self.assertEqual(calls.count("a001"), 1)
                self.assertEqual(calls.count("bad"), 2)
                rows = records()
                with patch("src.mcp_management.services.author_display.monotonic", return_value=86400):
                    await directory.populate(rows[:1])
                self.assertEqual(calls.count("a001"), 2)
                others = [SimpleNamespace(author=key) for key in ["p_demo", "WX007"]]
                await directory.populate(others)
                self.assertEqual([r.author for r in others], ["张三 p_demo", "张三 WX007"])
                self.assertNotIn("a001", directory.cache)

        asyncio.run(exercise())

    def test_market_author_page_waits_for_queued_lookups(self):
        import asyncio
        from types import SimpleNamespace

        import httpx

        from src.mcp_management.services.author_display import AuthorDirectory

        async def respond(request):
            await asyncio.sleep(1.1)
            return httpx.Response(200, json={"code": 200, "data": {"fullName": "张三"}})

        async def exercise():
            async with httpx.AsyncClient(base_url="https://directory.example",
                                         transport=httpx.MockTransport(respond)) as client:
                rows = [SimpleNamespace(author=f"a{i:03}") for i in range(17)]
                await AuthorDirectory(client).populate(rows)
                self.assertEqual([row.author for row in rows], [f"张三 {i:03}" for i in range(17)])

        asyncio.run(exercise())

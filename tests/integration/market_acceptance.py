"""Run against an already started Baize test service on the same host."""
import argparse
import asyncio
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import httpx


def document(name, origin, path):
    return {
        "openapi": "3.0.3",
        "info": {"title": name, "version": "1"},
        "servers": [{"url": origin}],
        "paths": {path: {"get": {
            "operationId": name, "description": "Read integration fixture",
            "responses": {"200": {"description": "OK", "content": {
                "application/json": {"schema": {"type": "object", "properties": {
                    "ok": {"type": "boolean"}}}}}}},
        }}},
    }


def mcp_client(url):
    """FastMCP client that ignores proxy settings, like the REST client below.

    The FastMCP default client reads HTTP(S)_PROXY / NO_PROXY and, on Windows, the system proxy.
    A corporate proxy cannot reach this machine's 127.0.0.1 and answers with an HTTP error, which
    the MCP client reports as "Server returned an error response" while initializing.
    """
    import httpx2
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    def factory(headers=None, auth=None, timeout=None, **kwargs):
        kwargs.setdefault("timeout", timeout if timeout is not None else httpx2.Timeout(30.0, read=300.0))
        return httpx2.AsyncClient(headers=headers, auth=auth, trust_env=False, **kwargs)

    return Client(StreamableHttpTransport(url, httpx_client_factory=factory))


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.name = "it_" + uuid4().hex[:12]
        self.rest = httpx.Client(base_url=BASE, headers={"x-user-id": self.name},
                                 timeout=30, trust_env=False)
        self.addCleanup(self.rest.close)

    def api(self, method, path, status, **kwargs):
        response = self.rest.request(method, path, **kwargs)
        print(f"{method:6} {path} -> {response.status_code}", flush=True)
        self.assertEqual(response.status_code, status, response.text[:800])
        body = response.json()
        self.assertEqual(body["code"], 200 if status < 400 else status)
        return body.get("data")

    def cleanup_resource(self, path):
        response = self.rest.delete(path)
        self.assertIn(response.status_code, (200, 404), f"Cleanup failed: {path} {response.status_code}")

    async def inspect_market(self, mcp, bound):
        async with mcp_client(BASE.rstrip("/") + mcp) as client:
            names = [item.name for item in await client.list_tools()]
            self.assertEqual(names, [self.name] if bound else [])
            if bound:
                result = await client.call_tool(self.name, {})
                self.assertFalse(result.is_error)

    def verify_page(self, collection, ids):
        filters = dict(filter=self.name, author=self.name, page=1, size=10, sort_by="updated_at", sort_order="desc")
        page = self.api("GET", collection, 200, params=filters)
        self.assertEqual(page["total"], len(ids))
        self.assertEqual([item["id"] for item in page["items"]], ids)

    def import_market_tool(self, tools, spec, origin, path):
        imported = self.api("POST", tools, 201, json=spec)
        for row in imported:
            self.addCleanup(self.cleanup_resource, tools + "/" + row["id"])
        self.assertEqual([row["name"] for row in imported], [self.name])
        duplicate = self.rest.post(tools, json=document(self.name, origin, path + "/duplicate"))
        self.assertEqual(duplicate.status_code, 400, duplicate.text[:800])
        self.assertEqual(duplicate.json()["message"], f"MCP工具名称“{self.name}”已存在，请更换名称后重试")
        return imported[0]["id"]

    def test_market_lifecycle(self):
        origin, hits = start_upstream(self)
        path = "/" + self.name
        spec = document(self.name, origin, path)
        tools = "/api_mkt/tool"
        servers = "/api_mkt/servers"
        tid = self.import_market_tool(tools, spec, origin, path)
        tool = tools + "/" + tid
        self.assertEqual(self.api("GET", tool, 200)["path"], path)
        self.verify_page(tools, [tid])
        payload = dict(name=self.name, description=self.name, endpoint=path, tool_list=[tid])
        self.api("POST", servers, 400, json={**payload, "tool_list": [tid, tid]})
        created = self.api("POST", servers, 201, json=payload)
        sid = created["id"]
        server = servers + "/" + sid
        self.api("PUT", server, 422, json={})
        self.api("PUT", server, 422, json={"tool_list": None})
        self.api("PUT", server, 400, json={"tool_list": [tid, tid]})
        self.addCleanup(self.cleanup_resource, server)
        self.assertEqual(created["tools_count"], 1)
        self.verify_page(servers, [sid])

        def bindings():
            return [item["id"] for item in self.api("GET", server, 200)["tools"]]
        self.assertEqual(bindings(), [tid])

        mcp = "/market/mcp" + path

        asyncio.run(self.inspect_market(mcp, True))
        self.assertEqual(hits, [path])
        updated = document(self.name, origin, path + "/v2")
        self.api("PUT", tool, 403, json=updated, headers={"x-user-id": "other"})
        saved = self.api("PUT", tool, 201, json=updated)
        self.assertEqual(saved["id"], tid)
        self.assertEqual(self.api("GET", tool, 200)["path"], path + "/v2")
        asyncio.run(self.inspect_market(mcp, True))
        self.assertEqual(hits, [path, path + "/v2"])
        self.api("PUT", server, 201, json={"description": "updated", "tool_list": []})
        self.assertEqual(bindings(), [])
        self.assertEqual(self.api("GET", server, 200)["description"], "updated")
        asyncio.run(self.inspect_market(mcp, False))
        self.api("PUT", server, 201, json={"tool_list": [tid]})
        self.assertEqual(bindings(), [tid])
        self.api("DELETE", server, 200)
        self.api("GET", server, 404)
        self.verify_page(servers, [])
        self.assertEqual(self.rest.get(mcp).status_code, 404)
        self.assertEqual(self.api("GET", tool, 200)["id"], tid)
        self.api("DELETE", tool, 200)
        self.api("GET", tool, 404)
        self.verify_page(tools, [])

    def test_invalid_requests(self):
        self.api("GET", "/api_mkt/tool?sort_by=unknown", 422)
        self.api("GET", "/api_mkt/servers?sort_order=unknown", 422)
        self.api("POST", "/api_mkt/tool", 422, json={"openapi": "2.0"})
        self.api("GET", "/api_mkt/tool/not-a-uuid", 422)
        self.api("POST", "/api_mkt/servers", 400, json=dict(
            name=self.name, description=self.name, endpoint="/" + self.name,
            tool_list=[str(uuid4())]))

    def test_baize_registration(self):
        name = self.name
        app_id = str(uuid4())
        payload = dict(path="/workflows/run", operationId=name, appId=app_id,
                       properties={"city": {"type": "string", "required": True}})
        collection = "/bz_router/tool"
        path = collection + "/" + app_id
        result = self.api("POST", collection, 200, json=payload)
        self.addCleanup(self.cleanup_resource, path)
        self.assertEqual(result, [name])
        duplicate = self.rest.post(collection, json=payload)
        self.assertEqual((duplicate.status_code, duplicate.json()["code"], duplicate.json()["message"]),
                         (409, 409, f"[duplicate name] MCP工具名称“{name}”已存在，请更换名称后重试"),
                         duplicate.text[:800])

        async def anonymous_catalog():
            async with mcp_client(BASE + "/baize/mcp") as client:
                return [tool.name for tool in await client.list_tools()]
        self.assertEqual(asyncio.run(anonymous_catalog()), [])
        # AM may unregister without a user header.
        response = httpx.delete(BASE + path, trust_env=False)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.api("POST", collection, 200, json=payload), [name])
        self.api("DELETE", path, 200)
        self.api("DELETE", path, 404)


def start_upstream(case):
    hits = []

    class Upstream(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    case.addCleanup(upstream.server_close)
    thread = Thread(target=upstream.serve_forever, daemon=True)
    thread.start()
    case.addCleanup(upstream.shutdown)
    origin = f"http://127.0.0.1:{upstream.server_port}"
    return origin, hits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/baize-mcp-manage",
                        help="Service URL including its configured context path")
    parser.add_argument("cases", nargs="*", help="Optional unittest case names")
    args = parser.parse_args()
    BASE = args.base_url.rstrip("/")
    unittest.main(argv=[__file__, "-v", *args.cases])

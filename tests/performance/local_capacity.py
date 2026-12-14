"""Run isolated HTTP and MCP load against a temporary local PostgreSQL database only."""

import argparse
import asyncio
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import aiohttp
import httpx
from loguru import logger
from test_database_roundtrip import live_service

import src.config.settings as cfg
from src.database.conn import get_engine
from src.database.table.baize_table import Base as BaizeBase
from src.database.table.mcp_crud import Base as MarketBase
from src.database.table.mcp_crud import McpTool
from src.mcp_runtime.app import create_app
from src.utils.telemetry import REGISTRY


async def wave(base: str, count: int, rounds: int) -> None:
    connector = aiohttp.TCPConnector(limit=count, limit_per_host=count)
    timings = {"management": [], "mcp": []}
    errors = []
    timeout = aiohttp.ClientTimeout(total=60)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout, trust_env=False) as client:

        async def request(index: int) -> None:
            kind = "management" if index % 2 == 0 else "mcp"
            start = monotonic()
            try:
                if kind == "management":
                    async with client.get(base + "/api_mkt/tool?size=12", headers={"x-user-id": "local"}) as res:
                        body = await res.json()
                        if res.status != 200 or len(body["data"]["items"]) != 12:
                            raise ValueError("management response")
                else:
                    headers = {"Accept": "application/json, text/event-stream", "x-user-id": "local"}
                    payload = {"jsonrpc": "2.0", "id": index, "method": "tools/list", "params": {}}
                    async with client.post(base + "/market/mcp/local", json=payload, headers=headers) as res:
                        raw = await res.text()
                        if res.status != 200 or '"tools"' not in raw or '"localLookup"' not in raw:
                            raise ValueError(f"MCP response {res.status}: {raw[:150]}")
                timings[kind].append((monotonic() - start) * 1000)
            except Exception as exc:
                errors.append(str(exc) or type(exc).__name__)

        start = monotonic()
        for _ in range(rounds):
            await asyncio.gather(*(request(i) for i in range(count)))
        elapsed = monotonic() - start
    report = {
        "concurrency": count,
        "requests": count * rounds,
        "failed": len(errors),
        "seconds": round(elapsed, 2),
        "success_rps": round((count * rounds - len(errors)) / elapsed, 1),
    }
    for name, values in timings.items():
        values.sort()
        report[name] = {
            f"p{q}_ms": round(values[math.ceil(len(values) * q / 100) - 1], 1) for q in (50, 95, 99) if values
        }
    for key in ("db_pool_wait_seconds", "db_query_duration_seconds"):
        total = REGISTRY.get_sample_value(key + "_sum") or 0
        samples = REGISTRY.get_sample_value(key + "_count") or 1
        report[key + "_cumulative_mean_ms"] = round(1000 * total / samples, 2)
    print(json.dumps(report), flush=True)
    if errors:
        raise RuntimeError(errors[:2])


def run(rounds: int) -> None:
    engine = get_engine()
    MarketBase.metadata.create_all(engine)
    BaizeBase.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(
            McpTool.__table__.insert(),
            [
                dict(
                    name=f"demo{i}",
                    base_url="http://127.0.0.1:1",
                    path=f"/{i}",
                    method="GET",
                    author="local",
                    description="local",
                    route={},
                    input_schema={},
                    output_schema={},
                )
                for i in range(1000)
            ],
        )
    with live_service(create_app()) as url:
        base = url + cfg.settings()["server"]["context_path"]
        spec = {
            "openapi": "3.0.3",
            "info": {"title": "Load", "version": "1"},
            "servers": [{"url": "http://127.0.0.1:1"}],
            "paths": {"/local": {"get": {"operationId": "localLookup", "responses": {"200": {"description": "OK"}}}}},
        }
        with httpx.Client(base_url=base, trust_env=False, headers={"x-user-id": "local"}) as client:
            tid = client.post("/api_mkt/tool", json=spec).raise_for_status().json()["data"][0]["id"]
            client.post(
                "/api_mkt/servers",
                json={"name": "local", "description": "Local", "endpoint": "/local", "tool_list": [tid]},
            ).raise_for_status()
            client.get("/health/ready").raise_for_status()
            for count in (2, 200, 500, 1000):
                asyncio.run(wave(base, count, 1 if count == 2 else rounds))
    metrics = {
        key: REGISTRY.get_sample_value(key)
        for key in ("db_pool_timeout_total", "db_pool_checked_out", "usage_queue_depth")
    }
    metrics["drops"] = sum(
        s.value for m in REGISTRY.collect() for s in m.samples if s.name == "usage_events_dropped_total"
    )
    print(json.dumps(metrics))
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT count(*) FROM t_mcp_market_usage").scalar_one()
        print("Usage records persisted:", rows, flush=True)
        if rows != 1 + 850 * rounds:
            raise RuntimeError("Missing usage attempts")
    engine.dispose()
    if any(metrics.values()):
        raise RuntimeError("Resource checks failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()
    logger.remove()
    logger.add(sys.stderr, level="WARNING", filter=lambda r: not r["extra"].get("operation"))
    with tempfile.TemporaryDirectory() as root:
        directory = Path(root) / "pg"
        directory.mkdir(mode=0o700)
        pgctl = [args.pg_bin / "pg_ctl", "-D", directory]
        subprocess.run(
            [args.pg_bin / "initdb", "-D", directory, "-U", "postgres", "-A", "trust", "-E", "UTF8"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        port = 56517
        options = f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''"
        subprocess.run([*pgctl, "-l", directory / "log", "-o", options, "start"], check=True)
        try:
            config = {"server": {}, "nacos": {"server_addresses": "unused", "data_id": "test"}}
            remote = f"database: {{url: 'postgresql+psycopg://postgres@127.0.0.1:{port}/postgres'}}\n"
            remote += "mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}"
            cfg.settings.cache_clear()
            with (
                patch.object(cfg, "load_config", return_value=config),
                patch.object(cfg, "fetch_config", return_value=remote),
            ):
                run(args.rounds)
        finally:
            subprocess.run([*pgctl, "stop"], check=True)

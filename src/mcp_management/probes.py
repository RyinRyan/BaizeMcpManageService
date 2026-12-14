"""Expose bounded availability checks and process metrics without business data."""

import asyncio

from fastapi import APIRouter, Request
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import JSONResponse, Response

from src.database.conn import check_database
from src.utils.telemetry import REGISTRY

router = APIRouter(include_in_schema=False)


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "up"}


@router.get("/health/ready")
async def ready(request: Request) -> JSONResponse:
    state = request.app.state
    if getattr(state, "serving", False):
        task = getattr(state, "db_probe", None)
        if task is None or task.done():
            task = state.db_probe = asyncio.create_task(asyncio.to_thread(check_database))
        try:
            if await asyncio.wait_for(asyncio.shield(task), 2):
                return JSONResponse({"status": "ready"})
        except TimeoutError:
            pass
    return JSONResponse({"status": "unavailable"}, status_code=503)


@router.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(REGISTRY), headers={"Content-Type": CONTENT_TYPE_LATEST})

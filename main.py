"""Process entry point: load bootstrap settings, take over logging and serve the unified app with uvicorn."""

from src.config.settings import settings
from src.database.startup_sql import run_startup_sql
from src.mcp_runtime.app import create_app
from src.utils.common_logger import console_sink, setup_logging
from src.utils.constants import HTTP_KEEP_ALIVE_SECONDS

if __name__ == "__main__":
    import uvicorn

    server = settings()["server"]
    # Runs after src.mcp_runtime.app imported FastMCP, so the takeover of its self-configured logger takes effect.
    setup_logging(
        server["log_level"],
        sink=console_sink(),
        log_dir=server["log_dir"],
        operation_log_dir=server["operation_log_dir"],
    )
    run_startup_sql()
    # log_config=None keeps uvicorn from installing its own handlers; its records flow through loguru like all others.
    uvicorn.run(
        create_app(),
        host=server["host"],
        port=server["port"],
        log_config=None,
        timeout_keep_alive=HTTP_KEEP_ALIVE_SECONDS,
    )

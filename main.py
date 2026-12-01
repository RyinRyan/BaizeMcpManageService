import logging

from src.config.settings import settings
from src.mcp_runtime.app import create_app

if __name__ == "__main__":
    import uvicorn
    server = settings()["server"]
    logging.basicConfig(level=server["log_level"].upper())
    uvicorn.run(create_app(), host=server["host"], port=server["port"])

"""Start the Agent with an asyncio loop compatible with psycopg on Windows.

Run this instead of ``python -m uvicorn`` when AGENT_CHECKPOINT_BACKEND=postgres.
Uvicorn's default Windows ProactorEventLoop is not supported by psycopg's
asynchronous connection API.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from uvicorn import Config, Server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the AI4Research Agent service")
    parser.add_argument("--host", default=os.getenv("AGENT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("AGENT_PORT", "8000")))
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()

    config = Config(
        "app.main:app",
        host=args.host,
        port=args.port,
        log_level=args.log_level,
    )
    server = Server(config)

    async def serve() -> None:
        await server.serve()

    if sys.platform == "win32":
        # uvicorn 0.36+ forces ProactorEventLoop on Windows through its own
        # loop factory. psycopg's async Checkpointer requires a selector loop,
        # so we run uvicorn's Server ourselves with the selector factory.
        asyncio.run(serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(serve())


if __name__ == "__main__":
    main()

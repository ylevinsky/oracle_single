from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from typing import Any

import pytds
from mcp.server import Server
from mcp.server.lowlevel import NotificationOptions
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool

from mssql_collector import DATASET_VIEWS, run


SERVER_NAME = "mssql-collector"
TOOL_NAME = "mssql_collect"


def _connect():
    password = os.environ.get("MSSQL_PASSWORD")
    if not password:
        raise RuntimeError("MSSQL_PASSWORD is not configured")
    options: dict[str, Any] = {
        "dsn": os.environ.get("MSSQL_SERVER", "127.0.0.1"),
        "port": int(os.environ.get("MSSQL_PORT", "1433")),
        "database": os.environ.get("MSSQL_DATABASE", "mssql_collector"),
        "user": os.environ.get("MSSQL_USERNAME", "mssql_collector"),
        "password": password,
        "login_timeout": 10,
        "timeout": 30,
        "readonly": True,
        "appname": SERVER_NAME,
    }
    ca_file = os.environ.get("MSSQL_TLS_CA")
    if ca_file:
        options["cafile"] = ca_file
    return pytds.connect(**options)


def create_server() -> Server:
    server = Server(SERVER_NAME)
    tool = Tool(
        name=TOOL_NAME,
        description=(
            "Read one bounded SQL Server catalog, Query Store, runtime, or index-usage dataset. "
            "Only fixed read-only datasets are available; arbitrary SQL is not accepted."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "dataset": {"type": "string", "enum": sorted(DATASET_VIEWS)},
                "schema": {"type": "string", "maxLength": 128},
                "object_name": {"type": "string", "maxLength": 128},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100},
            },
            "required": ["dataset"],
            "additionalProperties": False,
        },
    )

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [tool]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> Sequence[TextContent] | CallToolResult:
        if name != TOOL_NAME:
            return CallToolResult(
                content=[TextContent(type="text", text=f"Unknown tool: {name}")], isError=True
            )
        try:
            result = run(str(arguments.get("dataset", "")), arguments, _connect)
            return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
        except Exception as exc:
            return CallToolResult(
                content=[TextContent(type="text", text=f"{type(exc).__name__}: collection failed")],
                isError=True,
            )

    return server


async def main() -> None:
    server = create_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name=SERVER_NAME,
                server_version="0.1.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())

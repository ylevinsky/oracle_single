from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest


if not os.environ.get("MSSQL_INTEGRATION"):
    pytest.skip("set MSSQL_INTEGRATION=1 to run against the SQL Server container", allow_module_level=True)

MCP_DIR = Path(__file__).resolve().parents[1]
if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

from mssql_collector import DATASET_VIEWS, run
from mssql_mcp import _connect


def test_live_sql_server_bootstrap_exposes_all_collector_views():
    for dataset in DATASET_VIEWS:
        result = run(dataset, {"limit": 5}, _connect)
        assert result["dataset"] == dataset
        assert isinstance(result["rows"], list)


def test_live_query_store_is_read_write_and_sample_objects_are_visible():
    settings = run("query_store_settings", {}, _connect)["rows"]
    assert len(settings) == 1
    assert settings[0]["actual_state_desc"] == "READ_WRITE"

    tables = run("tables", {"schema": "sample", "object_name": "work_items"}, _connect)["rows"]
    assert any(row["table_name"] == "work_items" for row in tables)

    columns = run("columns", {"schema": "sample", "object_name": "work_items"}, _connect)["rows"]
    assert {row["column_name"] for row in columns} >= {"work_item_id", "title", "status"}


def test_mcp_stdio_server_lists_and_executes_collector_tool():
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    from mcp.types import TextContent

    async def exercise_server():
        environment = os.environ.copy()
        existing_pythonpath = environment.get("PYTHONPATH")
        environment["PYTHONPATH"] = (
            str(MCP_DIR) + os.pathsep + existing_pythonpath if existing_pythonpath else str(MCP_DIR)
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(MCP_DIR / "mssql_mcp.py")],
            cwd=str(MCP_DIR),
            env=environment,
        )
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert [tool.name for tool in tools.tools] == ["mssql_collect"]
                result = await session.call_tool(
                    "mssql_collect", {"dataset": "query_store_settings", "limit": 1}
                )
                assert not getattr(result, "isError", False)
                assert result.content and isinstance(result.content[0], TextContent)
                payload = json.loads(result.content[0].text)
                assert payload["rows"][0]["actual_state_desc"] == "READ_WRITE"

    asyncio.run(exercise_server())

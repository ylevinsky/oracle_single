from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest


MODULE_PATH = Path(__file__).resolve().parents[1] / "mssql_collector.py"


def load_collector():
    assert MODULE_PATH.is_file(), "MSSQL collector module has not been implemented"
    spec = importlib.util.spec_from_file_location("mssql_collector", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeCursor:
    description = [("schema_name",), ("table_name",), ("created_at",), ("amount",), ("id",)]

    def __init__(self, rows):
        self.rows = rows
        self.statement = None
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, statement, params=()):
        self.statement = statement
        self.params = params

    def fetchmany(self, count):
        return self.rows[:count]


class FakeConnection:
    def __init__(self, rows):
        self.cursor_instance = FakeCursor(rows)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def cursor(self):
        return self.cursor_instance


def test_collector_exposes_catalog_and_query_store_views():
    collector = load_collector()

    expected = {
        "instance_info", "databases", "schemas", "tables", "columns", "views",
        "procedures", "parameters", "indexes", "index_columns", "foreign_keys",
        "key_constraints", "check_constraints", "default_constraints", "triggers",
        "sequences", "synonyms", "user_types", "extended_properties",
        "security_principals", "role_members", "permissions", "database_files",
        "partitions", "dependencies", "query_store_settings", "query_store_queries",
        "active_requests", "wait_stats", "index_usage",
    }
    assert expected <= collector.DATASET_VIEWS.keys()
    assert all(view.startswith("collector.") for view in collector.DATASET_VIEWS.values())


def test_run_binds_filters_clamps_limit_and_serializes_database_values():
    collector = load_collector()
    identity = UUID("4e6f0e7e-f583-45d0-86cc-872344102a81")
    timestamp = datetime(2026, 12, 11, tzinfo=timezone.utc)
    connection = FakeConnection([("dbo", "WorkItem", timestamp, Decimal("12.50"), identity)])

    result = collector.run(
        "tables",
        {"schema": "dbo", "object_name": "WorkItem' OR 1=1--", "limit": 5000},
        lambda: connection,
    )

    statement = connection.cursor_instance.statement
    assert "collector.tables" in statement
    assert "WorkItem' OR 1=1--" not in statement
    assert connection.cursor_instance.params == (1000, "dbo", "dbo", "WorkItem' OR 1=1--", "WorkItem' OR 1=1--")
    row = result["rows"][0]
    assert row == {
        "schema_name": "dbo",
        "table_name": "WorkItem",
        "created_at": timestamp.isoformat(),
        "amount": 12.5,
        "id": str(identity),
    }
    assert result["truncated"] is False


def test_unknown_dataset_is_rejected_without_opening_connection():
    collector = load_collector()
    opened = False

    def connect():
        nonlocal opened
        opened = True
        raise AssertionError("unexpected connection")

    with pytest.raises(ValueError, match="unsupported dataset"):
        collector.run("arbitrary_sql", {}, connect)
    assert not opened


def test_query_store_dataset_reads_installed_view():
    collector = load_collector()
    connection = FakeConnection([])

    result = collector.run("query_store_queries", {"limit": 20}, lambda: connection)

    assert "collector.query_store_queries" in connection.cursor_instance.statement
    assert result == {"dataset": "query_store_queries", "rows": [], "truncated": False}


def test_install_script_creates_every_registered_view_and_enables_query_store():
    import re

    collector = load_collector()
    install_script = MODULE_PATH.parent / "mssql" / "init" / "01_collector.sql"
    assert install_script.is_file(), "MSSQL collector install script is missing"
    sql = install_script.read_text(encoding="utf-8")
    installed = {
        f"{schema}.{view}"
        for schema, view in re.findall(r"CREATE\s+OR\s+ALTER\s+VIEW\s+\[([^]]+)\]\.\[([^]]+)\]", sql, re.IGNORECASE)
    }
    assert set(collector.DATASET_VIEWS.values()) <= installed
    assert re.search(r"ALTER\s+DATABASE.*SET\s+QUERY_STORE\s*=\s*ON", sql, re.IGNORECASE | re.DOTALL)
    assert "OPERATION_MODE = READ_WRITE" in sql


def test_compose_builds_sql_server_2025_and_runs_initializer():
    import yaml

    compose_path = MODULE_PATH.parent / "mssql" / "compose.yaml"
    assert compose_path.is_file(), "MSSQL Docker Compose file is missing"
    config = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = config["services"]
    assert services["sqlserver"]["image"] == "mcr.microsoft.com/mssql/server:2025-latest"
    assert services["initialize"]["depends_on"]["sqlserver"]["condition"] == "service_healthy"
    assert services["sqlserver"]["ports"] == ["127.0.0.1:${MSSQL_PORT:-1433}:1433"]
    assert services["sqlserver"]["healthcheck"]
    assert "MSSQL_SA_PASSWORD" in services["sqlserver"]["environment"]
    assert "MSSQL_COLLECTOR_PASSWORD" in services["initialize"]["environment"]

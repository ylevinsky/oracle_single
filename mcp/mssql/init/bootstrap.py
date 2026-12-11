from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import pytds


GO_LINE = re.compile(r"(?im)^\s*GO\s*(?:--.*)?$")


def _connect(*, database: str, user: str, password: str) -> Any:
    options: dict[str, Any] = {
        "dsn": os.environ.get("MSSQL_SERVER", "sqlserver"),
        "port": int(os.environ.get("MSSQL_PORT", "1433")),
        "database": database,
        "user": user,
        "password": password,
        "login_timeout": 5,
        "timeout": 10,
        "appname": "mssql-collector-bootstrap",
    }
    ca_file = os.environ.get("MSSQL_TLS_CA")
    if ca_file:
        options["cafile"] = ca_file
    return pytds.connect(**options)


def _ensure_login(connection: Any, password: str) -> None:
    escaped = password.replace("'", "''")
    statement = (
        "IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name=N'mssql_collector') "
        "CREATE LOGIN [mssql_collector] WITH PASSWORD=N'" + escaped + "', "
        "CHECK_POLICY=OFF, CHECK_EXPIRATION=OFF;"
    )
    with connection.cursor() as cursor:
        cursor.execute(statement)


def _run_batches(connection: Any, path: Path) -> int:
    content = path.read_text(encoding="utf-8")
    batches = [batch.strip() for batch in GO_LINE.split(content) if batch.strip()]
    with connection.cursor() as cursor:
        cursor.execute("SET NOCOUNT ON;")
        for index, batch in enumerate(batches, start=1):
            try:
                cursor.execute(batch)
            except Exception as exc:
                raise RuntimeError(f"SQL bootstrap batch {index} failed ({type(exc).__name__})") from None
    return len(batches)


def bootstrap() -> int:
    sa_password = os.environ.get("MSSQL_SA_PASSWORD", "")
    collector_password = os.environ.get("MSSQL_COLLECTOR_PASSWORD", "")
    if not sa_password or not collector_password:
        raise RuntimeError("MSSQL_SA_PASSWORD and MSSQL_COLLECTOR_PASSWORD are required")

    deadline = time.monotonic() + 180
    connection = None
    while time.monotonic() < deadline:
        try:
            connection = _connect(database="master", user="sa", password=sa_password)
            break
        except Exception:
            time.sleep(3)
    if connection is None:
        raise RuntimeError("SQL Server did not become available before the bootstrap timeout")

    try:
        connection.autocommit = True
        try:
            _ensure_login(connection, collector_password)
        except Exception as exc:
            raise RuntimeError(f"Bootstrap failed while creating collector login ({type(exc).__name__})") from None
        batches = _run_batches(connection, Path("/init/01_collector.sql"))
    finally:
        connection.close()
    print(f"MSSQL collector bootstrap completed ({batches} SQL batches).")
    return batches


if __name__ == "__main__":
    try:
        bootstrap()
    except Exception as exc:
        message = str(exc) if isinstance(exc, RuntimeError) else f"Bootstrap failed ({type(exc).__name__})"
        print(message, file=sys.stderr)
        raise SystemExit(1) from None

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import psycopg2


_REQUIRED = ("engine", "host", "port", "database", "username", "password")


def _registry() -> dict[str, dict[str, Any]]:
    root = Path(os.environ.get("ORACLE_SINGLE_ROOT") or Path(__file__).resolve().parents[1])
    path = root / ".db" / "connections.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"Saved database connection registry could not be read ({type(exc).__name__})") from None
    connections = document.get("connections") if isinstance(document, dict) else None
    if not isinstance(connections, dict):
        raise RuntimeError("Saved database connection registry has no connections mapping")
    return {str(name): record for name, record in connections.items() if isinstance(record, dict)}


def _validate_record(name: str, record: dict[str, Any]) -> dict[str, Any]:
    if any(record.get(field) in (None, "") for field in _REQUIRED):
        raise RuntimeError(f"Saved PostgreSQL connection {name!r} is incomplete")
    if "postgres" not in str(record.get("engine", "")).casefold():
        raise RuntimeError(f"Saved connection {name!r} is not PostgreSQL")
    return record


def _objects(record: dict[str, Any]) -> dict[str, set[str]]:
    connection = psycopg2.connect(
        host=record["host"], port=int(record["port"]), dbname=record["database"],
        user=record["username"], password=record["password"],
        sslmode=record.get("sslmode", "prefer"), connect_timeout=10,
        options="-c default_transaction_read_only=on -c statement_timeout=10000",
    )
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                queries = {
                    "relations": "SELECT n.nspname || '.' || c.relname FROM pg_class c "
                                 "JOIN pg_namespace n ON n.oid=c.relnamespace "
                                 "WHERE c.relkind IN ('r','p','v','m','f','S') "
                                 "AND n.nspname NOT IN ('pg_catalog','information_schema') "
                                 "AND n.nspname NOT LIKE 'pg_toast%'",
                    "indexes": "SELECT schemaname || '.' || indexname FROM pg_indexes "
                               "WHERE schemaname NOT IN ('pg_catalog','information_schema') "
                               "AND schemaname NOT LIKE 'pg_toast%'",
                    "constraints": "SELECT n.nspname || '.' || c.relname || '.' || con.conname "
                                   "FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid "
                                   "JOIN pg_namespace n ON n.oid=c.relnamespace "
                                   "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
                                   "AND n.nspname NOT LIKE 'pg_toast%'",
                    "extensions": "SELECT extname FROM pg_extension WHERE extname <> 'plpgsql'",
                }
                result: dict[str, set[str]] = {}
                for category, query in queries.items():
                    cursor.execute(query)
                    result[category] = {str(row[0]) for row in cursor.fetchall()}
                return result
    finally:
        connection.close()


def diff_designated_db_catalog(args: dict[str, Any]) -> dict[str, Any]:
    dbname = str(args.get("dbname") or "").strip()
    resource = str(args.get("resource") or "").strip()
    expected_port = args.get("expected_port")
    max_names = args.get("max_names", 50)
    if not dbname or len(dbname) > 128 or any(ord(ch) < 32 for ch in dbname):
        raise ValueError("dbname must be a simple database name")
    if not resource or len(resource) > 128 or any(ord(ch) < 32 for ch in resource):
        raise ValueError("resource must be a saved connection name or host")
    if isinstance(expected_port, bool) or not isinstance(expected_port, int) or not 1 <= expected_port <= 65535:
        raise ValueError("expected_port must be an integer from 1 through 65535")
    if isinstance(max_names, bool) or not isinstance(max_names, int) or not 1 <= max_names <= 200:
        raise ValueError("max_names must be an integer from 1 through 200")
    registry = _registry()
    source_name = os.environ.get("POSTGRES_COMMON_CONNECTION", "local_rag").strip()
    source = registry.get(source_name)
    if not isinstance(source, dict):
        return {"available": False, "reason": "Selected source connection is not in the saved registry"}
    candidates = [(name, record) for name, record in registry.items()
                  if name.casefold() == resource.casefold()
                  or str(record.get("host") or "").casefold() == resource.casefold()]
    if len(candidates) != 1:
        return {"available": False, "resource": resource,
                "reason": "Resource did not identify exactly one saved target connection"}
    target_name, target = candidates[0]
    source = _validate_record(source_name, source)
    target = _validate_record(target_name, target)
    if str(target.get("database")) != dbname:
        raise ValueError("dbname must match the selected target connection database")
    if int(target.get("port")) != expected_port:
        raise ValueError("expected_port does not match the saved target connection port")
    pair = {"source_connection": source_name, "source_database": str(source.get("database")),
            "target_connection": target_name, "target_database": dbname,
            "target_host": str(target.get("host")), "target_port": expected_port}
    if not bool(args.get("connect", True)):
        return {"available": True, "connected": False, "pair": pair,
                "message": "Target mapping resolved; set connect=true to compare PostgreSQL catalogs."}
    try:
        source_objects = _objects(source)
        target_objects = _objects(target)
    except Exception as exc:
        return {"available": False, "connected": False, "pair": pair,
                "reason": f"Catalog comparison failed ({type(exc).__name__})"}
    differences = {}
    for category in sorted(source_objects):
        source_only = sorted(source_objects[category] - target_objects.get(category, set()))
        target_only = sorted(target_objects.get(category, set()) - source_objects[category])
        differences[category] = {"source_count": len(source_objects[category]),
                                 "target_count": len(target_objects.get(category, set())),
                                 "source_only": source_only[:max_names],
                                 "target_only": target_only[:max_names],
                                 "source_only_truncated": len(source_only) > max_names,
                                 "target_only_truncated": len(target_only) > max_names}
    difference_count = sum(len(value["source_only"]) + len(value["target_only"])
                           for value in differences.values())
    return {"available": True, "connected": True, "pair": pair,
            "differences": differences, "difference_count": difference_count}

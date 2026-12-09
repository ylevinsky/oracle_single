from __future__ import annotations

import json
import tempfile
import os
import shutil
import subprocess
import time
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

import psycopg2
from psycopg2 import sql


_REQUIRED = ("engine", "host", "port", "database", "username", "password")
_CONSTRAINT_JOBS: dict[str, dict[str, Any]] = {}
_CONSTRAINT_JOBS_LOCK = RLock()
_CONSTRAINT_JOB_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="designated-constraint-job")


def _copy_constraint_job(job_id: str, target: dict[str, Any], missing: list[tuple[tuple[str, str, str], str]],
                         workers: int) -> None:
    with _CONSTRAINT_JOBS_LOCK:
        job = _CONSTRAINT_JOBS.get(job_id)
        if job is None:
            return
        job["status"] = "running"
        job["started_at"] = datetime.now(timezone.utc)
    created: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    try:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="designated-constraint-copy") as pool:
            futures = {pool.submit(_copy_constraint, target, key, definition): key
                       for key, definition in missing}
            for future in as_completed(futures):
                key = futures[future]
                try:
                    future.result()
                    created.append({"schema": key[0], "table": key[1], "constraint": key[2]})
                except Exception as exc:
                    failures.append({"schema": key[0], "table": key[1], "constraint": key[2],
                                     "error_type": type(exc).__name__})
                with _CONSTRAINT_JOBS_LOCK:
                    job = _CONSTRAINT_JOBS.get(job_id)
                    if job is None:
                        return
                    job["completed_count"] = len(created) + len(failures)
                    job["created"] = list(created[:200])
                    job["failures"] = list(failures[:200])
        status = "completed_with_errors" if failures else "completed"
        with _CONSTRAINT_JOBS_LOCK:
            job = _CONSTRAINT_JOBS.get(job_id)
            if job is not None:
                job.update(status=status, completed_at=datetime.now(timezone.utc),
                           completed_count=len(created) + len(failures), created_count=len(created),
                           created=created[:200], failures=failures[:200])
    except Exception as exc:
        with _CONSTRAINT_JOBS_LOCK:
            job = _CONSTRAINT_JOBS.get(job_id)
            if job is not None:
                job.update(status="failed", completed_at=datetime.now(timezone.utc),
                           error_type=type(exc).__name__, completed_count=len(created) + len(failures),
                           created_count=len(created), created=created[:200], failures=failures[:200])


def copy_designated_db_constraints_status(args: dict[str, Any]) -> dict[str, Any]:
    try:
        job_id = str(uuid.UUID(str(args.get("job_id", ""))))
    except (ValueError, AttributeError):
        raise ValueError("job_id must be a UUID returned by copy_designated_db_constraints") from None
    with _CONSTRAINT_JOBS_LOCK:
        job = _CONSTRAINT_JOBS.get(job_id)
        if job is None:
            return {"available": False, "job_id": job_id, "status": "not_found",
                    "reason": "The job may have expired or this MCP process may have restarted."}
        result = {key: value.isoformat() if isinstance(value, datetime) else value
                  for key, value in job.items()}
        return result


def _selected_pair(args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str, str] | None:
    resource = str(args.get("resource") or "").strip()
    registry = _registry()
    source_name = os.environ.get("POSTGRES_COMMON_CONNECTION", "local_rag").strip()
    source = registry.get(source_name)
    matches = [(name, record) for name, record in registry.items()
               if name.casefold() == resource.casefold()
               or str(record.get("host") or "").casefold() == resource.casefold()]
    if not isinstance(source, dict) or len(matches) != 1:
        return None
    target_name, target = matches[0]
    return (_validate_record(source_name, source), _validate_record(target_name, target),
            source_name, target_name)


def _index_rows(record: dict[str, Any]) -> dict[tuple[str, str], str]:
    connection = psycopg2.connect(
        host=record["host"], port=int(record["port"]), dbname=record["database"],
        user=record["username"], password=record["password"],
        sslmode=record.get("sslmode", "prefer"), connect_timeout=10,
        options="-c default_transaction_read_only=on -c statement_timeout=15000",
    )
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT schemaname,indexname,indexdef FROM pg_indexes "
                           "WHERE schemaname NOT IN ('pg_catalog','information_schema') "
                           "AND schemaname NOT LIKE 'pg_toast%' ORDER BY schemaname,indexname")
            return {(str(row[0]), str(row[1])): str(row[2]) for row in cursor.fetchall()}
    finally:
        connection.close()


def _copy_index(target: dict[str, Any], statement: str) -> None:
    connection = psycopg2.connect(
        host=target["host"], port=int(target["port"]), dbname=target["database"],
        user=target["username"], password=target["password"],
        sslmode=target.get("sslmode", "prefer"), connect_timeout=10,
        options="-c statement_timeout=300000",
    )
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute(statement)
    finally:
        connection.close()


def _constraint_rows(record: dict[str, Any]) -> dict[tuple[str, str, str], str]:
    connection = psycopg2.connect(
        host=record["host"], port=int(record["port"]), dbname=record["database"],
        user=record["username"], password=record["password"],
        sslmode=record.get("sslmode", "prefer"), connect_timeout=10,
        options="-c default_transaction_read_only=on -c statement_timeout=15000",
    )
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT n.nspname,c.relname,con.conname,pg_get_constraintdef(con.oid) "
                           "FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid "
                           "JOIN pg_namespace n ON n.oid=c.relnamespace "
                           "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
                           "AND n.nspname NOT LIKE 'pg_toast%' ORDER BY 1,2,3")
            return {(str(row[0]), str(row[1]), str(row[2])): str(row[3])
                    for row in cursor.fetchall()}
    finally:
        connection.close()


def _copy_constraint(target: dict[str, Any], key: tuple[str, str, str], definition: str) -> None:
    connection = psycopg2.connect(
        host=target["host"], port=int(target["port"]), dbname=target["database"],
        user=target["username"], password=target["password"],
        sslmode=target.get("sslmode", "prefer"), connect_timeout=10,
        options="-c statement_timeout=300000",
    )
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute(sql.SQL("ALTER TABLE {}.{} ADD CONSTRAINT {} ").format(
                sql.Identifier(key[0]), sql.Identifier(key[1]), sql.Identifier(key[2])) + sql.SQL(definition))
    finally:
        connection.close()


def _table_shape(record: dict[str, Any], schema: str, table: str) -> tuple[list[tuple[str, str]], int] | None:
    connection = psycopg2.connect(
        host=record["host"], port=int(record["port"]), dbname=record["database"],
        user=record["username"], password=record["password"],
        sslmode=record.get("sslmode", "prefer"), connect_timeout=10,
        options="-c default_transaction_read_only=on -c statement_timeout=30000",
    )
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT a.attname,format_type(a.atttypid,a.atttypmod) "
                           "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
                           "JOIN pg_namespace n ON n.oid=c.relnamespace "
                           "WHERE n.nspname=%s AND c.relname=%s AND c.relkind IN ('r','p') "
                           "AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum", (schema, table))
            columns = [(str(row[0]), str(row[1])) for row in cursor.fetchall()]
            if not columns:
                return None
            cursor.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(
                sql.Identifier(schema), sql.Identifier(table)))
            return columns, int(cursor.fetchone()[0])
    finally:
        connection.close()


class _LimitedWriter:
    def __init__(self, stream: Any, limit: int) -> None:
        self.stream = stream
        self.limit = limit
        self.count = 0

    def write(self, data: bytes) -> int:
        self.count += len(data)
        if self.count > self.limit:
            raise ValueError("table transfer exceeded the 1 GiB per-table safety limit")
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()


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


def copy_designated_db_roles(args: dict[str, Any]) -> dict[str, Any]:
    dbname = str(args.get("dbname") or "").strip()
    resource = str(args.get("resource") or "").strip()
    port = args.get("expected_port")
    workers = args.get("workers", 1)
    if not dbname or len(dbname) > 128:
        raise ValueError("dbname must be a non-empty database name")
    if not resource or len(resource) > 128:
        raise ValueError("resource must identify the saved target connection")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("expected_port must be an integer from 1 through 65535")
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 16:
        raise ValueError("workers must be an integer from 1 through 16")
    registry = _registry()
    source_name = os.environ.get("POSTGRES_COMMON_CONNECTION", "local_rag").strip()
    source = registry.get(source_name)
    matches = [(name, record) for name, record in registry.items()
               if name.casefold() == resource.casefold()
               or str(record.get("host") or "").casefold() == resource.casefold()]
    if not isinstance(source, dict) or len(matches) != 1:
        return {"available": False, "reason": "Source or target saved connection could not be resolved"}
    target_name, target = matches[0]
    source = _validate_record(source_name, source)
    target = _validate_record(target_name, target)
    if str(target.get("database")) != dbname or int(target.get("port")) != port:
        raise ValueError("dbname and expected_port must match the saved target connection")
    pair = {"source_connection": source_name, "source_database": str(source.get("database")),
            "target_connection": target_name, "target_database": dbname,
            "target_host": str(target.get("host")), "target_port": port,
            "role_passwords_included": False}
    if not bool(args.get("connect", True)):
        return {"available": True, "connected": False, "pair": pair}
    plan = {**pair, "operation": "copy PostgreSQL roles without role password hashes"}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "dry_run": True, "started": False,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}
    dumpall = shutil.which("pg_dumpall.exe") or shutil.which("pg_dumpall")
    psql = shutil.which("psql.exe") or shutil.which("psql")
    if not dumpall or not psql:
        return {"available": False, "started": False, "plan": plan,
                "reason": "pg_dumpall and psql are required on PATH"}
    source_env = os.environ.copy()
    source_env.update({"PGHOST": str(source["host"]), "PGPORT": str(source["port"]),
                       "PGUSER": str(source["username"]), "PGDATABASE": str(source["database"]),
                       "PGPASSWORD": str(source["password"])})
    target_env = os.environ.copy()
    target_env.update({"PGHOST": str(target["host"]), "PGPORT": str(target["port"]),
                       "PGUSER": str(target["username"]), "PGDATABASE": str(target["database"]),
                       "PGPASSWORD": str(target["password"])})
    for env, record in ((source_env, source), (target_env, target)):
        if record.get("sslmode"):
            env["PGSSLMODE"] = str(record["sslmode"])
    timeout = 600
    source_process = target_process = None
    started = time.monotonic()
    try:
        source_process = subprocess.Popen(
            [dumpall, "--host", str(source["host"]), "--port", str(source["port"]),
             "--username", str(source["username"]), "--roles-only", "--no-role-passwords"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=source_env, shell=False)
        target_process = subprocess.Popen(
            [psql, "--host", str(target["host"]), "--port", str(target["port"]),
             "--username", str(target["username"]), "--dbname", dbname,
             "--no-psqlrc", "--set", "ON_ERROR_STOP=1"],
            stdin=source_process.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            env=target_env, shell=False)
        if source_process.stdout:
            source_process.stdout.close()
        _, target_error = target_process.communicate(timeout=timeout)
        source_error = source_process.communicate(timeout=max(1, timeout - int(time.monotonic() - started)))[1]
        if target_process.returncode or source_process.returncode:
            return {"available": False, "started": True, "completed": False,
                    "plan": plan, "reason": "Role copy failed; diagnostics suppressed",
                    "source_exit_code": source_process.returncode,
                    "target_exit_code": target_process.returncode}
        return {"available": True, "started": True, "completed": True,
                "plan": plan, "role_passwords_included": False}
    except subprocess.TimeoutExpired:
        for process in (target_process, source_process):
            if process is not None and process.poll() is None:
                process.kill()
        for process in (target_process, source_process):
            if process is not None:
                try:
                    process.communicate(timeout=5)
                except (subprocess.TimeoutExpired, OSError):
                    pass
        return {"available": False, "started": True, "timed_out": True,
                "plan": plan, "reason": "Role copy exceeded the 600 second limit"}
    except OSError as exc:
        for process in (target_process, source_process):
            if process is not None and process.poll() is None:
                process.kill()
        return {"available": False, "started": bool(source_process), "plan": plan,
                "reason": f"Role copy could not start ({type(exc).__name__})"}


def copy_designated_db_indexes(args: dict[str, Any]) -> dict[str, Any]:
    dbname = str(args.get("dbname") or "").strip()
    resource = str(args.get("resource") or "").strip()
    port = args.get("expected_port")
    workers = args.get("workers", 1)
    if not dbname or len(dbname) > 128:
        raise ValueError("dbname must be a non-empty database name")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("expected_port must be an integer from 1 through 65535")
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 16:
        raise ValueError("workers must be an integer from 1 through 16")
    pair = _selected_pair(args)
    if pair is None:
        return {"available": False, "reason": "Source or target saved connection could not be resolved"}
    source, target, source_name, target_name = pair
    if str(target.get("database")) != dbname or int(target.get("port")) != port:
        raise ValueError("dbname and expected_port must match the saved target connection")
    plan_base = {"source_connection": source_name, "source_database": str(source["database"]),
                 "target_connection": target_name, "target_database": dbname,
                 "target_host": str(target["host"]), "target_port": port,
                 "operation": "copy missing indexes"}
    if not bool(args.get("connect", True)):
        return {"available": True, "connected": False, "plan": plan_base}
    try:
        source_indexes = _index_rows(source)
        target_indexes = _index_rows(target)
    except Exception as exc:
        return {"available": False, "connected": False, "plan": plan_base,
                "reason": f"Index catalog lookup failed ({type(exc).__name__})"}
    missing = [(key, definition) for key, definition in source_indexes.items() if key not in target_indexes]
    names = [{"schema": schema, "index": name} for (schema, name), _ in missing]
    plan = {**plan_base, "source_index_count": len(source_indexes),
            "target_index_count": len(target_indexes), "missing_count": len(missing),
            "missing": names[:200], "missing_truncated": len(names) > 200,
            "workers": workers}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "connected": True, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}
    from concurrent.futures import ThreadPoolExecutor, as_completed

    created: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="designated-index-copy") as pool:
        futures = {pool.submit(_copy_index, target, definition): key for key, definition in missing}
        for future in as_completed(futures):
            schema, index = futures[future]
            try:
                future.result()
                created.append({"schema": schema, "index": index})
            except Exception as exc:
                failures.append({"schema": schema, "index": index,
                                 "error_type": type(exc).__name__})
    return {"available": not failures, "connected": True, "dry_run": False,
            "created_count": len(created), "created": created[:200],
            "failures": failures[:200], "plan": plan}


def copy_designated_db_constraints(args: dict[str, Any]) -> dict[str, Any]:
    dbname = str(args.get("dbname") or "").strip()
    port = args.get("expected_port")
    workers = args.get("workers", 1)
    if not dbname or len(dbname) > 128:
        raise ValueError("dbname must be a non-empty database name")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("expected_port must be an integer from 1 through 65535")
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 16:
        raise ValueError("workers must be an integer from 1 through 16")
    pair = _selected_pair(args)
    if pair is None:
        return {"available": False, "reason": "Source or target saved connection could not be resolved"}
    source, target, source_name, target_name = pair
    if str(target.get("database")) != dbname or int(target.get("port")) != port:
        raise ValueError("dbname and expected_port must match the saved target connection")
    plan_base = {"source_connection": source_name, "source_database": str(source["database"]),
                 "target_connection": target_name, "target_database": dbname,
                 "target_host": str(target["host"]), "target_port": port,
                 "operation": "copy missing constraints"}
    if not bool(args.get("connect", True)):
        return {"available": True, "connected": False, "plan": plan_base}
    try:
        source_constraints = _constraint_rows(source)
        target_constraints = _constraint_rows(target)
    except Exception as exc:
        return {"available": False, "connected": False, "plan": plan_base,
                "reason": f"Constraint catalog lookup failed ({type(exc).__name__})"}
    missing = [(key, definition) for key, definition in source_constraints.items() if key not in target_constraints]
    conflicting = [key for key in source_constraints.keys() & target_constraints.keys()
                   if source_constraints[key] != target_constraints[key]]
    names = [{"schema": key[0], "table": key[1], "constraint": key[2]} for key, _ in missing]
    plan = {**plan_base, "source_constraint_count": len(source_constraints),
            "target_constraint_count": len(target_constraints), "missing_count": len(missing),
            "missing": names[:200], "missing_truncated": len(names) > 200,
            "conflicting_definitions": [{"schema": key[0], "table": key[1], "constraint": key[2]}
                                         for key in conflicting[:200]],
            "conflict_count": len(conflicting), "workers": workers,
            "detach_requested": bool(args.get("detach", False))}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "connected": True, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}
    if bool(args.get("detach", False)):
        job_id = str(uuid.uuid4())
        job = {
            "available": True,
            "job_id": job_id,
            "status": "queued",
            "created_at": datetime.now(timezone.utc),
            "started_at": None,
            "completed_at": None,
            "total_count": len(missing),
            "completed_count": 0,
            "created_count": 0,
            "workers": workers,
            "created": [],
            "failures": [],
            "plan": plan,
        }
        with _CONSTRAINT_JOBS_LOCK:
            completed = sorted(
                (key for key, value in _CONSTRAINT_JOBS.items()
                 if value.get("status") in {"completed", "completed_with_errors", "failed"}),
                key=lambda key: _CONSTRAINT_JOBS[key]["created_at"],
            )
            while len(_CONSTRAINT_JOBS) >= 500 and completed:
                _CONSTRAINT_JOBS.pop(completed.pop(0), None)
            if len(_CONSTRAINT_JOBS) >= 500:
                raise RuntimeError("The in-process constraint job registry is full; wait for jobs to complete and retry")
            _CONSTRAINT_JOBS[job_id] = job
        try:
            _CONSTRAINT_JOB_EXECUTOR.submit(_copy_constraint_job, job_id, target, missing, workers)
        except Exception:
            with _CONSTRAINT_JOBS_LOCK:
                _CONSTRAINT_JOBS.pop(job_id, None)
            raise
        return {"available": True, "connected": True, "dry_run": False,
                "job_id": job_id, "status": "queued", "status_tool": "copy_designated_db_constraints_status",
                "plan": plan}
    from concurrent.futures import ThreadPoolExecutor, as_completed

    created: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="designated-constraint-copy") as pool:
        futures = {pool.submit(_copy_constraint, target, key, definition): key
                   for key, definition in missing}
        for future in as_completed(futures):
            key = futures[future]
            try:
                future.result()
                created.append({"schema": key[0], "table": key[1], "constraint": key[2]})
            except Exception as exc:
                failures.append({"schema": key[0], "table": key[1], "constraint": key[2],
                                 "error_type": type(exc).__name__})
    return {"available": not failures, "connected": True, "dry_run": False,
            "created_count": len(created), "created": created[:200],
            "failures": failures[:200], "plan": plan}


def copy_designated_db_table_data(args: dict[str, Any]) -> dict[str, Any]:
    dbname = str(args.get("dbname") or "").strip()
    schema = str(args.get("schema") or "public").strip()
    resource = str(args.get("resource") or "").strip()
    tables = args.get("tables")
    port = args.get("expected_port")
    timeout = args.get("timeout_seconds", 600)
    if not dbname or len(dbname) > 128 or not resource:
        raise ValueError("dbname and resource must be provided")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,62}", schema):
        raise ValueError("schema must be a simple PostgreSQL identifier")
    if not isinstance(tables, list) or not 1 <= len(tables) <= 100:
        raise ValueError("tables must contain between 1 and 100 table names")
    if any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,62}", name)
           for name in tables) or len(set(tables)) != len(tables):
        raise ValueError("tables must contain unique simple PostgreSQL identifiers")
    if port is not None and (isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535):
        raise ValueError("expected_port must be an integer from 1 through 65535")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 86400:
        raise ValueError("timeout_seconds must be an integer from 1 through 86400")
    pair = _selected_pair(args)
    if pair is None:
        return {"available": False, "reason": "Source or target saved connection could not be resolved"}
    source, target, source_name, target_name = pair
    if str(target.get("database")) != dbname or (port is not None and int(target.get("port")) != port):
        raise ValueError("dbname or expected_port does not match the saved target connection")
    plan_base = {"source_connection": source_name, "source_database": str(source["database"]),
                 "target_connection": target_name, "target_database": dbname,
                 "target_host": str(target["host"]), "target_port": int(target["port"]),
                 "schema": schema, "tables": tables, "timeout_seconds": timeout}
    if not bool(args.get("connect", True)):
        return {"available": True, "connected": False, "plan": plan_base}
    shapes = {}
    errors = []
    for table in tables:
        try:
            source_shape = _table_shape(source, schema, table)
            target_shape = _table_shape(target, schema, table)
            if source_shape is None or target_shape is None:
                errors.append({"table": table, "reason": "table_missing"})
                continue
            if source_shape[0] != target_shape[0]:
                errors.append({"table": table, "reason": "column_layout_mismatch"})
                continue
            shapes[table] = {"columns": [name for name, _ in source_shape[0]],
                             "source_rows": source_shape[1], "target_rows": target_shape[1]}
        except Exception as exc:
            errors.append({"table": table, "reason": type(exc).__name__})
    plan = {**plan_base, "table_plan": shapes, "errors": errors}
    if errors or len(shapes) != len(tables):
        return {"available": False, "connected": True, "plan": plan}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "connected": True, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}

    started = time.monotonic()
    copied = []
    failures = []
    for table in tables:
        if time.monotonic() - started >= timeout:
            failures.append({"table": table, "reason": "overall_timeout"})
            break
        columns = shapes[table]["columns"]
        column_sql = sql.SQL(",").join(map(sql.Identifier, columns))
        select_sql = sql.SQL("COPY (SELECT {} FROM {}.{}) TO STDOUT WITH (FORMAT CSV)").format(
            column_sql, sql.Identifier(schema), sql.Identifier(table))
        copy_sql = sql.SQL("COPY {}.{} ({}) FROM STDIN WITH (FORMAT CSV)").format(
            sql.Identifier(schema), sql.Identifier(table), column_sql)
        try:
            with tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024, mode="w+b") as stream:
                source_connection = psycopg2.connect(
                    host=source["host"], port=int(source["port"]), dbname=source["database"],
                    user=source["username"], password=source["password"],
                    sslmode=source.get("sslmode", "prefer"), connect_timeout=10,
                    options=f"-c default_transaction_read_only=on -c statement_timeout={timeout * 1000}")
                try:
                    with source_connection, source_connection.cursor() as cursor:
                        cursor.execute("SET TRANSACTION READ ONLY")
                        cursor.copy_expert(select_sql.as_string(cursor), _LimitedWriter(stream, 1024 * 1024 * 1024))
                finally:
                    source_connection.close()
                stream.seek(0)
                target_connection = psycopg2.connect(
                    host=target["host"], port=int(target["port"]), dbname=target["database"],
                    user=target["username"], password=target["password"],
                    sslmode=target.get("sslmode", "prefer"), connect_timeout=10,
                    options=f"-c statement_timeout={timeout * 1000}")
                try:
                    with target_connection, target_connection.cursor() as cursor:
                        cursor.copy_expert(copy_sql.as_string(cursor), stream)
                finally:
                    target_connection.close()
            copied.append({"table": table, "rows": shapes[table]["source_rows"]})
        except Exception as exc:
            failures.append({"table": table, "reason": type(exc).__name__})
    return {"available": not failures, "connected": True, "dry_run": False,
            "copied": copied, "copied_count": len(copied), "failures": failures,
            "plan": plan}


def copy_designated_db_database(args: dict[str, Any]) -> dict[str, Any]:
    dbname = str(args.get("dbname") or "").strip()
    port = args.get("expected_port")
    timeout = args.get("timeout_seconds", 3600)
    if not dbname or len(dbname) > 128 or any(ord(ch) < 32 for ch in dbname):
        raise ValueError("dbname must be a valid target database name")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("expected_port must be an integer from 1 through 65535")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 86400:
        raise ValueError("timeout_seconds must be an integer from 1 through 86400")
    pair = _selected_pair(args)
    if pair is None:
        return {"available": False, "reason": "Source or target saved connection could not be resolved"}
    source, target, source_name, target_name = pair
    if str(target.get("database")) != dbname or int(target.get("port")) != port:
        raise ValueError("dbname and expected_port must match the saved target connection")
    if (str(source.get("host")).casefold() == str(target.get("host")).casefold()
            and int(source.get("port")) == int(target.get("port"))
            and str(source.get("database")).casefold() == dbname.casefold()):
        raise ValueError("source and target identify the same PostgreSQL database")
    plan = {"source_connection": source_name, "source_database": str(source["database"]),
            "target_connection": target_name, "target_database": dbname,
            "target_host": str(target["host"]), "target_port": port,
            "operation": "restore source database objects over target objects",
            "no_owner": True, "no_acl": True, "timeout_seconds": timeout}
    if not bool(args.get("connect", True)):
        return {"available": True, "connected": False, "plan": plan}
    if bool(args.get("dry_run", True)) or not bool(args.get("confirm", False)):
        return {"available": True, "connected": False, "dry_run": True,
                "confirm_required": not bool(args.get("confirm", False)), "plan": plan}
    pg_dump = shutil.which("pg_dump.exe") or shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore.exe") or shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        return {"available": False, "started": False, "plan": plan,
                "reason": "pg_dump and pg_restore are required on PATH"}
    source_env = os.environ.copy()
    source_env.update({"PGHOST": str(source["host"]), "PGPORT": str(source["port"]),
                       "PGUSER": str(source["username"]), "PGDATABASE": str(source["database"]),
                       "PGPASSWORD": str(source["password"])})
    target_env = os.environ.copy()
    target_env.update({"PGHOST": str(target["host"]), "PGPORT": str(target["port"]),
                       "PGUSER": str(target["username"]), "PGDATABASE": dbname,
                       "PGPASSWORD": str(target["password"])})
    for env, record in ((source_env, source), (target_env, target)):
        if record.get("sslmode"):
            env["PGSSLMODE"] = str(record["sslmode"])
    source_process = restore_process = None
    started = time.monotonic()
    try:
        source_process = subprocess.Popen(
            [pg_dump, "--host", str(source["host"]), "--port", str(source["port"]),
             "--username", str(source["username"]), "--dbname", str(source["database"]),
             "--format=custom", "--no-owner", "--no-acl"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=source_env, shell=False)
        restore_process = subprocess.Popen(
            [pg_restore, "--host", str(target["host"]), "--port", str(target["port"]),
             "--username", str(target["username"]), "--dbname", dbname,
             "--clean", "--if-exists", "--exit-on-error", "--no-owner", "--no-acl"],
            stdin=source_process.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            env=target_env, shell=False)
        if source_process.stdout:
            source_process.stdout.close()
        _, restore_error = restore_process.communicate(timeout=timeout)
        remaining = max(1, timeout - int(time.monotonic() - started))
        source_error = source_process.communicate(timeout=remaining)[1]
        completed = restore_process.returncode == 0 and source_process.returncode == 0
        return {"available": completed, "started": True, "completed": completed,
                "source_exit_code": source_process.returncode,
                "restore_exit_code": restore_process.returncode,
                "plan": plan,
                "reason": None if completed else "Database copy failed; diagnostics were suppressed"}
    except subprocess.TimeoutExpired:
        for process in (restore_process, source_process):
            if process is not None and process.poll() is None:
                process.kill()
        for process in (restore_process, source_process):
            if process is not None:
                try:
                    process.communicate(timeout=5)
                except (subprocess.TimeoutExpired, OSError):
                    pass
        return {"available": False, "started": True, "timed_out": True,
                "plan": plan, "reason": "Database copy exceeded its time limit"}
    except OSError as exc:
        for process in (restore_process, source_process):
            if process is not None and process.poll() is None:
                process.kill()
        return {"available": False, "started": bool(source_process), "plan": plan,
                "reason": f"Database copy could not start ({type(exc).__name__})"}

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2 import sql


_SOURCES = {"private-choice-1": "POSTGRES_COMMON_REMOTE_PRIVATE_CHOICE_1_CONNECTION",
            "sdm": "POSTGRES_COMMON_REMOTE_SDM_CONNECTION"}
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_MAX_TABLES = 5000


def _target(source: str, resource: str | None, dbname: str | None,
            expected_port: int | None) -> tuple[str, dict[str, Any]]:
    env_name = _SOURCES[source]
    connection_name = os.environ.get(env_name, "").strip()
    if not connection_name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,99}", connection_name):
        raise RuntimeError(f"Set {env_name} to the saved connection name for this source")
    root = Path(os.environ.get("ORACLE_SINGLE_ROOT") or Path(__file__).resolve().parents[1])
    config_path = root / ".db" / "connections.json"
    try:
        document = json.loads(config_path.read_text(encoding="utf-8"))
        record = document["connections"][connection_name]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError("Could not load the configured saved PostgreSQL connection") from exc
    required = ("engine", "host", "port", "database", "username", "password")
    if not isinstance(record, dict) or any(record.get(field) in (None, "") for field in required):
        raise RuntimeError("The selected saved connection is incomplete")
    if str(record["engine"]).casefold() != "postgresql":
        raise RuntimeError("The selected saved connection is not PostgreSQL")
    if dbname and dbname != record["database"]:
        raise ValueError("dbname must match the selected saved connection database")
    if expected_port is not None and int(record["port"]) != expected_port:
        raise ValueError("expected_port does not match the saved connection port")
    if resource and resource not in {str(record["host"]), connection_name}:
        raise ValueError("resource must match the selected saved connection name or host")
    return connection_name, record


def _connect(record: dict[str, Any], timeout: int):
    return psycopg2.connect(host=record["host"], port=record["port"],
                            dbname=record["database"], user=record["username"],
                            password=record["password"],
                            sslmode=record.get("sslmode", "prefer"),
                            connect_timeout=min(30, max(3, timeout)))


def _target_tables(record: dict[str, Any]) -> list[tuple[str, str]]:
    with _connect(record, 30) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.nspname,c.relname FROM pg_class c "
                "JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.relkind IN ('r','p') "
                "AND n.nspname NOT IN ('pg_catalog','information_schema') "
                "AND n.nspname NOT LIKE 'pg_toast%' "
                "ORDER BY n.nspname,c.relname LIMIT %s", (_MAX_TABLES + 1,))
            tables = [(row[0], row[1]) for row in cursor.fetchall()]
    if len(tables) > _MAX_TABLES:
        raise RuntimeError(f"Database has more than the {_MAX_TABLES} table safety limit")
    return tables


def _run_job(job_id: str, record: dict[str, Any], tables: list[tuple[str, str]],
             workers: int, timeout_seconds: int) -> None:
    job = _JOBS[job_id]
    deadline = time.monotonic() + timeout_seconds
    def analyze(item: tuple[str, str]) -> dict[str, Any]:
        schema_name, table_name = item
        remaining = max(1, int(deadline - time.monotonic()))
        try:
            with _connect(record, min(30, remaining)) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('statement_timeout', %s, false)",
                                   (str(max(1000, remaining * 1000)),))
                    cursor.execute(sql.SQL("ANALYZE {}.{}").format(
                        sql.Identifier(schema_name), sql.Identifier(table_name)))
            return {"schema": schema_name, "table": table_name, "status": "completed"}
        except Exception as exc:
            return {"schema": schema_name, "table": table_name,
                    "status": "failed", "error_type": type(exc).__name__}

    results: list[dict[str, Any]] = []
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers,
                                                   thread_name_prefix="remote-analyze") as pool:
            futures = {pool.submit(analyze, item): item for item in tables}
            for future in concurrent.futures.as_completed(futures, timeout=timeout_seconds):
                results.append(future.result())
                with _JOBS_LOCK:
                    job["completed"] = len(results)
                    job["failed"] = sum(row["status"] == "failed" for row in results)
                    job["results"] = results[-200:]
    except concurrent.futures.TimeoutError:
        with _JOBS_LOCK:
            job["status"] = "timed_out"
            job["results"] = results[-200:]
    except Exception as exc:
        with _JOBS_LOCK:
            job["status"] = "failed"
            job["error_type"] = type(exc).__name__
    else:
        with _JOBS_LOCK:
            job["status"] = "completed" if not any(r["status"] == "failed" for r in results) else "completed_with_errors"
            job["results"] = results[-200:]
    finally:
        with _JOBS_LOCK:
            job["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def analyze_parallel_remote(args: dict[str, Any]) -> dict[str, Any]:
    source = str(args.get("source", ""))
    if source not in _SOURCES:
        raise ValueError("source must be private-choice-1 or sdm")
    jobs = args.get("jobs", 100)
    timeout = args.get("timeout_seconds", 21600)
    if isinstance(jobs, bool) or not isinstance(jobs, int) or not 1 <= jobs <= 100:
        raise ValueError("jobs must be an integer from 1 through 100")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 21600:
        raise ValueError("timeout_seconds must be an integer from 1 through 21600")
    connection_name, record = _target(source, args.get("resource"), args.get("dbname"), args.get("expected_port"))
    if args.get("connect", True):
        tables = _target_tables(record)
    else:
        tables = []
    plan = {"source": source, "connection": connection_name,
            "database": record["database"], "table_count": len(tables),
            "jobs": jobs, "operation": "ANALYZE", "vacuum": False}
    if args.get("dry_run", True):
        return {"available": True, "dry_run": True, "plan": plan,
                "message": "Preview only; set dry_run=false and confirm=true to run ANALYZE."}
    if not args.get("confirm", False):
        return {"available": True, "dry_run": True, "confirm_required": True, "plan": plan}
    if not args.get("connect", True):
        return {"available": False, "plan": plan,
                "reason": "connect=false prevents execution; set connect=true after reviewing the target"}
    if not tables:
        return {"available": True, "dry_run": False, "changed": False,
                "status": "no_user_tables", "plan": plan}
    job_id = uuid.uuid4().hex[:12]
    state = {"job_id": job_id, "status": "running", "source": source,
             "connection": connection_name, "database": record["database"],
             "table_count": len(tables), "jobs": jobs, "completed": 0,
             "failed": 0, "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "results": []}
    with _JOBS_LOCK:
        _JOBS[job_id] = state
    worker = threading.Thread(target=_run_job, args=(job_id, record, tables, jobs, timeout),
                              name="analyze-" + job_id, daemon=True)
    worker.start()
    if not args.get("wait", True):
        return {"available": True, "dry_run": False, "job": dict(state)}
    worker.join(timeout=timeout)
    with _JOBS_LOCK:
        snapshot = dict(state)
    snapshot.pop("results", None)
    return {"available": True, "dry_run": False, "job": snapshot,
            "still_running": worker.is_alive()}


def analyze_parallel_remote_status(args: dict[str, Any]) -> dict[str, Any]:
    job_id = str(args.get("job_id", ""))
    if not re.fullmatch(r"[0-9a-fA-F]{12}", job_id):
        raise ValueError("job_id must contain exactly 12 hexadecimal characters")
    with _JOBS_LOCK:
        job = _JOBS.get(job_id.lower())
        if job is None:
            return {"available": True, "job_id": job_id.lower(), "status": "unknown_or_expired"}
        result = dict(job)
    if len(result.get("results", [])) > 200:
        result["results"] = result["results"][-200:]
    return result

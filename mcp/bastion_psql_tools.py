from __future__ import annotations

import concurrent.futures
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from typing import Any

import psycopg2


_HOST = re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?|\[[0-9A-Fa-f:]+\])$")
_USER = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,62}$")
_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.RLock()
_MAX_ROWS = 1000
_MAX_RESULT_BYTES = 2_000_000


def _host(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _HOST.fullmatch(value.strip()) or value.strip().startswith("-"):
        raise ValueError(f"{label} must be a hostname, IPv4, or bracketed IPv6 address")
    normalized = value.strip()
    if normalized.startswith("["):
        normalized = normalized[1:-1]
        ipaddress.IPv6Address(normalized)
    return normalized


def _port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _run_job(job_id: str, request: dict[str, Any]) -> None:
    state = _JOBS[job_id]
    ssh_path = shutil.which("ssh")
    if not ssh_path:
        with _LOCK:
            state.update(status="failed", error="OpenSSH client was not found", finished_at=time.time())
        return
    port = _port()
    ssh_command = [ssh_path, "-N", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                   "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30",
                   "-L", f"127.0.0.1:{port}:{request['host']}:5432", request["bastion"]]
    try:
        tunnel = subprocess.Popen(ssh_command, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  shell=False)
    except OSError as exc:
        with _LOCK:
            state.update(status="failed", error=f"Could not start SSH tunnel ({type(exc).__name__})",
                          finished_at=time.time())
        return
    state["tunnel"] = tunnel
    connection = None
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if state["cancel"].is_set():
                raise InterruptedError("cancelled")
            if tunnel.poll() is not None:
                raise RuntimeError("SSH tunnel exited before the database connection started")
            try:
                connection = psycopg2.connect(host="127.0.0.1", port=port,
                                              dbname=request["dbname"], user=request["user"],
                                              password=request.get("password"), connect_timeout=3,
                                              sslmode="prefer", application_name="postgres-common-bastion")
                break
            except psycopg2.OperationalError:
                time.sleep(0.25)
        if connection is None:
            raise TimeoutError("Database connection through the bastion timed out")
        state["connection"] = connection
        with connection:
            cursor_handle = connection.cursor(name="bastion_read_result") if request["read_only"] else connection.cursor()
            with cursor_handle as cursor:
                if request["read_only"]:
                    cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute("SELECT set_config('statement_timeout', %s, true)",
                               (str(request["statement_timeout_ms"]),))
                cursor.execute(request["sql"])
                if cursor.description:
                    columns = [column.name for column in cursor.description]
                    raw_rows = cursor.fetchmany(_MAX_ROWS + 1)
                    truncated = len(raw_rows) > _MAX_ROWS
                    rows = [dict(zip(columns, row)) for row in raw_rows[:_MAX_ROWS]]
                    payload = {"columns": columns, "rows": rows, "truncated": truncated,
                               "row_count": len(rows)}
                else:
                    payload = {"row_count": None, "affected_rows": cursor.rowcount}
        encoded = json.dumps(payload, default=str, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > _MAX_RESULT_BYTES:
            payload = {"columns": payload.get("columns", []), "rows": [],
                       "truncated": True, "reason": "Result exceeded the output byte limit"}
        with _LOCK:
            state.update(status="completed", result=payload, finished_at=time.time())
    except InterruptedError:
        with _LOCK:
            state.update(status="cancelled", finished_at=time.time())
    except (psycopg2.Error, OSError, TimeoutError, RuntimeError) as exc:
        with _LOCK:
            state.update(status="failed", error_type=type(exc).__name__,
                          error="Database operation failed; credential and driver details were suppressed",
                          finished_at=time.time())
    finally:
        if connection is not None:
            try:
                connection.close()
            except psycopg2.Error:
                pass
        if tunnel.poll() is None:
            tunnel.terminate()
            try:
                tunnel.wait(timeout=3)
            except subprocess.TimeoutExpired:
                tunnel.kill()
        state.pop("connection", None)
        state.pop("tunnel", None)


def bastion_psql(args: dict[str, Any]) -> dict[str, Any]:
    bastion = _host(args.get("bastion"), "bastion")
    host = _host(args.get("host"), "host")
    user = args.get("user")
    if not isinstance(user, str) or not _USER.fullmatch(user):
        raise ValueError("user must be a simple PostgreSQL role name")
    dbname = args.get("dbname") or "postgres"
    if not isinstance(dbname, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,63}", dbname):
        raise ValueError("dbname must be a simple PostgreSQL database name")
    statement = args.get("sql")
    if not isinstance(statement, str) or not statement.strip() or len(statement.encode("utf-8")) > 1_000_000:
        raise ValueError("sql must be a non-empty string of at most one megabyte")
    read_only = bool(args.get("read_only", True))
    if read_only:
        from postgres_tools import validate_readonly_sql

        statement = validate_readonly_sql(statement)
    password = args.get("password")
    if password is not None and (not isinstance(password, str) or "\0" in password):
        raise ValueError("password must be a string without NUL characters")
    timeout_ms = args.get("statement_timeout_ms", 120000)
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or not 100 <= timeout_ms <= 3_600_000:
        raise ValueError("statement_timeout_ms must be from 100 through 3600000")
    wait_timeout = float(args.get("wait_timeout_seconds", 7200))
    if not 1 <= wait_timeout <= 21600:
        raise ValueError("wait_timeout_seconds must be from 1 through 21600")
    if args.get("dry_run", False):
        return {"available": True, "dry_run": True, "queued": False,
                "target": {"bastion": bastion, "host": host, "dbname": dbname,
                           "user": user, "read_only": read_only},
                "sql_bytes": len(statement.encode("utf-8")),
                "message": "Preview only; no SSH or database connection was opened."}
    job_id = uuid.uuid4().hex[:12]
    state = {"job_id": job_id, "status": "running", "created_at": time.time(),
             "target": {"bastion": bastion, "host": host, "dbname": dbname,
                        "user": user, "read_only": read_only},
             "cancel": threading.Event()}
    request = {"bastion": bastion, "host": host, "user": user, "dbname": dbname,
               "password": password, "read_only": read_only, "sql": statement,
               "statement_timeout_ms": timeout_ms}
    with _LOCK:
        _JOBS[job_id] = state
    worker = threading.Thread(target=_run_job, args=(job_id, request),
                              name="bastion-psql-" + job_id, daemon=True)
    state["worker"] = worker
    worker.start()
    if not args.get("wait", False):
        return {"available": True, "queued": True, "job_id": job_id, "status": "running",
                "target": state["target"]}
    worker.join(timeout=wait_timeout)
    with _LOCK:
        result = {key: value for key, value in state.items()
                  if key not in {"cancel", "worker", "connection", "tunnel"}}
    result["still_running"] = worker.is_alive()
    result.pop("created_at", None)
    if "finished_at" in result:
        result["duration_seconds"] = round(result["finished_at"] - state["created_at"], 3)
    return result


def bastion_psql_status(args: dict[str, Any]) -> dict[str, Any]:
    job_id = str(args.get("job_id", ""))
    if not re.fullmatch(r"[0-9a-fA-F]{12}", job_id):
        raise ValueError("job_id must contain exactly 12 hexadecimal characters")
    with _LOCK:
        state = _JOBS.get(job_id.lower())
        if state is None:
            return {"available": True, "job_id": job_id.lower(), "status": "unknown_or_expired"}
        result = {key: value for key, value in state.items()
                  if key not in {"cancel", "worker", "connection", "tunnel", "created_at"}}
        if "finished_at" in state:
            result["duration_seconds"] = round(state["finished_at"] - state["created_at"], 3)
        elif "created_at" in state:
            result["elapsed_seconds"] = round(time.time() - state["created_at"], 3)
    return result


def bastion_psql_cancel(args: dict[str, Any]) -> dict[str, Any]:
    job_id = str(args.get("job_id", ""))
    if not re.fullmatch(r"[0-9a-fA-F]{12}", job_id):
        raise ValueError("job_id must contain exactly 12 hexadecimal characters")
    with _LOCK:
        state = _JOBS.get(job_id.lower())
        if state is None:
            return {"available": True, "job_id": job_id.lower(), "cancelled": False,
                    "reason": "Job is unknown or expired"}
        if state.get("status") != "running":
            return {"available": True, "job_id": job_id.lower(), "cancelled": False,
                    "status": state.get("status")}
        state["cancel"].set()
        connection = state.get("connection")
        tunnel = state.get("tunnel")
    if connection is not None:
        try:
            connection.cancel()
        except psycopg2.Error:
            pass
    if tunnel is not None and tunnel.poll() is None:
        tunnel.terminate()
    return {"available": True, "job_id": job_id.lower(), "cancelled": True,
            "signal": "SIGTERM-equivalent"}

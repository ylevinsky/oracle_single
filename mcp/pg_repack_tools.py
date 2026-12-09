from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,62}\Z")
_TABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,62}(?:\.[A-Za-z_][A-Za-z0-9_$]{0,62})?\Z")
_ORDER = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*(?:\s+(?:ASC|DESC))?(?:\s*,\s*[A-Za-z_][A-Za-z0-9_$]*(?:\s+(?:ASC|DESC))?)*\Z", re.I)


def repack_table(args: dict[str, Any]) -> dict[str, Any]:
    tables = args.get("tables") or []
    if not isinstance(tables, list) or len(tables) > 100 or any(
            not isinstance(item, str) or not _TABLE.fullmatch(item.strip()) for item in tables):
        raise ValueError("tables must contain at most 100 simple table or schema.table names")
    tables = list(dict.fromkeys(item.strip() for item in tables))
    schema = str(args.get("schema") or "public").strip()
    if not _IDENT.fullmatch(schema):
        raise ValueError("schema must be a simple PostgreSQL identifier")
    whole_schema = bool(args.get("whole_schema", False))
    if whole_schema and tables:
        raise ValueError("tables and whole_schema cannot be selected together")
    if not whole_schema and not tables and not args.get("index"):
        raise ValueError("provide tables, index, or whole_schema=true")
    index = str(args.get("index") or "").strip()
    if index and not _IDENT.fullmatch(index):
        raise ValueError("index must be a simple PostgreSQL identifier")
    if index and (tables or whole_schema):
        raise ValueError("index selection cannot be combined with tables or whole_schema")
    jobs = int(args.get("jobs", 1))
    timeout = int(args.get("timeout_seconds", 3600))
    wait_timeout = int(args.get("wait_timeout", 60))
    if not 1 <= jobs <= 64:
        raise ValueError("jobs must be between 1 and 64")
    if not 1 <= timeout <= 14400:
        raise ValueError("timeout_seconds must be between 1 and 14400")
    if not 0 <= wait_timeout <= 3600:
        raise ValueError("wait_timeout must be between 0 and 3600")
    min_dead_pct = args.get("min_dead_pct")
    if min_dead_pct is not None and (isinstance(min_dead_pct, bool) or not 0 <= float(min_dead_pct) <= 100):
        raise ValueError("min_dead_pct must be between 0 and 100")
    order_by = str(args.get("order_by") or "").strip()
    if order_by and not _ORDER.fullmatch(order_by):
        raise ValueError("order_by accepts only comma-separated column names with optional ASC or DESC")
    if order_by and bool(args.get("no_order", False)):
        raise ValueError("order_by and no_order cannot both be selected")
    tablespace = str(args.get("tablespace") or "").strip()
    if tablespace and not _IDENT.fullmatch(tablespace):
        raise ValueError("tablespace must be a simple PostgreSQL identifier")

    executable = shutil.which("pg_repack") or shutil.which("pg_repack.exe")
    if not executable:
        return {"available": False, "changed": False, "reason": "pg_repack executable was not found on PATH"}
    from postgres_mcp import _connection

    record = _connection()
    command = [executable, "--host", str(record["host"]), "--port", str(record["port"]),
               "--username", str(record["username"]), "--dbname", str(record["database"]),
               "--jobs", str(jobs), "--wait-timeout", str(wait_timeout)]
    if whole_schema:
        command.extend(["--schema", schema])
    for table in tables:
        command.extend(["--table", table])
    if index:
        command.extend(["--index", index])
    if min_dead_pct is not None:
        command.extend(["--min-heap-tuple", str(max(0, min(100, 100 - float(min_dead_pct))))])
    if order_by:
        command.extend(["--order-by", order_by])
    if bool(args.get("no_order", False)):
        command.append("--no-order")
    if bool(args.get("no_analyze", False)):
        command.append("--no-analyze")
    if tablespace:
        command.extend(["--tablespace", tablespace])
    if bool(args.get("moveidx", False)):
        command.append("--moveidx")
    if bool(args.get("only_indexes", False)):
        command.append("--only-indexes")
    if args.get("kill_backends") is False:
        command.append("--no-kill-backend")
    if bool(args.get("no_superuser_check", False)):
        command.append("--no-superuser-check")
    if bool(args.get("echo", False)):
        command.append("--echo")

    safe_command = [os.path.basename(executable), *command[1:]]
    if bool(args.get("dry_run", True)):
        return {"available": True, "changed": False, "dry_run": True, "confirm_required": True,
                "command": safe_command, "selected_tables": tables, "schema": schema if whole_schema else None,
                "message": "Preview only; set dry_run=false and confirm=true to execute"}
    if not bool(args.get("confirm", False)):
        return {"available": True, "changed": False, "dry_run": False, "confirm_required": True,
                "command": safe_command, "message": "Set confirm=true to run pg_repack"}

    environment = {**os.environ, "PGPASSWORD": str(record["password"]),
                   "PGSSLMODE": str(record.get("sslmode", "prefer"))}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=timeout, shell=False,
                                env=environment, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "changed": False, "timed_out": True, "command": safe_command,
                "reason": "pg_repack exceeded timeout_seconds"}
    except OSError as exc:
        return {"available": False, "changed": False, "command": safe_command,
                "reason": f"pg_repack could not start ({type(exc).__name__})"}
    output = result.stdout.decode("utf-8", errors="replace")[:8000]
    output = re.sub(r"(?i)(password|passwd|token|secret|api[_-]?key)\s*[:=]\s*([^\s,;]+)",
                    r"\1=[REDACTED]", output)
    return {"available": result.returncode == 0, "changed": result.returncode == 0,
            "dry_run": False, "exit_code": result.returncode, "command": safe_command,
            "output": output, "truncated": len(result.stdout) > 8000,
            "reason": None if result.returncode == 0 else "pg_repack failed; stderr suppressed"}

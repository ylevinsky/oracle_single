from __future__ import annotations

import json
import os
import shlex
import subprocess
from typing import Any


def refresh_airflow_postgres_dag(args: dict[str, Any]) -> dict[str, Any]:
    """Register or refresh the PostgreSQL monitoring DAG without executing it."""
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    payload = {"dry_run": dry_run, "execute_dag": False}
    if not dry_run and not confirm:
        return {"available": True, "updated": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_REFRESH_AIRFLOW_POSTGRES_DAG_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "updated": False, "dry_run": dry_run,
                "plan": payload, "reason": f"Set {variable} to the configured DAG registration command"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=600, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "updated": False, "dry_run": dry_run, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "updated": False, "dry_run": dry_run,
                "reason": f"DAG registration command could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "updated": result.returncode == 0 and not dry_run,
            "completed": result.returncode == 0, "dry_run": dry_run,
            "dag_executed": False, "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}

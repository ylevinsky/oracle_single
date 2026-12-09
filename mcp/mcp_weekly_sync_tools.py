from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


_SECRET = re.compile(r"(?i)(password|passwd|token|secret|api[_-]?key|authorization)\s*[:=]\s*([^\s,;]+)")
_BEARER = re.compile(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]{12,}")
_URL_CREDENTIAL = re.compile(r"(://[^:/\s]+:)[^@/\s]+@")
_MAX_OUTPUT = 32_000


def run_mcp_weekly_sync(args: dict[str, Any]) -> dict[str, Any]:
    timeout = args.get("timeout_s", 3600)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 21600:
        raise ValueError("timeout_s must be an integer from 1 through 21600")
    raw = os.environ.get("POSTGRES_COMMON_WEEKLY_SYNC_COMMAND", "").strip()
    if not raw:
        return {"available": False, "completed": False,
                "reason": "Set POSTGRES_COMMON_WEEKLY_SYNC_COMMAND to a JSON string array for the approved maintenance procedure"}
    try:
        command = json.loads(raw)
    except json.JSONDecodeError:
        return {"available": False, "completed": False,
                "reason": "POSTGRES_COMMON_WEEKLY_SYNC_COMMAND must be a JSON string array"}
    if (not isinstance(command, list) or not command or len(command) > 32 or
        any(not isinstance(part, str) or not part or "\0" in part for part in command)):
        return {"available": False, "completed": False,
                "reason": "Configured weekly sync command must contain 1-32 non-empty string arguments"}
    executable = command[0]
    resolved = shutil.which(executable) if not Path(executable).is_absolute() else executable
    if not resolved or not Path(resolved).is_file():
        return {"available": False, "completed": False,
                "reason": "Configured weekly sync executable was not found"}
    command[0] = resolved
    raw_cwd = os.environ.get("POSTGRES_COMMON_WEEKLY_SYNC_CWD")
    cwd = Path(raw_cwd).expanduser() if raw_cwd else Path(__file__).resolve().parents[1]
    if cwd.is_symlink() or not cwd.is_dir():
        return {"available": False, "completed": False,
                "reason": "Configured weekly sync working directory is not a regular directory"}
    try:
        process = subprocess.run(command, cwd=str(cwd), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 timeout=timeout, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "completed": False, "timed_out": True,
                "timeout_seconds": timeout,
                "reason": "Weekly MCP sync exceeded its configured timeout"}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"Weekly MCP sync could not start ({type(exc).__name__})"}
    decoded = process.stdout.decode("utf-8", errors="replace")
    sanitized = _SECRET.sub(r"\1=[REDACTED]", decoded)
    sanitized = _BEARER.sub("Bearer [REDACTED]", sanitized)
    sanitized = _URL_CREDENTIAL.sub(r"\1[REDACTED]@", sanitized)
    return {"available": True, "completed": process.returncode == 0,
            "exit_code": process.returncode, "timeout_seconds": timeout,
            "output": sanitized[-_MAX_OUTPUT:],
            "output_truncated": len(sanitized) > _MAX_OUTPUT,
            "working_directory": str(cwd)}

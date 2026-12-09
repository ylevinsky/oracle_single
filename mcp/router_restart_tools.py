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


def restart_own_super_mcp_router(args: dict[str, Any]) -> dict[str, Any]:
    raw = os.environ.get("SUPER_MCP_RESTART_COMMAND", "").strip()
    if not raw:
        return {"available": False, "restarted": False,
                "reason": "Set SUPER_MCP_RESTART_COMMAND to a JSON string array for the local router restart command"}
    try:
        command = json.loads(raw)
    except json.JSONDecodeError:
        return {"available": False, "restarted": False,
                "reason": "SUPER_MCP_RESTART_COMMAND must be a JSON string array"}
    if (not isinstance(command, list) or not command or len(command) > 32 or
        any(not isinstance(part, str) or not part or "\0" in part for part in command)):
        return {"available": False, "restarted": False,
                "reason": "Configured restart command must contain 1-32 non-empty string arguments"}
    executable = command[0]
    resolved = shutil.which(executable) if not Path(executable).is_absolute() else executable
    if not resolved or not Path(resolved).is_file():
        return {"available": False, "restarted": False,
                "reason": "Configured router restart executable was not found"}
    command[0] = resolved
    cwd = Path(os.environ.get("SUPER_MCP_RESTART_CWD") or Path(__file__).resolve().parents[1]).expanduser()
    if cwd.is_symlink() or not cwd.is_dir():
        return {"available": False, "restarted": False,
                "reason": "Configured router restart working directory is not a regular directory"}
    if not args.get("confirm", False):
        return {"available": True, "restarted": False, "confirm_required": True,
                "working_directory": str(cwd),
                "message": "Set confirm=true to invoke the configured Super-MCP router restart command."}
    try:
        result = subprocess.run(command, cwd=str(cwd), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=120, shell=False, check=False)
    except subprocess.TimeoutExpired:
        return {"available": False, "restarted": False, "timed_out": True,
                "reason": "Router restart command exceeded 120 seconds"}
    except OSError as exc:
        return {"available": False, "restarted": False,
                "reason": f"Router restart command could not start ({type(exc).__name__})"}
    output = result.stdout.decode("utf-8", errors="replace")
    output = _SECRET.sub(r"\1=[REDACTED]", output)
    output = _BEARER.sub("Bearer [REDACTED]", output)
    return {"available": result.returncode == 0, "restarted": result.returncode == 0,
            "exit_code": result.returncode, "output": output[-16000:],
            "output_truncated": len(output) > 16000,
            "working_directory": str(cwd)}

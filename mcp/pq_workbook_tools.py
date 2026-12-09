from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any


def regenerate_pq_workbook(args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args.get("path") or os.environ.get("POSTGRES_COMMON_PQ_WORKBOOK_PATH", "")).strip()
    raw_source = str(args.get("source") or "").strip()
    if not raw_path:
        return {"available": False, "regenerated": False,
                "reason": "Supply path or set POSTGRES_COMMON_PQ_WORKBOOK_PATH"}
    if len(raw_path) > 2048 or any(ord(ch) < 32 for ch in raw_path):
        raise ValueError("path must be at most 2048 characters without control characters")
    if len(raw_source) > 2048 or any(ord(ch) < 32 for ch in raw_source):
        raise ValueError("source must be at most 2048 characters without control characters")
    destination = Path(raw_path).expanduser()
    if destination.suffix.casefold() != ".xlsx":
        raise ValueError("path must identify an .xlsx workbook")
    if destination.exists() and (destination.is_symlink() or getattr(destination, "is_junction", lambda: False)()):
        raise ValueError("path must not be a symlink or junction")
    parent = destination.parent.resolve(strict=False)
    payload = {"path": str(parent / destination.name), "source": raw_source or None}
    variable = "POSTGRES_COMMON_REGENERATE_PQ_WORKBOOK_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "regenerated": False, "plan": payload,
                "reason": f"Set {variable} to the configured workbook generator"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=900, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "regenerated": False, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "regenerated": False,
                "reason": f"Workbook generator could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "regenerated": result.returncode == 0,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}

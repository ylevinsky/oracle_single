from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


_MAX_STATE_BYTES = 1024 * 1024
_MAX_LOG_BYTES = 8 * 1024 * 1024


def _pid_alive(pid: Any) -> bool | None:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 1:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


def infrastructure_local_worker_status(args: dict[str, Any]) -> dict[str, Any]:
    requested = args.get("log_lines", 3000)
    if isinstance(requested, bool) or not isinstance(requested, int) or not 0 <= requested <= 10000:
        raise ValueError("log_lines must be an integer from 0 to 10000")
    configured = os.environ.get("POSTGRES_COMMON_INFRA_WORKER_STATE_FILE", "").strip()
    if not configured:
        return {"available": False, "running": False,
                "reason": "Set POSTGRES_COMMON_INFRA_WORKER_STATE_FILE to the local worker state JSON file"}
    state_path = Path(configured).expanduser()
    if state_path.is_symlink() or getattr(state_path, "is_junction", lambda: False)() or not state_path.is_file():
        return {"available": False, "running": False,
                "reason": "Configured worker state must be a regular non-link file"}
    try:
        if state_path.stat().st_size > _MAX_STATE_BYTES:
            return {"available": False, "running": False, "reason": "Worker state file exceeds the 1 MiB limit"}
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"available": False, "running": False,
                "reason": f"Worker state could not be read ({type(exc).__name__})"}
    if not isinstance(state, dict):
        return {"available": False, "running": False, "reason": "Worker state JSON must contain an object"}
    pid = state.get("pid")
    alive = _pid_alive(pid)
    result: dict[str, Any] = {
        "available": True,
        "running": alive if alive is not None else bool(state.get("running", False)),
        "pid": pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else None,
        "started_at": state.get("started_at") if isinstance(state.get("started_at"), str) else None,
        "state": state.get("state") if isinstance(state.get("state"), str) else None,
        "log_lines_requested": requested,
    }
    log_name = state.get("log_file")
    if requested and isinstance(log_name, str) and log_name.strip():
        log_path = Path(log_name).expanduser()
        if not log_path.is_absolute():
            log_path = state_path.parent / log_path
        if log_path.is_symlink() or getattr(log_path, "is_junction", lambda: False)() or not log_path.is_file():
            result["log_reason"] = "Worker log is missing or is not a regular non-link file"
        elif log_path.stat().st_size > _MAX_LOG_BYTES:
            result["log_reason"] = "Worker log exceeds the 8 MiB read limit"
        else:
            try:
                text = log_path.read_text(encoding="utf-8", errors="replace")
                from database_registry_tools import _redact

                lines = text.splitlines()[-requested:]
                result["logs"] = _redact("\n".join(lines))
                result["log_lines_returned"] = len(lines)
            except OSError as exc:
                result["log_reason"] = f"Worker log could not be read ({type(exc).__name__})"
    return result

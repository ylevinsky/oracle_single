from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any


_MAX_STATE_BYTES = 1024 * 1024
_MAX_LOG_BYTES = 8 * 1024 * 1024


def infrastructure_local_worker_start(args: dict[str, Any]) -> dict[str, Any]:
    configured = os.environ.get("POSTGRES_COMMON_INFRA_WORKER_STATE_FILE", "").strip()
    command_value = os.environ.get("POSTGRES_COMMON_INFRA_WORKER_COMMAND", "").strip()
    if not configured or not command_value:
        return {"available": False, "started": False,
                "reason": "Configure POSTGRES_COMMON_INFRA_WORKER_STATE_FILE and POSTGRES_COMMON_INFRA_WORKER_COMMAND"}
    try:
        command = json.loads(command_value)
    except json.JSONDecodeError:
        command = shlex.split(command_value, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError("POSTGRES_COMMON_INFRA_WORKER_COMMAND must be a command string or JSON string array")
    repo = Path(str(args.get("repo") or "").strip()).expanduser()
    if not repo.is_dir() or repo.is_symlink() or getattr(repo, "is_junction", lambda: False)():
        raise ValueError("repo must be an existing regular directory")
    db_name = str(args.get("db_name") or "").strip()
    if not db_name or len(db_name) > 128 or not re.fullmatch(r"[A-Za-z0-9_.-]+", db_name):
        raise ValueError("db_name must be a simple database identifier")
    port = args.get("port", 8766)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("port must be an integer from 1 to 65535")
    regions = args.get("regions") or []
    if not isinstance(regions, list) or len(regions) > 50 or any(not isinstance(item, str) for item in regions):
        raise ValueError("regions must be a list of at most 50 strings")
    state_path = Path(configured).expanduser()
    if state_path.is_symlink() or getattr(state_path, "is_junction", lambda: False)():
        raise ValueError("worker state path must not be a symbolic link or junction")
    if state_path.exists():
        try:
            previous = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            previous = None
        if isinstance(previous, dict) and _pid_alive(previous.get("pid")):
            return {"available": True, "started": False, "running": True,
                    "pid": previous.get("pid"), "reason": "A worker process is already recorded as running"}
    env: dict[str, str] | None = None
    env_file = str(args.get("env_file") or "").strip()
    if env_file:
        env_path = Path(env_file).expanduser()
        if env_path.is_symlink() or getattr(env_path, "is_junction", lambda: False)() or not env_path.is_file():
            raise ValueError("env_file must be a regular non-link file")
        if env_path.stat().st_size > 1024 * 1024:
            raise ValueError("env_file exceeds the 1 MiB limit")
        env = os.environ.copy()
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                env[key] = value.strip().strip("\"'")
    log_path = state_path.with_suffix(state_path.suffix + ".log")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    log_stream = log_path.open("ab")
    full_command = [*command, "--host", "127.0.0.1", "--port", str(port), "--db-name", db_name]
    if regions:
        full_command.extend(["--regions", ",".join(regions)])
    try:
        process = subprocess.Popen(full_command, cwd=str(repo.resolve()), env=env,
                                   stdin=subprocess.DEVNULL, stdout=log_stream,
                                   stderr=subprocess.STDOUT, shell=False,
                                   close_fds=True, start_new_session=(os.name != "nt"))
    except OSError as exc:
        log_stream.close()
        return {"available": False, "started": False,
                "reason": f"Worker process could not start ({type(exc).__name__})"}
    log_stream.close()
    state = {"pid": process.pid, "running": True, "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "state": "starting", "log_file": str(log_path.resolve()), "port": port,
             "repo": str(repo.resolve()), "command_executable": Path(command[0]).name}
    encoded = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, temporary = tempfile.mkstemp(prefix=".infra-worker-", dir=str(state_path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, state_path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        try:
            process.terminate()
        except OSError:
            pass
        raise
    return {"available": True, "started": True, "pid": process.pid,
            "port": port, "state_file": str(state_path), "log_file": str(log_path.resolve())}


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

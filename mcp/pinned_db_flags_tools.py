from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any


_FLAGS = {"max_worker_processes", "max_wal_senders", "max_replication_slots"}


def _prepare(args: dict[str, Any], action: str) -> tuple[dict[str, Any], bool, bool]:
    cloud = str(args.get("cloud") or "").strip().casefold()
    if cloud not in {"aws", "azure"}:
        raise ValueError("cloud must be aws or azure")
    repo_text = str(args.get("repo_path") or "").strip()
    if repo_text:
        repo = Path(repo_text).expanduser()
        if repo.is_symlink() or getattr(repo, "is_junction", lambda: False)() or not repo.is_dir():
            raise ValueError("repo_path must identify a regular directory")
        repo = repo.resolve()
    else:
        repo = Path(__file__).resolve().parent.parent
    override_text = str(args.get("override_file") or "").strip()
    if not override_text or len(override_text) > 1024 or any(ord(ch) < 32 for ch in override_text):
        raise ValueError("override_file must be a non-empty path without control characters")
    override = Path(override_text).expanduser()
    if not override.is_absolute():
        override = repo / override
    if override.is_symlink() or getattr(override, "is_junction", lambda: False)():
        raise ValueError("override_file must not be a symlink or junction")
    try:
        override.resolve(strict=False).relative_to(repo)
    except ValueError:
        raise ValueError("override_file must be inside repo_path") from None
    if override.exists() and not override.is_file():
        raise ValueError("override_file must identify a regular file")
    capture: dict[str, int] | None = None
    if action == "pin_db_live_primary_flags":
        raw_capture = args.get("capture")
        if not isinstance(raw_capture, dict):
            raise ValueError("capture must be an object containing all three live flag values")
        capture = {}
        for flag in _FLAGS:
            value = raw_capture.get(flag)
            if isinstance(value, str) and value.strip().isdecimal():
                value = int(value.strip())
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1_000_000:
                raise ValueError(f"capture.{flag} must be an integer from 1 to 1000000")
            capture[flag] = value
    payload = {"action": action, "cloud": cloud, "repo_path": str(repo),
               "override_file": str(override.resolve(strict=False)), "flags": sorted(_FLAGS),
               "capture": capture, "target_value": 16 if action == "pin_db_replica_raise_flags" else None,
               "dry_run": bool(args.get("dry_run", True)),
               "confirm": bool(args.get("confirm", False))}
    return payload, payload["dry_run"], payload["confirm"]


def _execute(args: dict[str, Any], action: str) -> dict[str, Any]:
    payload, dry_run, confirm = _prepare(args, action)
    if not dry_run and not confirm:
        return {"available": True, "changed": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_PIN_DB_FLAGS_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "changed": False, "dry_run": dry_run,
                "plan": payload, "reason": f"Set {variable} to the configured Terraform override editor"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        result = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=300, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "changed": False, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "changed": False,
                "reason": f"Terraform override editor could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    return {"available": True, "changed": result.returncode == 0 and not dry_run,
            "completed": result.returncode == 0, "dry_run": dry_run,
            "exit_code": result.returncode,
            "output": _redact(result.stdout[:65536].decode("utf-8", errors="replace")),
            "output_truncated": len(result.stdout) > 65536}


def pin_db_live_primary_flags(args: dict[str, Any]) -> dict[str, Any]:
    return _execute(args, "pin_db_live_primary_flags")


def pin_db_replica_raise_flags(args: dict[str, Any]) -> dict[str, Any]:
    return _execute(args, "pin_db_replica_raise_flags")

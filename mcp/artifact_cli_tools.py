from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from typing import Any
from urllib.parse import urlsplit


_ACTIONS = {"status", "policy", "curation_status", "npm_dist", "npm_lock", "login_start",
            "login_finish", "use_default", "setup", "pip_install"}
_PACKAGE_TYPES = {"docker", "go", "gradle", "maven", "npm", "nuget", "pypi"}
_MUTATING = {"npm_lock", "login_start", "login_finish", "use_default", "setup", "pip_install"}


def artifact_cli(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "status").strip().casefold()
    if action not in _ACTIONS:
        raise ValueError("action is not supported")
    mode = str(args.get("mode") or "check").strip().casefold()
    if mode not in {"check", "sync"}:
        raise ValueError("mode must be check or sync")
    package_type = str(args.get("package_type") or "").strip().casefold()
    if package_type and package_type not in _PACKAGE_TYPES:
        raise ValueError("package_type is not supported")
    url = str(args.get("url") or "").strip()
    if url:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError("url must be HTTPS and must not contain credentials or a fragment")
    session_uuid = str(args.get("session_uuid") or "").strip()
    if session_uuid and not re.fullmatch(r"[A-Fa-f0-9-]{16,64}", session_uuid):
        raise ValueError("session_uuid contains unsupported characters")
    scalar_fields = ("server_id", "package_manager", "name", "version", "repo", "workspace_root",
                     "python", "project", "node", "npm_cli", "model_slug")
    values: dict[str, str | None] = {"url": url or None, "session_uuid": session_uuid or None}
    for field in scalar_fields:
        value = str(args.get(field) or "").strip()
        if len(value) > 2048 or any(ord(ch) < 32 for ch in value):
            raise ValueError(f"{field} must be at most 2048 characters without controls")
        values[field] = value or None
    packages = args.get("packages") or []
    if not isinstance(packages, list) or len(packages) > 10:
        raise ValueError("packages must contain at most 10 package names")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 256 or "\x00" in item for item in packages):
        raise ValueError("packages must contain non-empty names of at most 256 characters")
    confirm = bool(args.get("confirm", False))
    payload = {"action": action, **values, "open_browser": bool(args.get("open_browser", True)),
               "package_type": package_type or None, "mode": mode,
               "packages": [item.strip() for item in packages],
               "confirm": confirm, "dry_run": action in _MUTATING and not confirm}
    requires_confirm = action in _MUTATING or mode == "sync"
    if requires_confirm and not confirm:
        return {"available": True, "completed": False, "dry_run": True,
                "confirm_required": True, "plan": payload}
    variable = "POSTGRES_COMMON_ARTIFACT_CLI_COMMAND"
    configured = os.environ.get(variable, "").strip()
    if not configured:
        return {"available": False, "completed": False, "dry_run": payload["dry_run"],
                "plan": payload, "reason": f"Set {variable} to the configured artifact CLI bridge"}
    try:
        command = json.loads(configured)
    except json.JSONDecodeError:
        command = shlex.split(configured, posix=os.name != "nt")
    if not isinstance(command, list) or not command or any(not isinstance(part, str) or not part for part in command):
        raise ValueError(f"{variable} must be a command string or JSON string array")
    try:
        completed = subprocess.run([*command, "--json-stdin"], input=json.dumps(payload).encode("utf-8"),
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   timeout=900, shell=False, check=False)
    except subprocess.TimeoutExpired as exc:
        from database_registry_tools import _redact
        output = exc.stdout or b""
        if isinstance(output, str):
            output = output.encode("utf-8", errors="replace")
        return {"available": True, "completed": False, "timed_out": True,
                "output": _redact(output[:65536].decode("utf-8", errors="replace")),
                "output_truncated": len(output) > 65536}
    except OSError as exc:
        return {"available": False, "completed": False,
                "reason": f"Artifact CLI bridge could not start ({type(exc).__name__})"}
    from database_registry_tools import _redact
    output = _redact(completed.stdout[:65536].decode("utf-8", errors="replace"))
    return {"available": True, "completed": completed.returncode == 0,
            "action": action, "dry_run": payload["dry_run"], "exit_code": completed.returncode,
            "output": output, "output_truncated": len(completed.stdout) > 65536}
